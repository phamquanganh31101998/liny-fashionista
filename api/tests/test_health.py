import pytest
from fastapi.testclient import TestClient

from app import main

# Không dùng `with`: lifespan (tạo bucket) không chạy, nên test không cần Docker.
client = TestClient(main.app)


def ok() -> None:
    pass


def broken() -> None:
    raise ConnectionError("mất kết nối")


def test_healthz_does_not_touch_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "CHECKS", {"database": broken})
    assert client.get("/healthz").status_code == 200


def test_readyz_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "CHECKS", {"database": ok, "redis": ok})
    assert client.get("/readyz").status_code == 200


def test_readyz_names_the_broken_dependency(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main, "CHECKS", {"database": ok, "redis": broken})
    response = client.get("/readyz")
    assert response.status_code == 503
    assert response.json()["checks"] == {"database": "ok", "redis": "error"}
