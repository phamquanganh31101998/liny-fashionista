"""Phần dùng chung khi gọi AI: chọn OpenAI hay mock, giới hạn số lần gọi, ghi token và chi phí."""

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from decimal import Decimal
from functools import lru_cache
from typing import Any, Literal, NamedTuple

from openai import (
    APIConnectionError,
    AuthenticationError,
    InternalServerError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)
from openai.types.responses import Response
from pydantic import BaseModel, ValidationError

from app import db
from app.config import get_settings
from app.metrics import AI_DURATION

MODEL = "gpt-6-luna"
# USD cho 1 triệu token, xem ngày 2026-12-24: https://developers.openai.com/api/docs/pricing
# Đổi MODEL thì phải sửa giá theo. Bỏ qua giá riêng của cache, vì prompt ở đây ngắn.
INPUT_PRICE = Decimal("0.10")
OUTPUT_PRICE = Decimal("0.50")

# Lỗi tạm thời, đáng để thử lại. APIConnectionError gồm cả quá thời gian chờ.
TRANSIENT = (APIConnectionError, InternalServerError, RateLimitError)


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


class AiResult[T](NamedTuple):
    answer: T
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal


def run[T](
    purpose: str,
    *,
    mock: Callable[[], T],
    real: Callable[[], AiResult[T]],
    item_id: str | None = None,
    model: str = MODEL,
) -> T:
    """Gọi AI và ghi lại lần gọi vào ai_calls, kể cả khi lỗi."""
    settings = get_settings()
    is_mock = settings.ai_provider == "mock"
    model = "mock" if is_mock else model
    limit = settings.ai_daily_limit
    # Vài worker chạy cùng lúc có thể vượt vài lượt, chấp nhận được.
    if not is_mock and db.ai_calls_today() >= limit:
        raise AiUnavailable(f"Đã hết {limit} lượt AI trong 24 giờ, mai thử lại")

    started = time.monotonic()

    def record(**details: Any) -> None:
        seconds = time.monotonic() - started
        AI_DURATION.labels(purpose).observe(seconds)
        duration_ms = round(seconds * 1000)
        db.record_ai_call(item_id, purpose, model, duration_ms, **details)

    try:
        result = AiResult(mock(), 0, 0, Decimal(0)) if is_mock else real()
    except Exception as exc:
        record(error=type(exc).__name__, **(exc.usage if isinstance(exc, BadAnswer) else {}))
        raise
    record(
        input_tokens=result.input_tokens,
        output_tokens=result.output_tokens,
        cost_usd=result.cost_usd,
    )
    return result.answer


@lru_cache
def get_client() -> OpenAI:
    # Celery lo việc thử lại, để mỗi lần gọi đều được ghi vào ai_calls.
    # 20s: hai lần gọi, hoặc một lần kèm tách nền, vẫn dưới giới hạn 45s của một job.
    key = get_settings().openai_api_key.get_secret_value()
    return OpenAI(api_key=key, timeout=20, max_retries=0)


@contextmanager
def account_problems() -> Iterator[None]:
    """Đổi lỗi về tài khoản OpenAI thành câu người dùng hiểu được, và không thử lại."""
    try:
        yield
    except PermissionDeniedError as exc:
        # Model vẽ tranh thường đòi xác minh tài khoản trước.
        raise AiUnavailable(
            "OpenAI chưa cho tài khoản này dùng model, kiểm tra key và mục xác minh tổ chức"
        ) from exc
    except AuthenticationError as exc:
        raise AiUnavailable("OpenAI không nhận API key, cần kiểm tra lại cấu hình") from exc
    except RateLimitError as exc:
        # Cùng mã 429 với gọi quá nhanh, nhưng hết tiền thì thử lại cũng vô ích.
        if exc.code == "insufficient_quota":
            raise AiUnavailable("Tài khoản OpenAI đã hết tiền, cần nạp thêm") from exc
        raise


def ask[T: BaseModel](
    answer_type: type[T],
    instructions: str,
    content: list[dict[str, Any]],
    *,
    effort: Literal["low", "medium"] = "low",
    max_output_tokens: int = 2000,  # gồm cả phần suy luận; chặn trên cho chi phí một lần gọi
) -> AiResult[T]:
    with account_problems():
        response = get_client().responses.create(
            model=MODEL,
            instructions=instructions,
            input=[{"role": "user", "content": content}],
            text={
                "format": {
                    "type": "json_schema",
                    "name": answer_type.__name__.lower(),
                    "schema": answer_type.model_json_schema(),
                    "strict": True,
                }
            },
            reasoning={"effort": effort},
            max_output_tokens=max_output_tokens,
            store=False,
        )
    return read(answer_type, response)


def read[T: BaseModel](answer_type: type[T], response: Response) -> AiResult[T]:
    """Đọc câu trả lời. Dùng không được thì vẫn phải báo số token, vì đã mất tiền."""
    usage = response.usage
    tokens_in, tokens_out = (usage.input_tokens, usage.output_tokens) if usage else (0, 0)
    cost = (tokens_in * INPUT_PRICE + tokens_out * OUTPUT_PRICE) / 1_000_000
    try:
        # Bị từ chối hoặc bị cắt giữa chừng thì chữ trả về rỗng hoặc không phải JSON trọn vẹn.
        answer = answer_type.model_validate_json(response.output_text)
    except ValidationError as exc:
        raise BadAnswer(f"status={response.status}", tokens_in, tokens_out, cost) from exc
    return AiResult(answer, tokens_in, tokens_out, cost)
