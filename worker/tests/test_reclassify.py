import pytest

from app import db, reclassify
from app.classify import MOCK_SAMPLES
from app.config import Settings

FAKE = {"category": MOCK_SAMPLES[0][0]} | MOCK_SAMPLES[0][1]
EMPTY = dict.fromkeys(FAKE)


@pytest.fixture
def run(monkeypatch: pytest.MonkeyPatch):
    def run(limit: int = 100, used: int = 0, provider: str = "openai") -> tuple[int, list[str]]:
        sent: list[str] = []
        settings = Settings(ai_provider=provider, openai_api_key="x", ai_daily_limit=limit)
        monkeypatch.setattr(reclassify, "get_settings", lambda: settings)
        items = [
            ("fake", "ready", FAKE),
            ("edited", "ready", FAKE | {"warmth": 3}),
            ("failed", "failed", EMPTY),
        ]
        monkeypatch.setattr(db, "items_to_reclassify", lambda: items)
        monkeypatch.setattr(db, "ai_calls_today", lambda: used)
        monkeypatch.setattr(db, "requeue", lambda _: None)
        monkeypatch.setattr(reclassify.process_item, "delay", sent.append)
        return reclassify.main(), sent

    return run


def test_keeps_what_the_user_edited(run) -> None:
    assert run() == (0, ["fake", "failed"])


@pytest.mark.parametrize(("used", "sent"), [(99, ["fake"]), (100, []), (105, [])])
def test_stays_within_the_daily_limit(run, used, sent) -> None:
    assert run(used=used) == (0, sent)


def test_refuses_to_run_with_mock(run) -> None:
    assert run(provider="mock") == (1, [])
