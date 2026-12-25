"""Các câu SQL của worker. Bảng do api định nghĩa (api/app/models.py)."""

from datetime import date
from decimal import Decimal
from typing import Any, NamedTuple

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app.config import get_settings


class ItemFiles(NamedTuple):
    image_key: str
    cutout_key: str | None


class Category(NamedTuple):
    """Một loại trong bảng categories, do người dùng tự quản lý."""

    id: str
    name: str
    kind: str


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


def finish(item_id: str, fields: dict[str, Any]) -> bool:
    """Lưu kết quả phân loại và chuyển sang ready. False: đã bị xoá, hoặc job khác đã làm xong."""
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE items SET status = 'ready', colors = %(colors)s,"
            # Loại người dùng chọn lúc chụp thì giữ nguyên. Loại AI chọn có thể vừa bị xoá.
            " category_id = COALESCE(category_id,"
            " (SELECT id FROM categories WHERE id = %(category_id)s)),"
            " pattern = %(pattern)s, warmth = %(warmth)s, formality = %(formality)s,"
            " rain_ok = %(rain_ok)s, updated_at = now()"
            " WHERE id = %(id)s AND status = 'processing'",
            fields | {"id": item_id},
        )
    return cursor.rowcount == 1


def record_ai_call(
    item_id: str | None,
    purpose: str,
    model: str,
    duration_ms: int,
    *,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cost_usd: Decimal = Decimal(0),
    error: str | None = None,
) -> None:
    # item_id là NULL khi gọi để gợi ý, hoặc món đồ vừa bị xoá. Chi phí vẫn được ghi.
    with connect() as conn:
        conn.execute(
            "INSERT INTO ai_calls (item_id, purpose, model, duration_ms, input_tokens,"
            " output_tokens, cost_usd, error)"
            " VALUES ((SELECT id FROM items WHERE id = %s FOR KEY SHARE),"
            " %s, %s, %s, %s, %s, %s, %s)",
            (item_id, purpose, model, duration_ms, input_tokens, output_tokens, cost_usd, error),
        )


def ai_calls_today() -> int:
    """Số lần gọi AI thật trong 24 giờ qua, tính cả lần lỗi."""
    with connect() as conn:
        row = conn.execute(
            "SELECT count(*) FROM ai_calls"
            " WHERE model <> 'mock' AND created_at > now() - interval '24 hours'"
        ).fetchone()
    return row[0]


def last_ai_call() -> int:
    with connect() as conn:
        return conn.execute("SELECT coalesce(max(id), 0) FROM ai_calls").fetchone()[0]


def ai_usage_since(call_id: int) -> tuple[int, Decimal]:
    """(số lần gọi để gợi ý, USD) sau lần gọi `call_id`."""
    with connect() as conn:
        return conn.execute(
            "SELECT count(*), coalesce(sum(cost_usd), 0) FROM ai_calls"
            " WHERE id > %s AND purpose = 'suggest'",
            (call_id,),
        ).fetchone()


def drawings_today() -> int:
    """Số lần vẽ tranh thật trong 24 giờ qua, tính cả lần lỗi vì có thể đã mất tiền."""
    with connect() as conn:
        row = conn.execute(
            "SELECT count(*) FROM ai_calls WHERE purpose = 'draw'"
            " AND model <> 'mock' AND created_at > now() - interval '24 hours'"
        ).fetchone()
    return row[0]


