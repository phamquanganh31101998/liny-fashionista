import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, select, text
from sqlalchemy.orm import Session

from app.models import Category, Item, ItemStatus

# Test xoá sạch database này, nên không bao giờ đọc DATABASE_URL.
TEST_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://test:test@localhost:5433/fashionista_test"
)
ALEMBIC = Config(str(Path(__file__).parents[1] / "alembic.ini"))


@pytest.fixture
def engine(monkeypatch: pytest.MonkeyPatch) -> Iterator[Engine]:
    """Database trống."""
    monkeypatch.setenv("DATABASE_URL", TEST_URL)
    engine = create_engine(TEST_URL, connect_args={"connect_timeout": 3})
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    yield engine
    engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    command.upgrade(ALEMBIC, "head")
    with Session(engine) as session:
        yield session


def ready_item(**overrides: object) -> Item:
    values = {
        "status": ItemStatus.READY,
        "image_key": "original/1.jpg",
        "cutout_key": "cutout/1.webp",
        "colors": ["đỏ", "đen"],
        "warmth": 5,
        "formality": 2,
        "rain_ok": True,
    }
    return Item(**(values | overrides))


def default_category(db: Session, name: str) -> Category:
    """Một trong các loại migration tạo sẵn."""
    return db.scalars(select(Category).where(Category.name == name)).one()
