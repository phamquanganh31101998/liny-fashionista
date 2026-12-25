"""Số liệu cho Prometheus, ở cổng riêng (`metrics_port`) để không lộ ra ngoài qua /api của nginx.

Số liệu nghiệp vụ được đọc từ Postgres và Redis mỗi lần Prometheus hỏi, nên restart không mất.
"""

import logging
import time
from collections.abc import Callable, Iterator, Mapping
from itertools import product

from prometheus_client import Histogram
from prometheus_client.core import CounterMetricFamily, GaugeMetricFamily, Metric
from prometheus_client.registry import Collector
from sqlalchemy import Connection, text
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.clients import get_engine, get_redis
from app.models import FeedbackStatus, IllustrationStatus, ItemStatus, SuggestionStatus

log = logging.getLogger(__name__)

HTTP_DURATION = Histogram(
    "http_request_duration_seconds",
    "Thời gian xử lý request",
    ["method", "route", "status"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
QUEUES = ("images", "suggestions", "illustrations", "feedback")
PURPOSES = ("classify", "suggest", "draw")


class HttpMetrics:
    """Đo mọi request, trừ các lần kiểm tra sức khoẻ tự động."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"].endswith(("/healthz", "/readyz")):
            await self.app(scope, receive, send)
            return

        status = 500  # lỗi không ai bắt thì chưa kịp có mã trả về

        async def watch(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        started = time.perf_counter()
        try:
            await self.app(scope, receive, watch)
        finally:
            # Dùng mẫu đường dẫn (/items/{item_id}), không dùng đường dẫn thật: mỗi id sẽ thành một
            # chuỗi số liệu riêng và làm đầy Prometheus.
            route = getattr(scope.get("route"), "path", "không có")
            HTTP_DURATION.labels(scope["method"], route, status).observe(
                time.perf_counter() - started
            )


class AppCollector(Collector):
    def __init__(self, checks: Mapping[str, Callable[[], None]]) -> None:
        self.checks = checks

    def describe(self) -> list[Metric]:
        return []  # để lúc đăng ký không gọi collect(), khi đó chưa chắc đã có database

    def collect(self) -> Iterator[Metric]:
        up = GaugeMetricFamily(
            "app_dependency_up", "Dịch vụ API cần có trả lời không", labels=["name"]
        )
        for name, check in self.checks.items():
            up.add_metric([name], self.works(name, check))
        yield up
        # Một nơi hỏng thì vẫn trả các số liệu còn lại.
        for read in (read_queues, read_database):
            try:
                yield from read()
            except Exception:
                log.warning("Không đọc được số liệu: %s", read.__name__, exc_info=True)

    def works(self, name: str, check: Callable[[], None]) -> bool:
        try:
            check()
        except Exception:
            log.warning("Số liệu: %s không trả lời", name)
            return False
        return True


def read_queues() -> list[Metric]:
    waiting = GaugeMetricFamily("app_queue_jobs", "Job đang chờ worker", labels=["queue"])
    for queue in QUEUES:
        waiting.add_metric([queue], get_redis().llen(queue))
    return [waiting]


def read_database() -> list[Metric]:
    with get_engine().connect() as conn:
        return [*ai_metrics(conn), *work_metrics(conn)]


def ai_metrics(conn: Connection) -> list[Metric]:
    rows = conn.execute(
        text(
            "SELECT purpose, model = 'mock' AS mock, error IS NOT NULL AS failed,"
            " count(*) AS calls, sum(cost_usd) AS cost,"
            " sum(input_tokens) AS input, sum(output_tokens) AS output"
            " FROM ai_calls GROUP BY 1, 2, 3"
        )
    ).all()
    # Có sẵn số 0 từ đầu: chuỗi mới hiện ra ở số 1 thì increase() bỏ sót lần đầu tiên.
    calls = {
        (purpose, provider, result): 0
        for purpose, provider, result in product(PURPOSES, ("openai", "mock"), ("ok", "error"))
    }
    cost = dict.fromkeys(PURPOSES, 0.0)
    tokens = dict.fromkeys(product(PURPOSES, ("input", "output")), 0)
    for row in rows:
        key = (row.purpose, "mock" if row.mock else "openai", "error" if row.failed else "ok")
        calls[key] = row.calls
        cost[row.purpose] = cost.get(row.purpose, 0.0) + float(row.cost)
        for direction in ("input", "output"):
            token_key = (row.purpose, direction)
            tokens[token_key] = tokens.get(token_key, 0) + getattr(row, direction)

    calls_metric = CounterMetricFamily(
        "ai_calls", "Số lần gọi AI", labels=["purpose", "provider", "result"]
    )
    for labels, value in calls.items():
        calls_metric.add_metric(labels, value)
    cost_metric = CounterMetricFamily("ai_cost_usd", "Chi phí AI, USD", labels=["purpose"])
    for purpose, value in cost.items():
        cost_metric.add_metric([purpose], value)
    tokens_metric = CounterMetricFamily(
        "ai_tokens", "Số token đã dùng", labels=["purpose", "direction"]
    )
    for labels, value in tokens.items():
        tokens_metric.add_metric(labels, value)

    # Cùng cách đếm với giới hạn AI_DAILY_LIMIT (ai_calls_today trong worker/app/db.py).
    today = conn.scalar(
        text(
            "SELECT count(*) FROM ai_calls"
            " WHERE model <> 'mock' AND created_at > now() - interval '24 hours'"
        )
    )
    return [
        calls_metric,
        cost_metric,
        tokens_metric,
        GaugeMetricFamily("ai_calls_last_24h", "Lần gọi AI thật trong 24 giờ", value=today),
    ]


def work_metrics(conn: Connection) -> list[Metric]:
    metrics: list[Metric] = []
    tables = (
        ("items", ItemStatus),
        ("suggestions", SuggestionStatus),
        ("illustrations", IllustrationStatus),
        ("feedback", FeedbackStatus),
    )
    for table, statuses in tables:
        counts = dict.fromkeys((str(s) for s in statuses), 0)
        counts |= dict(conn.execute(text(f"SELECT status, count(*) FROM {table} GROUP BY 1")).all())
        metric = GaugeMetricFamily(f"app_{table}", f"Số dòng trong {table}", labels=["status"])
        for status, count in counts.items():
            metric.add_metric([status], count)
        metrics.append(metric)

    # Lớn mãi nghĩa là worker chết, hoặc món đồ bị kẹt sau khi job bị kill.
    waiting = conn.scalar(
        text(
            "SELECT coalesce(extract(epoch FROM now() - min(updated_at)), 0) FROM items"
            " WHERE status IN ('pending', 'processing')"
        )
    )
    metrics.append(
        GaugeMetricFamily(
            "app_oldest_unfinished_item_seconds",
            "Món đồ chưa xong lâu nhất đã chờ bao lâu",
            value=float(waiting),
        )
    )
    return metrics
