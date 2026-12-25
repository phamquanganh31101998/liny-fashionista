import uuid
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import queue, suggestions
from app.auth import require_user
from app.db import get_db
from app.main import app
from app.models import Suggestion
from app.schemas import Weather
from tests.conftest import default_category, ready_item

DAY = date(2026, 12, 24)
WEATHER = Weather(
    place="Hà Nội", condition="Mưa", temperature=18, feels_like=17, low=14, high=20, rain_chance=80
)


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    jobs: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "enqueue_suggestion", jobs.append)
    return jobs


@pytest.fixture
def client(db: Session, jobs: list, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(suggestions, "today", lambda: DAY)
    monkeypatch.setattr(suggestions, "get_weather", lambda: WEATHER)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def dress(db: Session) -> None:
    db.add(ready_item(category=default_category(db, "Váy liền")))
    db.commit()


def test_saves_the_moment_and_queues_a_job(client, db, jobs, dress) -> None:
    response = client.post("/suggestions", json={"wish": "  đi ăn cưới "})
    assert response.status_code == 202
    body = response.json()
    assert (body["status"], body["wish"], body["outfits"]) == ("pending", "đi ăn cưới", [])
    assert [str(job) for job in jobs] == [body["id"]]
    saved = db.scalars(select(Suggestion)).one()
    assert (saved.day, saved.holiday) == (DAY, "Đêm Giáng sinh")
    assert saved.weather == WEATHER.model_dump()


def test_works_without_weather(client, db, dress, monkeypatch) -> None:
    monkeypatch.setattr(suggestions, "get_weather", lambda: None)
    assert client.post("/suggestions", json={}).json()["weather"] is None
    assert db.scalar(select(func.count()).where(Suggestion.weather.is_(None))) == 1


@pytest.mark.parametrize(
    ("categories", "code"),
    [
        ([], 409),
        ([None], 409),  # chưa phân loại
        (["Áo cộc tay", "Giày"], 409),
        (["Áo phao", "Quần jean"], 409),
        (["Áo cộc tay", "Quần jean"], 202),
        (["Váy liền"], 202),
    ],
)
def test_needs_enough_clothes(client, db, jobs, categories, code) -> None:
    db.add_all(ready_item(category=name and default_category(db, name)) for name in categories)
    db.commit()
    assert client.post("/suggestions", json={}).status_code == code
    assert len(jobs) == (code == 202)


def test_too_long_wish_is_rejected(client, dress) -> None:
    assert client.post("/suggestions", json={"wish": "x" * 301}).status_code == 422


def test_nothing_is_left_behind_when_the_queue_is_down(client, db, dress, monkeypatch) -> None:
    def broken(_: uuid.UUID) -> None:
        raise ConnectionError

    monkeypatch.setattr(queue, "enqueue_suggestion", broken)
    assert client.post("/suggestions", json={}).status_code == 503
    assert db.scalar(select(func.count()).select_from(Suggestion)) == 0


def test_latest_is_the_newest_of_today(client, db) -> None:
    assert client.get("/suggestions/latest").json() is None
    db.add(Suggestion(day=DAY - timedelta(days=1), wish="hôm qua"))
    db.commit()
    assert client.get("/suggestions/latest").json() is None

    outfit = {"title": "Dạo phố", "reason": "Ấm", "item_ids": [str(uuid.uuid4())]}
    for wish in ("cũ", "mới"):
        db.add(Suggestion(day=DAY, wish=wish, status="ready", outfits=[outfit]))
        db.commit()
    body = client.get("/suggestions/latest").json()
    assert (body["wish"], body["outfits"]) == (
        "mới",
        [outfit | {"worn": False, "liked": None, "illustration": None}],
    )


def test_a_lost_job_becomes_a_failure(client, db) -> None:
    db.add(Suggestion(day=DAY, wish=""))
    db.commit()
    assert client.get("/suggestions/latest").json()["status"] == "pending"
    db.execute(update(Suggestion).values(created_at=func.now() - timedelta(minutes=11)))
    db.commit()
    body = client.get("/suggestions/latest").json()
    assert body["status"] == "failed" and body["error"]


def test_delete(client, db) -> None:
    suggestion = Suggestion(day=DAY, wish="")
    db.add(suggestion)
    db.commit()
    assert client.delete(f"/suggestions/{suggestion.id}").status_code == 204
    assert client.delete(f"/suggestions/{suggestion.id}").status_code == 404


@pytest.mark.parametrize("overrides", [{"status": "done"}, {"status": "ready", "outfits": []}])
def test_bad_rows_are_rejected(db, overrides) -> None:
    db.add(Suggestion(day=DAY, wish="", **overrides))
    with pytest.raises(IntegrityError, match="ck_suggestions_"):
        db.commit()
