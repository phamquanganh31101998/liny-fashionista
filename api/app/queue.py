"""Gửi job cho worker theo tên task, không import code của worker."""

import uuid
from functools import lru_cache

from celery import Celery

from app.config import get_settings


@lru_cache
def get_celery() -> Celery:
    app = Celery(broker=get_settings().redis_url)
    app.conf.update(
        task_ignore_result=True,
        # Redis hỏng thì báo lỗi ngay, không để người dùng chờ.
        broker_transport_options={"socket_timeout": 2, "socket_connect_timeout": 2},
    )
    return app


def enqueue_item(item_id: uuid.UUID) -> None:
    get_celery().send_task("process_item", args=[str(item_id)], queue="images", retry=False)


def enqueue_suggestion(suggestion_id: uuid.UUID) -> None:
    # Queue riêng: vừa thêm nhiều ảnh thì gợi ý không phải chờ xử lý hết ảnh.
    get_celery().send_task(
        "suggest_outfits", args=[str(suggestion_id)], queue="suggestions", retry=False
    )


def enqueue_illustration(illustration_id: uuid.UUID) -> None:
    get_celery().send_task(
        "draw_outfit", args=[str(illustration_id)], queue="illustrations", retry=False
    )


def enqueue_feedback(feedback_id: uuid.UUID) -> None:
    get_celery().send_task("send_feedback", args=[str(feedback_id)], queue="feedback", retry=False)
