import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import queue, storage, suggestions
from app.auth import require_user
from app.db import get_db
from app.main import app
from app.models import Illustration, Suggestion
from tests.conftest import ready_item

DAY = date(2026, 12, 25)


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    jobs: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "enqueue_illustration", jobs.append)
    return jobs


@pytest.fixture
def files(monkeypatch: pytest.MonkeyPatch) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    monkeypatch.setattr(storage, "get", files.get)
    monkeypatch.setattr(storage, "delete", lambda key: files.pop(key, None))
    return files


@pytest.fixture
def client(
    db: Session, jobs: list, files: dict, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(suggestions, "today", lambda: DAY)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def ids(db: Session) -> list[str]:
    """Một bộ hai món đang được gợi ý hôm nay."""
    items = [ready_item(), ready_item()]
    db.add_all(items)
    db.flush()
    ids = [str(item.id) for item in items]
    outfit = {"title": "t", "reason": "r", "item_ids": ids}
    db.add(Suggestion(day=DAY, wish="", status="ready", outfits=[outfit]))
    db.commit()
    return ids


def draw(client: TestClient, ids: list[str]) -> int:
    return client.post("/illustrations", json={"item_ids": ids}).status_code


def shown(client: TestClient) -> dict | None:
    return client.get("/suggestions/latest").json()["outfits"][0]["illustration"]


def finish(db: Session, files: dict, **values: object) -> Illustration:
    row = db.scalars(select(Illustration)).one()
    for name, value in ({"status": "ready", "image_key": "illustration/1.webp"} | values).items():
        setattr(row, name, value)
    db.commit()
    files["illustration/1.webp"] = b"cat"
    return row


def test_one_outfit_is_drawn_once(client, db, jobs, files, ids) -> None:
    assert shown(client) is None
    assert draw(client, ids) == draw(client, ids[::-1]) == 204
    assert len(jobs) == 1
    assert shown(client)["status"] == "pending"

    finish(db, files)
    assert draw(client, ids) == 204
    assert len(jobs) == 1
    image = client.get(f"/illustrations/{shown(client)['id']}/image")
    assert (image.content, image.headers["content-type"]) == (b"cat", "image/webp")


@pytest.mark.parametrize(
    "values",
    [
        {"status": "failed", "error": "hỏng", "image_key": None},
        {"is_mock": True},
        {"status": "pending", "created_at": datetime.now(UTC) - timedelta(hours=1)},
    ],
)
def test_failed_fake_and_stuck_drawings_can_be_redrawn(client, db, jobs, files, ids, values):
    draw(client, ids)
    old = finish(db, files, **values).id
    assert draw(client, ids) == 204
    assert len(jobs) == 2
    assert shown(client)["status"] == "pending" and shown(client)["id"] != str(old)


def test_stuck_drawing_is_shown_as_failed(client, db, files, ids) -> None:
    draw(client, ids)
    finish(db, files, status="pending", created_at=datetime.now(UTC) - timedelta(hours=1))
    assert shown(client)["status"] == "failed" and shown(client)["error"]


def test_deleting_an_item_removes_its_drawings(client, db, files, ids) -> None:
    draw(client, ids)
    finish(db, files)
    assert client.delete(f"/items/{ids[0]}").status_code == 204
    assert not db.scalars(select(Illustration)).all()
    assert not files


def test_nothing_is_left_when_the_queue_is_down(client, db, ids, monkeypatch) -> None:
    def broken(_: uuid.UUID) -> None:
        raise ConnectionError

    monkeypatch.setattr(queue, "enqueue_illustration", broken)
    assert draw(client, ids) == 503
    assert shown(client) is None


def test_unknown_items_and_images_are_404(client, jobs, ids) -> None:
    assert draw(client, [ids[0], str(uuid.uuid4())]) == 404
    assert client.get(f"/illustrations/{uuid.uuid4()}/image").status_code == 404
    assert not jobs
