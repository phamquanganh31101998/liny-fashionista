"""Chạy trên Postgres thật (service postgres-test trong compose.yml), schema dựng bằng migration."""

from decimal import Decimal

import pytest
from alembic import command
from sqlalchemy import Engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AiCall, Category, Item, ItemStatus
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


@pytest.mark.parametrize("category", list(Category))
def test_every_category_is_accepted(db: Session, category: Category) -> None:
    db.add(ready_item(category=category))
    db.commit()


@pytest.mark.parametrize("status", list(ItemStatus))
def test_every_status_is_accepted(db: Session, status: ItemStatus) -> None:
    db.add(ready_item(status=status))
    db.commit()


@pytest.mark.parametrize(
    "overrides",
    [
        {"status": "done"},
        {"category": "pyjamas"},
        {"warmth": 0},
        {"formality": 6},
        # Sẵn sàng nhưng thiếu thông tin
        {"cutout_key": None},
        {"category": None},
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
