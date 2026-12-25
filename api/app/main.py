import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Response, status
from fastapi.concurrency import run_in_threadpool
from prometheus_client import REGISTRY, start_http_server
from sqlalchemy import text

from app.auth import require_user
from app.auth import router as auth_router
from app.categories import router as categories_router
from app.clients import ensure_bucket, get_engine, get_redis, get_s3
from app.config import get_settings
from app.feedback import router as feedback_router
from app.illustrations import router as illustrations_router
from app.items import router as items_router
from app.metrics import AppCollector, HttpMetrics
from app.outfits import router as outfits_router
from app.suggestions import router as suggestions_router
from app.today import router as today_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    await run_in_threadpool(ensure_bucket)
    server, _thread = start_http_server(get_settings().metrics_port)
    yield
    await run_in_threadpool(server.shutdown)
    server.server_close()


app = FastAPI(title="Liny Fashionista API", version="0.1.0", lifespan=lifespan)
app.add_middleware(HttpMetrics)
app.include_router(auth_router)
for router in (
    items_router,
    categories_router,
    today_router,
    suggestions_router,
    outfits_router,
    illustrations_router,
    feedback_router,
):
    app.include_router(router, dependencies=[Depends(require_user)])


def check_database() -> None:
    with get_engine().connect() as conn:
        conn.execute(text("SELECT 1"))


def check_redis() -> None:
    get_redis().ping()


def check_storage() -> None:
    get_s3().head_bucket(Bucket=get_settings().s3_bucket)


CHECKS: dict[str, Callable[[], None]] = {
    "database": check_database,
    "redis": check_redis,
    "storage": check_storage,
}
REGISTRY.register(AppCollector(CHECKS))


@app.get("/healthz", tags=["health"])
def healthz() -> dict:
    """Liveness: process còn sống. Không kiểm tra phụ thuộc, để DB chập chờn không làm API bị
    restart liên tục."""
    return {"status": "ok"}


@app.get("/readyz", tags=["health"])
def readyz(response: Response) -> dict:
    """Readiness: đã nhận request được chưa (Postgres, Redis và storage đều trả lời)."""
    results: dict[str, str] = {}
    for name, check in CHECKS.items():
        try:
            check()
            results[name] = "ok"
        except Exception:
            log.warning("readyz: %s không sẵn sàng", name, exc_info=True)
            results[name] = "error"

    ready = all(result == "ok" for result in results.values())
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {"status": "ok" if ready else "unavailable", "checks": results}
