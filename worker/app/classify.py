"""Phân loại món đồ từ ảnh đã tách nền, bằng OpenAI hoặc mock (kết quả giả, không gọi ra ngoài)."""

import hashlib
import time
from collections.abc import Callable
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, NamedTuple

from pydantic import BaseModel, ConfigDict, Field

from app import db
from app.config import get_settings


class Category(StrEnum):
    """Phải giống Category trong api/app/models.py (có test so hai bên)."""

    T_SHIRT = "t_shirt"
    LONG_SLEEVE = "long_sleeve"
    SWEATER = "sweater"
    JACKET = "jacket"
    PUFFER = "puffer"
    TROUSERS = "trousers"
    JEANS = "jeans"
    SKIRT = "skirt"
    DRESS = "dress"
    SHOES = "shoes"
    BAG = "bag"
    ACCESSORY = "accessory"


Level = Annotated[int, Field(ge=1, le=5)]


class Classification(BaseModel):
    """Kết quả bắt buộc phải có dạng này, dù do mock hay AI trả về."""

    model_config = ConfigDict(extra="forbid")

    category: Category
    colors: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=30)]], Field(min_length=1, max_length=5)
    ]
    pattern: Annotated[str, Field(min_length=1, max_length=50)] | None
    warmth: Level
    formality: Level
    rain_ok: bool


class AiResult(NamedTuple):
    classification: Classification
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: Decimal = Decimal(0)


class AiUnavailable(Exception):
    """Chưa gọi được AI và thử lại ngay cũng vô ích. Nội dung lỗi hiện cho người dùng xem."""


class BadAnswer(Exception):
    """AI có trả lời nhưng không dùng được. Vẫn mất tiền nên phải mang theo số token."""

    def __init__(self, reason: str, input_tokens: int, output_tokens: int, cost_usd: Decimal):
        super().__init__(reason)
        self.usage = {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cost_usd": cost_usd,
        }


def sample(category: Category, color: str, pattern: str | None, *rest: int) -> Classification:
    warmth, formality, rain_ok = rest
    return Classification(
        category=category,
        colors=[color],
        pattern=pattern,
        warmth=warmth,
        formality=formality,
        rain_ok=bool(rain_ok),
    )


MOCK_SAMPLES = [
    sample(Category.T_SHIRT, "trắng", None, 1, 2, 0),
    sample(Category.LONG_SLEEVE, "xanh nhạt", "kẻ sọc", 2, 4, 0),
    sample(Category.SWEATER, "be", None, 4, 3, 0),
    sample(Category.PUFFER, "đen", None, 5, 2, 1),
    sample(Category.TROUSERS, "xám", None, 3, 4, 0),
    sample(Category.JEANS, "xanh đậm", None, 3, 2, 0),
    sample(Category.DRESS, "đỏ", "hoa", 2, 4, 0),
    sample(Category.SHOES, "trắng", None, 2, 2, 0),
]


def mock_provider(image: bytes) -> AiResult:
    """KHÔNG nhìn vào ảnh: chọn một mẫu theo hash, nên cùng một ảnh luôn ra cùng kết quả."""
    index = int.from_bytes(hashlib.sha256(image).digest()[:4]) % len(MOCK_SAMPLES)
    return AiResult(MOCK_SAMPLES[index], model="mock")


def get_provider() -> tuple[Callable[[bytes], AiResult], str]:
    if get_settings().ai_provider == "mock":
        return mock_provider, "mock"
    from app.openai_provider import MODEL, openai_provider  # file đó import ngược lại file này

    return openai_provider, MODEL


def classify(item_id: str, image: bytes) -> Classification:
    """Gọi AI và ghi lại lần gọi vào ai_calls, kể cả khi lỗi."""
    provider, model = get_provider()
    limit = get_settings().ai_daily_limit
    # Vài worker chạy cùng lúc có thể vượt vài lượt, chấp nhận được.
    if model != "mock" and db.ai_calls_today() >= limit:
        raise AiUnavailable(f"Đã hết {limit} lượt AI trong 24 giờ, mai thử lại")
    started = time.monotonic()

    def elapsed_ms() -> int:
        return round((time.monotonic() - started) * 1000)

    try:
        result = provider(image)
    except Exception as exc:
        usage = exc.usage if isinstance(exc, BadAnswer) else {}
        db.record_ai_call(
            item_id, "classify", model, elapsed_ms(), error=type(exc).__name__, **usage
        )
        raise
    db.record_ai_call(
        item_id,
        "classify",
        result.model,
        elapsed_ms(),
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
    )
    return result.classification
