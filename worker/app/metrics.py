"""Số liệu cho Prometheus. Job chạy ở process con còn trang số liệu ở process chính, nên
prometheus_client gom số qua các file trong một thư mục tạm (multiprocess mode).

Chi phí và số lần gọi AI do API đọc từ bảng ai_calls, không đếm ở đây.
"""

import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any

# Phải đặt trước khi import prometheus_client.
METRICS_DIR = Path(
    os.environ.setdefault(
        "PROMETHEUS_MULTIPROC_DIR", str(Path(tempfile.gettempdir()) / "fashionista-worker-metrics")
    )
)

from celery.signals import (  # noqa: E402
    task_postrun,
    task_prerun,
    worker_init,
    worker_process_init,
    worker_ready,
)
from prometheus_client import (  # noqa: E402
    CollectorRegistry,
    Gauge,
    Histogram,
    start_http_server,
)
from prometheus_client.multiprocess import MultiProcessCollector  # noqa: E402

from app.config import get_settings  # noqa: E402

TASK_DURATION = Histogram(
    "worker_task_duration_seconds",
    "Thời gian chạy một job",
    ["task", "state"],
    buckets=(0.25, 0.5, 1, 2, 3, 5, 8, 12, 20, 30, 45, 60, 90, 150),
)
AI_DURATION = Histogram(
    "worker_ai_call_duration_seconds",
    "Thời gian chờ AI trả lời, kể cả lần lỗi",
    ["purpose"],
    buckets=(0.5, 1, 2, 3, 5, 8, 12, 16, 20, 25, 40, 60, 90, 120),
)

started: dict[str, float] = {}


@worker_init.connect
def clear_old_files(**_: Any) -> None:
    """Chỉ worker mới gửi signal này, `celery inspect` của healthcheck thì không."""
    shutil.rmtree(METRICS_DIR, ignore_errors=True)
    METRICS_DIR.mkdir(parents=True)


@worker_process_init.connect
def start_from_zero(**_: Any) -> None:
    """Có sẵn số 0, nếu không increase() bỏ sót job đầu tiên."""
    for task in ("process_item", "suggest_outfits", "draw_outfit", "send_feedback"):
        for state in ("SUCCESS", "RETRY", "FAILURE"):
            TASK_DURATION.labels(task, state)
    for purpose in ("classify", "suggest", "draw"):
        AI_DURATION.labels(purpose)


@worker_ready.connect
def serve(**_: Any) -> None:
    settings = get_settings()
    # Tạo ở đây chứ không ở đầu file: thước đo không có nhãn ghi file ngay khi được tạo.
    limit = Gauge(
        "ai_daily_limit", "Số lần gọi AI thật tối đa trong 24 giờ", multiprocess_mode="mostrecent"
    )
    limit.set(settings.ai_daily_limit)
    registry = CollectorRegistry()
    MultiProcessCollector(registry)
    start_http_server(settings.metrics_port, registry=registry)


@task_prerun.connect
def task_started(task_id: str, **_: Any) -> None:
    started[task_id] = time.perf_counter()


@task_postrun.connect
def task_finished(task_id: str, task: Any, state: str | None = None, **_: Any) -> None:
    begin = started.pop(task_id, None)
    if begin is not None:
        TASK_DURATION.labels(task.name, state or "FAILURE").observe(time.perf_counter() - begin)
