"""Chạy trên Postgres thật (service postgres-test trong compose.yml), schema dựng bằng migration."""

from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AiCall, Item, ItemStatus
from tests.conftest import ALEMBIC, ready_item


def test_upgrade_downgrade_and_upgrade_again(engine: Engine) -> None:
    command.upgrade(ALEMBIC, "head")
    assert {"items", "ai_calls"} <= set(inspect(engine).get_table_names())

    command.downgrade(ALEMBIC, "base")
    assert inspect(engine).get_table_names() == ["alembic_version"]

    command.upgrade(ALEMBIC, "head")


def test_migrations_match_models(db: Session) -> None:
    # Báo lỗi nếu sửa models.py mà quên tạo migration.
    # Alembic không so được CHECK, các test dưới lo phần đó.
    command.check(ALEMBIC)


def test_new_item_only_needs_an_image(db: Session) -> None:
    item = Item(image_key="original/1.jpg")
    db.add(item)
    db.commit()

    assert item.id is not None
    assert item.status == ItemStatus.PENDING
    assert item.colors == []
    assert item.created_at.tzinfo is not None


@pytest.mark.parametrize("status", list(ItemStatus))
def test_every_status_is_accepted(db: Session, status: ItemStatus) -> None:
    db.add(ready_item(status=status))
    db.commit()


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "done"},
        {"warmth": 0},
        {"formality": 6},
        # Sẵn sàng nhưng thiếu thông tin
        {"cutout_key": None},
        {"warmth": None},
        {"formality": None},
        {"rain_ok": None},
    ],
)
def test_bad_items_are_rejected(db: Session, overrides: dict) -> None:
    db.add(ready_item(**overrides))
    with pytest.raises(IntegrityError, match="ck_items_"):
        db.commit()


def test_deleting_an_item_keeps_its_ai_cost(db: Session) -> None:
    item = ready_item()
    db.add(item)
    db.flush()
    db.add(
        AiCall(
            item_id=item.id,
            purpose="classify",
            model="mock",
            cost_usd=Decimal("0.001234"),
            duration_ms=9,
        )
    )
    db.commit()

    db.delete(item)
    db.commit()

    call = db.scalars(select(AiCall)).one()
    assert call.item_id is None
    assert call.cost_usd == Decimal("0.001234")


def test_old_categories_survive_the_migration_both_ways(engine: Engine) -> None:
    command.upgrade(ALEMBIC, "d150cf42eeb2")
    insert = text(
        "INSERT INTO items (status, image_key, cutout_key, category, warmth, formality, rain_ok)"
        " VALUES ('ready', :key, 'c', :key, 3, 3, false)"
    )
    with engine.begin() as conn:
        conn.execute(insert, [{"key": "puffer"}, {"key": "skirt"}])

    command.upgrade(ALEMBIC, "head")
    names = text(
        "SELECT i.image_key, c.name FROM items i LEFT JOIN categories c ON c.id = i.category_id"
    )
    with engine.begin() as conn:
        assert dict(conn.execute(names).all()) == {"puffer": "Áo phao", "skirt": "Chân váy"}
        # Một món vào loại tự tạo, một món không còn loại.
        conn.execute(text("UPDATE categories SET name = 'Áo lông' WHERE name = 'Áo phao'"))
        conn.execute(text("DELETE FROM categories WHERE name = 'Chân váy'"))

    command.downgrade(ALEMBIC, "d150cf42eeb2")
    with engine.begin() as conn:
        old = conn.execute(text("SELECT image_key, category FROM items")).all()
    assert dict(old) == {"puffer": "jacket", "skirt": "accessory"}
