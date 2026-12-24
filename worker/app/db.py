"""Các câu SQL của worker. Bảng do api định nghĩa (api/app/models.py)."""

from typing import NamedTuple

import psycopg

from app.config import get_settings


class ItemFiles(NamedTuple):
    image_key: str
    cutout_key: str | None


def connect() -> psycopg.Connection:
    # Bỏ phần "+psycopg" chỉ SQLAlchemy hiểu. Mỗi job vài câu lệnh nên không cần pool.
    url = get_settings().database_url.replace("+psycopg", "", 1)
    return psycopg.connect(url, connect_timeout=3)


def start(item_id: str) -> ItemFiles | None:
    """Đánh dấu đang xử lý. None: món đồ đã bị xoá hoặc đã xong."""
    with connect() as conn:
        row = conn.execute(
            "UPDATE items SET status = 'processing', error = NULL, updated_at = now()"
            " WHERE id = %s AND status <> 'ready' RETURNING image_key, cutout_key",
            (item_id,),
        ).fetchone()
    return ItemFiles(*row) if row else None


def save_cutout(item_id: str, key: str) -> bool:
    """False: món đồ đã bị xoá trong lúc xử lý."""
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE items SET cutout_key = %s, updated_at = now() WHERE id = %s", (key, item_id)
        )
    return cursor.rowcount == 1


def fail(item_id: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE items SET status = 'failed', error = %s, updated_at = now() WHERE id = %s",
            (message, item_id),
        )
