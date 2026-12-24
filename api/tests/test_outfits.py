import uuid
from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import outfits, suggestions
from app.auth import require_user
from app.db import get_db
from app.main import app
from app.models import OutfitRating, Suggestion, WearLog
from tests.conftest import ready_item

DAY = date(2026, 12, 24)


@pytest.fixture
def client(db: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(outfits, "today", lambda: DAY)
    monkeypatch.setattr(suggestions, "today", lambda: DAY)
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture
def ids(db: Session) -> list[str]:
    """Hai món đang nằm trong một bộ được gợi ý hôm nay, xếp ngược thứ tự."""
    items = [ready_item(), ready_item()]
    db.add_all(items)
    db.flush()
    ids = sorted((str(item.id) for item in items), reverse=True)
    outfit = {"title": "t", "reason": "r", "item_ids": ids}
    db.add(Suggestion(day=DAY, wish="", status="ready", outfits=[outfit]))
    db.commit()
    return ids


def shown(client: TestClient) -> tuple[bool, bool | None]:
    [outfit] = client.get("/suggestions/latest").json()["outfits"]
    return outfit["worn"], outfit["liked"]


def test_worn_can_be_set_twice_and_undone(client, db, ids) -> None:
    assert shown(client) == (False, None)
    # Thứ tự các món không quan trọng.
    for order in (ids, ids[::-1]):
        body = {"item_ids": order, "worn": True}
        assert client.put("/outfits/worn", json=body).status_code == 204
    assert len(db.scalars(select(WearLog)).all()) == 1
    assert shown(client) == (True, None)

    client.put("/outfits/worn", json={"item_ids": ids, "worn": False})
    assert shown(client) == (False, None)


def test_worn_yesterday_is_not_worn_today(client, db, ids) -> None:
    yesterday = DAY - timedelta(days=1)
    db.add(WearLog(day=yesterday, item_ids=tuple(sorted(map(uuid.UUID, ids)))))
    db.commit()
    assert shown(client) == (False, None)
    client.put("/outfits/worn", json={"item_ids": ids, "worn": False})
    assert db.scalars(select(WearLog.day)).all() == [yesterday]


def test_rating_can_change_and_be_removed(client, db, ids) -> None:
    for liked in (True, False, None):
        body = {"item_ids": ids, "liked": liked}
        assert client.put("/outfits/rating", json=body).status_code == 204
        assert shown(client) == (False, liked)
    assert not db.scalars(select(OutfitRating)).all()


@pytest.mark.parametrize(("path", "field"), [("worn", "worn"), ("rating", "liked")])
def test_bad_outfits_are_rejected(client, ids, path, field) -> None:
    def put(item_ids: list[str]) -> int:
        return client.put(f"/outfits/{path}", json={"item_ids": item_ids, field: True}).status_code

    assert put([]) == 422
    assert put([ids[0], ids[0]]) == 422
    assert put([ids[0], str(uuid.uuid4())]) == 404
