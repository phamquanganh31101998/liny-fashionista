import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import queue
from app.auth import require_user
from app.db import get_db
from app.main import app
from app.models import Feedback, User


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> list[uuid.UUID]:
    jobs: list[uuid.UUID] = []
    monkeypatch.setattr(queue, "enqueue_feedback", jobs.append)
    return jobs


@pytest.fixture
def client(db: Session, jobs: list) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: User(username="linh")
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_saves_who_said_what_and_queues_a_job(client, db, jobs) -> None:
    response = client.post("/feedback", json={"kind": "bug", "message": "  ảnh bị ngược "})
    assert response.status_code == 204
    saved = db.scalars(select(Feedback)).one()
    assert (saved.kind, saved.message, saved.username) == ("bug", "ảnh bị ngược", "linh")
    assert saved.status == "pending"
    assert jobs == [saved.id]


def test_feedback_is_kept_when_the_queue_is_down(client, db, monkeypatch) -> None:
    def broken(_: uuid.UUID) -> None:
        raise ConnectionError

    monkeypatch.setattr(queue, "enqueue_feedback", broken)
    assert client.post("/feedback", json={"kind": "idea", "message": "x"}).status_code == 204
    assert db.scalars(select(Feedback.status)).all() == ["pending"]


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "bug", "message": "   "},
        {"kind": "bug", "message": "x" * 2001},
        {"kind": "khác", "message": "x"},
    ],
)
def test_bad_feedback_is_rejected(client, db, jobs, body) -> None:
    assert client.post("/feedback", json=body).status_code == 422
    assert not jobs and not db.scalars(select(Feedback)).all()


def test_needs_login(db) -> None:
    app.dependency_overrides[get_db] = lambda: db
    try:
        response = TestClient(app).post("/feedback", json={"kind": "bug", "message": "x"})
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 401
