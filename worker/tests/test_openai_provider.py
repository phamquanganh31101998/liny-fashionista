"""OpenAI giả ở tầng HTTP: kiểm tra đúng thứ gửi đi và cách đọc câu trả lời, không tốn tiền."""

import base64
import io
import json
from decimal import Decimal

import httpx2 as httpx
import pytest
from openai import OpenAI, RateLimitError
from PIL import Image

from app import openai_provider as module
from app.classify import MOCK_SAMPLES, AiUnavailable, BadAnswer

GOOD = MOCK_SAMPLES[0].model_dump_json()


def cutout() -> bytes:
    """Áo đen giữa nền trong suốt."""
    image = Image.new("RGBA", (2000, 1000), (0, 0, 0, 0))
    image.paste((0, 0, 0, 255), (500, 250, 1500, 750))
    out = io.BytesIO()
    image.save(out, "WEBP", lossless=True)
    return out.getvalue()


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
        monkeypatch.setattr(module, "get_client", lambda: client)
        return sent

    return answer_with


def answer(content: dict, status: str = "completed") -> dict:
    return {
        "id": "resp_1",
        "object": "response",
        "created_at": 0,
        "model": module.MODEL,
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


def test_sends_a_small_image_and_reads_the_answer(openai) -> None:
    sent = openai(200, answer(text(GOOD)))
    result = module.openai_provider(cutout())

    assert result.classification == MOCK_SAMPLES[0]
    assert result[1:] == (module.MODEL, 1000, 200, Decimal("0.0002"))
    [request] = sent
    assert request["store"] is False
    url = request["input"][0]["content"][0]["image_url"]
    image = Image.open(io.BytesIO(base64.b64decode(url.split(",")[1])))
    assert image.size == (1024, 512)
    # Nền phải khác màu áo, không thì áo đen biến mất.
    assert image.getpixel((5, 5))[0] > 150 and image.getpixel((512, 256))[0] < 20


@pytest.mark.parametrize(
    "body",
    [
        answer({"type": "refusal", "refusal": "no"}),
        answer(text(GOOD[:20]), "incomplete"),
        answer(text(GOOD.replace("t_shirt", "pyjamas"))),
    ],
)
def test_unusable_answers_still_report_their_cost(openai, body) -> None:
    openai(200, body)
    with pytest.raises(BadAnswer) as error:
        module.openai_provider(cutout())
    assert error.value.usage["cost_usd"] == Decimal("0.0002")


@pytest.mark.parametrize(
    ("status", "code", "message"),
    [(401, "invalid_api_key", "API key"), (429, "insufficient_quota", "hết tiền")],
)
def test_account_problems_are_not_retried(openai, status, code, message) -> None:
    openai(status, {"error": {"message": "x", "type": code, "code": code}})
    with pytest.raises(AiUnavailable, match=message):
        module.openai_provider(cutout())


def test_calling_too_fast_is_retried(openai) -> None:
    openai(429, {"error": {"message": "x", "code": "rate_limit_exceeded"}})
    with pytest.raises(RateLimitError) as error:
        module.openai_provider(cutout())
    assert isinstance(error.value, module.TRANSIENT)
