"""Phần dùng chung khi gọi AI. OpenAI giả ở tầng HTTP: kiểm tra đúng thứ gửi đi, không tốn tiền."""

import json
from decimal import Decimal

import httpx2 as httpx
import pytest
from openai import OpenAI, RateLimitError

from app import ai, db
from app.classify import MOCK_SAMPLES, Classification
from app.config import Settings

ANSWER = Classification(category=1, **MOCK_SAMPLES[0][1])
GOOD = ANSWER.model_dump_json()


def ask() -> ai.AiResult:
    return ai.ask(Classification, "phân loại", [{"type": "input_text", "text": "áo"}])


@pytest.fixture
def openai(monkeypatch: pytest.MonkeyPatch):
    """openai(status, body) đặt câu trả lời; danh sách trả về chứa các request đã gửi."""

    def answer_with(status: int, body: dict) -> list[dict]:
        sent: list[dict] = []

        def handle(request: httpx.Request) -> httpx.Response:
            sent.append(json.loads(request.content))
            return httpx.Response(status, json=body)

        http = httpx.Client(transport=httpx.MockTransport(handle))
        client = OpenAI(api_key="test", max_retries=0, http_client=http)
        monkeypatch.setattr(ai, "get_client", lambda: client)
        return sent

    return answer_with


def answer(content: dict, status: str = "completed") -> dict:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": ai.MODEL,
        "status": status,
        "output": [
            {
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "status": status,
                "content": [content],
            }
        ],
        "usage": {"input_tokens": 1000, "output_tokens": 200, "total_tokens": 1200},
    }


def text(value: str) -> dict:
    return {"type": "output_text", "text": value, "annotations": []}


def test_reads_the_answer_and_its_cost(openai) -> None:
    sent = openai(200, answer(text(GOOD)))
    assert ask() == (ANSWER, 1000, 200, Decimal("0.0002"))
    [request] = sent
    assert request["store"] is False
    assert request["text"]["format"]["strict"] is True


@pytest.mark.parametrize(
    "body",
    [
        answer({"type": "refusal", "refusal": "no"}),
        answer(text(GOOD[:20]), "incomplete"),
        answer(text(GOOD.replace('"warmth":1', '"warmth":9'))),
    ],
)
def test_unusable_answers_still_report_their_cost(openai, body) -> None:
    openai(200, body)
    with pytest.raises(ai.BadAnswer) as error:
        ask()
    assert error.value.usage["cost_usd"] == Decimal("0.0002")


@pytest.mark.parametrize(
    ("status", "code", "message"),
    [(401, "invalid_api_key", "API key"), (429, "insufficient_quota", "hết tiền")],
)
def test_account_problems_are_not_retried(openai, status, code, message) -> None:
    openai(status, {"error": {"message": "x", "type": code, "code": code}})
    with pytest.raises(ai.AiUnavailable, match=message):
        ask()


def test_calling_too_fast_is_retried(openai) -> None:
    openai(429, {"error": {"message": "x", "code": "rate_limit_exceeded"}})
    with pytest.raises(RateLimitError) as error:
        ask()
    assert isinstance(error.value, ai.TRANSIENT)


# --- run: chọn mock hay thật, giới hạn, ghi chi phí ---


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    calls: list[tuple] = []
    monkeypatch.setattr(db, "record_ai_call", lambda *args, **kwargs: calls.append((args, kwargs)))
    return calls


@pytest.fixture
def real(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(ai_provider="openai", openai_api_key="x", ai_daily_limit=100)
    monkeypatch.setattr(ai, "get_settings", lambda: settings)
    monkeypatch.setattr(db, "ai_calls_today", lambda: 99)


def raising(exc: Exception):
    def raise_it() -> None:
        raise exc

    return raise_it


def test_mock_never_calls_out(calls) -> None:
    assert ai.run("classify", mock=lambda: 1, real=raising(AssertionError()), item_id="7") == 1
    [(args, kwargs)] = calls
    assert args[:3] == ("7", "classify", "mock")
    assert kwargs["cost_usd"] == 0


def test_records_failed_calls(calls, real) -> None:
    with pytest.raises(TimeoutError):
        ai.run("classify", mock=raising(AssertionError()), real=raising(TimeoutError()))
    assert calls[0][0][2] == ai.MODEL
    assert calls[0][1] == {"error": "TimeoutError"}


def test_records_the_cost_of_unusable_answers(calls, real) -> None:
    bad = ai.BadAnswer("refused", 10, 5, Decimal("0.01"))
    with pytest.raises(ai.BadAnswer):
        ai.run("classify", mock=raising(AssertionError()), real=raising(bad))
    assert calls[0][1]["cost_usd"] == Decimal("0.01")


def test_daily_limit_stops_before_calling(calls, real, monkeypatch) -> None:
    monkeypatch.setattr(db, "ai_calls_today", lambda: 100)
    with pytest.raises(ai.AiUnavailable, match="100 lượt"):
        ai.run("classify", mock=raising(AssertionError()), real=raising(AssertionError()))
    assert not calls
