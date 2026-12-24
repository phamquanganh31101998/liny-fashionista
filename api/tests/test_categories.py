import uuid
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_user
from app.db import get_db
from app.main import app
from app.models import Item, ItemStatus
from tests.conftest import default_category, ready_item


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[require_user] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.clear()


def add(db: Session, category: str | None = None, **overrides: object) -> Item:
    item = ready_item(category=category and default_category(db, category), **overrides)
    db.add(item)
    db.commit()
    return item


def test_starts_with_the_basic_categories(client, db) -> None:
    add(db, "Giày")
    categories = client.get("/categories").json()
    names = [c["name"] for c in categories]
    assert {"Áo cộc tay", "Áo dài tay", "Áo phao", "Quần âu", "Quần đùi"} <= set(names)
    assert categories[0]["kind"] == "top" and categories[-1]["kind"] == "accessory"
    assert {c["name"]: c["item_count"] for c in categories if c["item_count"]} == {"Giày": 1}


def test_create_with_items(client, db) -> None:
    item = add(db, "Áo cộc tay")
    body = {"name": " Áo hai dây ", "kind": "top", "add_item_ids": [str(item.id)]}
    response = client.post("/categories", json=body)
    assert response.status_code == 201
    assert (response.json()["name"], response.json()["item_count"]) == ("Áo hai dây", 1)
    db.expire_all()
    assert item.category.name == "Áo hai dây"


def test_rename_add_and_remove_together(client, db) -> None:
    shoes = default_category(db, "Giày")
    leaving, coming, elsewhere = add(db, "Giày"), add(db), add(db, "Túi")
    body = {
        "name": "Giày dép",
        "kind": "shoes",
        "add_item_ids": [str(coming.id)],
        # Món đang ở loại khác thì không bị đụng tới.
        "remove_item_ids": [str(leaving.id), str(elsewhere.id)],
    }
    assert client.put(f"/categories/{shoes.id}", json=body).json()["item_count"] == 1
    db.expire_all()
    assert leaving.category is None
    assert (coming.category.name, elsewhere.category.name) == ("Giày dép", "Túi")


@pytest.mark.parametrize("name", ["áo LEN", "A\u0301o len"])
def test_names_are_unique(client, db, name) -> None:
    shoes = default_category(db, "Giày")
    item = add(db)
    body = {"name": name, "kind": "top", "add_item_ids": [str(item.id)]}
    assert client.post("/categories", json=body).status_code == 409
    assert client.put(f"/categories/{shoes.id}", json=body).status_code == 409
    db.expire_all()
    assert item.category is None


def test_same_name_can_be_saved_again(client, db) -> None:
    shoes = default_category(db, "Giày")
    body = {"name": "giày", "kind": "shoes"}
    assert client.put(f"/categories/{shoes.id}", json=body).json()["name"] == "giày"


def test_unfinished_items_are_not_moved(client, db) -> None:
    item = add(db, status=ItemStatus.PROCESSING)
    body = {"name": "Mới", "kind": "top", "add_item_ids": [str(item.id)]}
    assert client.post("/categories", json=body).json()["item_count"] == 0


def test_delete_keeps_the_items(client, db) -> None:
    item = add(db, "Giày")
    category_id = item.category_id
    assert client.delete(f"/categories/{category_id}").status_code == 204
    db.expire_all()
    assert db.scalars(select(Item)).one().category is None
    assert client.delete(f"/categories/{category_id}").status_code == 404


@pytest.mark.parametrize(
    "body", [{"name": " ", "kind": "top"}, {"name": "x", "kind": "hat"}, {"name": "x"}]
)
def test_bad_categories_are_rejected(client, body) -> None:
    assert client.post("/categories", json=body).status_code == 422
    assert client.put(f"/categories/{uuid.uuid4()}", json=body).status_code == 422
