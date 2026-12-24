import ast
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from app import classify as module
from app import db
from app.classify import (
    MOCK_SAMPLES,
    AiUnavailable,
    BadAnswer,
    Category,
    Classification,
    classify,
    mock_provider,
)


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple]:
    calls: list[tuple] = []
    monkeypatch.setattr(db, "record_ai_call", lambda *args, **kwargs: calls.append((args, kwargs)))
    return calls


def test_categories_match_the_api() -> None:
    models = Path(__file__).parents[2] / "api/app/models.py"
    enum = next(
        node
        for node in ast.parse(models.read_text()).body
        if isinstance(node, ast.ClassDef) and node.name == "Category"
    )
    in_api = {n.value.value for n in enum.body if isinstance(n, ast.Assign)}
    assert in_api == {c.value for c in Category}


def test_mock_is_stable_and_varied() -> None:
    images = [bytes([i]) for i in range(100)]
    results = [mock_provider(i).classification for i in images]
    assert results == [mock_provider(i).classification for i in images]
    assert len({r.category for r in results}) == len(MOCK_SAMPLES)


def test_records_each_call(calls) -> None:
    classify("1", b"image")
    [(args, kwargs)] = calls
    assert args[:3] == ("1", "classify", "mock")
    assert kwargs["cost_usd"] == 0


def test_records_failed_calls(calls, monkeypatch) -> None:
    def broken(_: bytes) -> None:
        raise TimeoutError

    monkeypatch.setattr(module, "mock_provider", broken)
    with pytest.raises(TimeoutError):
        classify("1", b"image")
    assert calls[0][1] == {"error": "TimeoutError"}


def test_records_the_cost_of_unusable_answers(calls, monkeypatch) -> None:
    def refuses(_: bytes) -> None:
        raise BadAnswer("refused", 10, 5, Decimal("0.01"))

    monkeypatch.setattr(module, "mock_provider", refuses)
    with pytest.raises(BadAnswer):
        classify("1", b"image")
    assert calls[0][1]["cost_usd"] == Decimal("0.01")


def test_daily_limit_stops_before_calling(calls, monkeypatch) -> None:
    called = []
    monkeypatch.setattr(module, "get_provider", lambda: (called.append, "real"))
    monkeypatch.setattr(db, "ai_calls_today", lambda: 100)
    with pytest.raises(AiUnavailable, match="100 lượt"):
        classify("1", b"image")
    assert not called and not calls


@pytest.mark.parametrize(
    "change", [{"category": "pyjamas"}, {"warmth": 6}, {"colors": []}, {"brand": "x"}]
)
def test_bad_results_are_rejected(change) -> None:
    with pytest.raises(ValidationError):
        Classification.model_validate(MOCK_SAMPLES[0].model_dump() | change)
