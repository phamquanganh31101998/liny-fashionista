from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY, CollectorRegistry
from sqlalchemy.orm import Session

from app import metrics
from app.metrics import AppCollector, HttpMetrics
from app.models import AiCall, ItemStatus
from tests.conftest import ready_item


class FakeRedis:
    def llen(self, queue: str) -> int:
        return {"images": 3, "suggestions": 0, "illustrations": 0, "feedback": 0}[queue]


@pytest.fixture
def value(db: Session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(metrics, "get_engine", db.get_bind)
    monkeypatch.setattr(metrics, "get_redis", FakeRedis)
    registry = CollectorRegistry()
    registry.register(AppCollector({"database": lambda: None}))
    return lambda name, **labels: registry.get_sample_value(name, labels)


def call(**overrides: object) -> AiCall:
    values = {"purpose": "classify", "model": "gpt", "duration_ms": 1, "cost_usd": Decimal("0.01")}
    return AiCall(**values | overrides)


def test_cost_is_summed_by_purpose(db, value) -> None:
    db.add_all([call(input_tokens=10), call(error="BadAnswer"), call(model="mock", cost_usd=0)])
    db.commit()
    assert value("ai_cost_usd_total", purpose="classify") == pytest.approx(0.02)
    assert value("ai_tokens_total", purpose="classify", direction="input") == 10
    for provider, result, count in [("openai", "ok", 1), ("openai", "error", 1), ("mock", "ok", 1)]:
        labels = {"purpose": "classify", "provider": provider, "result": result}
        assert value("ai_calls_total", **labels) == count


def test_starts_from_zero_when_nothing_happened(value) -> None:
    assert value("ai_cost_usd_total", purpose="suggest") == 0
    assert value("app_items", status="failed") == 0
    assert value("app_oldest_unfinished_item_seconds") == 0


def test_daily_count_matches_the_limit_rule(db, value) -> None:
    yesterday = datetime.now(UTC) - timedelta(hours=25)
    db.add_all([call(), call(model="mock"), call(created_at=yesterday)])
    db.commit()
    assert value("ai_calls_last_24h") == 1


def test_stuck_items_and_queues(db, value) -> None:
    old = datetime.now(UTC) - timedelta(minutes=30)
    db.add_all([ready_item(status=ItemStatus.PROCESSING, updated_at=old), ready_item()])
    db.commit()
    assert value("app_oldest_unfinished_item_seconds") == pytest.approx(1800, abs=30)
    assert value("app_items", status="ready") == 1
    assert value("app_queue_jobs", queue="images") == 3


def test_broken_dependencies_do_not_hide_the_rest(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> None:
        raise ConnectionError

    monkeypatch.setattr(metrics, "get_engine", broken)
    monkeypatch.setattr(metrics, "get_redis", FakeRedis)
    registry = CollectorRegistry()
    registry.register(AppCollector({"database": broken, "redis": lambda: None}))
    assert registry.get_sample_value("app_dependency_up", {"name": "database"}) == 0
    assert registry.get_sample_value("app_dependency_up", {"name": "redis"}) == 1
    assert registry.get_sample_value("app_queue_jobs", {"queue": "images"}) == 3


def test_requests_are_grouped_by_route() -> None:
    app = FastAPI()
    app.add_middleware(HttpMetrics)
    router = APIRouter(prefix="/things")

    @router.get("/{thing_id}")
    def thing(thing_id: int) -> None: ...

    app.include_router(router)

    @app.get("/boom/{n}")
    def boom(n: int) -> None:
        raise RuntimeError

    @app.get("/healthz")
    def healthz() -> None: ...

    def count(route: str, status: int) -> float:
        labels = {"method": "GET", "route": route, "status": str(status)}
        return REGISTRY.get_sample_value("http_request_duration_seconds_count", labels) or 0

    client = TestClient(app, raise_server_exceptions=False)
    for path in ("/boom/1", "/boom/2", "/things/x", "/wp-admin", "/healthz"):
        client.get(path)
    assert count("/boom/{n}", 500) == 2
    assert count("/things/{thing_id}", 422) == 1
    assert count("không có", 404) == 1
    assert count("/healthz", 200) == 0