def items_to_reclassify() -> list[tuple[str, str, dict[str, Any]]]:
    """(id, status, kết quả) của món có lần phân loại gần nhất là mock, hoặc lỗi sau tách nền."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT items.id::text, status, c.name, colors, pattern, warmth, formality, rain_ok"
            " FROM items LEFT JOIN categories c ON c.id = category_id"
            " WHERE cutout_key IS NOT NULL AND (status = 'failed'"
            " OR status IN ('ready', 'pending') AND 'mock' = (SELECT model FROM ai_calls"
            " WHERE item_id = items.id AND purpose = 'classify' ORDER BY ai_calls.id DESC LIMIT 1))"
            " ORDER BY items.created_at"
        ).fetchall()
    names = ("category", "colors", "pattern", "warmth", "formality", "rain_ok")
    return [(row[0], row[1], dict(zip(names, row[2:], strict=True))) for row in rows]


def requeue(item_id: str) -> None:
    """Món đã xong thì bỏ loại đang có (kết quả giả). Món lỗi thì loại là do người dùng chọn."""
    with connect() as conn:
        conn.execute(
            "UPDATE items SET status = 'pending', error = NULL, updated_at = now(),"
            " category_id = CASE WHEN status = 'ready' THEN NULL ELSE category_id END"
            " WHERE id = %s",
            (item_id,),
        )


def fail(item_id: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE items SET status = 'failed', error = %s, updated_at = now() WHERE id = %s",
            (message, item_id),
        )


def load_suggestion(suggestion_id: str) -> dict[str, Any] | None:
    """None: đã bị xoá hoặc đã xong."""
    with connect() as conn:
        return (
            conn.cursor(row_factory=dict_row)
            .execute(
                "SELECT day, wish, holiday, weather FROM suggestions"
                " WHERE id = %s AND status = 'pending'",
                (suggestion_id,),
            )
            .fetchone()
        )


def load_categories() -> list[Category]:
    with connect() as conn:
        rows = conn.execute("SELECT id::text, name, kind FROM categories ORDER BY created_at, name")
        return [Category(*row) for row in rows]


def ready_items() -> list[dict[str, Any]]:
    """Các món có thể phối. Món chưa phân loại thì không biết mặc ở đâu nên bỏ qua."""
    with connect() as conn:
        return (
            conn.cursor(row_factory=dict_row)
            .execute(
                "SELECT items.id::text, c.name AS category, c.kind, colors, pattern, warmth,"
                " formality, rain_ok FROM items JOIN categories c ON c.id = category_id"
                " WHERE status = 'ready' ORDER BY items.created_at, items.id"
            )
            .fetchall()
        )


class History(NamedTuple):
    """Mỗi bộ là danh sách id. Có thể có món đã bị xoá khỏi tủ."""

    suggested: list[list[str]]  # đã gợi ý trong ngày, để lần hỏi sau ra bộ khác
    worn: list[tuple[int, list[str]]]  # (mấy ngày trước, bộ) trong một tuần qua
    liked: list[list[str]]
    disliked: list[list[str]]


def load_history(day: date) -> History:
    with connect() as conn:
        suggested = conn.execute(
            "SELECT outfits FROM suggestions WHERE day = %s AND status = 'ready'"
            " ORDER BY created_at DESC LIMIT 3",
            (day,),
        ).fetchall()
        worn = conn.execute(
            "SELECT %(day)s::date - day, item_ids::text[] FROM wear_logs"
            " WHERE day BETWEEN %(day)s::date - 7 AND %(day)s::date ORDER BY day DESC",
            {"day": day},
        ).fetchall()
        ratings = conn.execute(
            "SELECT liked, item_ids::text[] FROM outfit_ratings ORDER BY updated_at DESC"
        ).fetchall()
    return History(
        suggested=[outfit["item_ids"] for (outfits,) in suggested for outfit in outfits],
        worn=worn,
        liked=[ids for liked, ids in ratings if liked],
        disliked=[ids for liked, ids in ratings if not liked],
    )


def finish_suggestion(suggestion_id: str, outfits: list[dict[str, Any]]) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE suggestions SET status = 'ready', outfits = %s"
            " WHERE id = %s AND status = 'pending'",
            (Jsonb(outfits), suggestion_id),
        )


def fail_suggestion(suggestion_id: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE suggestions SET status = 'failed', error = %s"
            " WHERE id = %s AND status = 'pending'",
            (message, suggestion_id),
        )


def load_illustration(illustration_id: str) -> list[dict[str, Any]] | None:
    """Các món cần vẽ. None: tranh đã xong, hoặc bộ này đã bị xoá."""
    with connect() as conn:
        rows = (
            conn.cursor(row_factory=dict_row)
            .execute(
                "SELECT i.cutout_key, c.name AS category, c.kind, i.colors, i.pattern"
                " FROM illustrations d JOIN items i ON i.id = ANY(d.item_ids)"
                " LEFT JOIN categories c ON c.id = i.category_id"
                " WHERE d.id = %s AND d.status = 'pending' ORDER BY i.created_at, i.id",
                (illustration_id,),
            )
            .fetchall()
        )
    return rows or None


def finish_illustration(illustration_id: str, key: str, is_mock: bool) -> bool:
    """False: bộ này đã bị xoá trong lúc vẽ."""
    with connect() as conn:
        cursor = conn.execute(
            "UPDATE illustrations SET status = 'ready', image_key = %s, is_mock = %s WHERE id = %s",
            (key, is_mock, illustration_id),
        )
    return cursor.rowcount == 1


def fail_illustration(illustration_id: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE illustrations SET status = 'failed', error = %s"
            " WHERE id = %s AND status = 'pending'",
            (message, illustration_id),
        )


def load_feedback(feedback_id: str) -> dict[str, Any] | None:
    """None: không còn, hoặc đã lên Trello."""
    with connect() as conn:
        return (
            conn.cursor(row_factory=dict_row)
            .execute(
                "SELECT kind, message, username, to_char(created_at AT TIME ZONE"
                " 'Asia/Ho_Chi_Minh', 'DD/MM/YYYY HH24:MI') AS sent_at"
                " FROM feedback WHERE id = %s AND status <> 'sent'",
                (feedback_id,),
            )
            .fetchone()
        )


def finish_feedback(feedback_id: str, card_url: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE feedback SET status = 'sent', error = NULL, card_url = %s WHERE id = %s",
            (card_url, feedback_id),
        )


def fail_feedback(feedback_id: str, message: str) -> None:
    with connect() as conn:
        conn.execute(
            "UPDATE feedback SET status = 'failed', error = %s WHERE id = %s",
            (message, feedback_id),
        )


def unsent_feedback() -> list[str]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT id::text FROM feedback WHERE status <> 'sent' ORDER BY created_at"
        )
        return [row[0] for row in rows]
