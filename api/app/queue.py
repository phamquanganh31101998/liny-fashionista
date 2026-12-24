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
