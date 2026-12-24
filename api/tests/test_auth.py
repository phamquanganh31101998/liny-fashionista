import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisDown
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import auth, users
from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models import LoginSession, User

PASSWORD = "mat-khau-thu-nghiem"
PUBLIC = {"/healthz", "/readyz", "/auth/login", "/auth/logout"}


class FakeRedis:
    """Chỉ đủ cho bộ đếm. Redis thật được kiểm tra bằng scripts/smoke.sh."""

    def __init__(self) -> None:
        self.counts: dict[str, int] = {}
        self.pending: list[int | bool] = []

    def pipeline(self) -> "FakeRedis":
        return self

    def __enter__(self) -> "FakeRedis":
        self.pending = []
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def incr(self, key: str) -> "FakeRedis":
        self.counts[key] = self.counts.get(key, 0) + 1
        self.pending.append(self.counts[key])
        return self

    def expire(self, *_: object, nx: bool) -> "FakeRedis":
        self.pending.append(nx)
        return self

    def execute(self) -> list[int | bool]:
        return self.pending

    def delete(self, key: str) -> None:
        self.counts.pop(key, None)


@pytest.fixture
def client(db: Session, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    for name in ("REDIS_URL", "S3_ENDPOINT", "S3_BUCKET"):
        monkeypatch.setenv(name, "unused")
    get_settings.cache_clear()
    redis = FakeRedis()
    monkeypatch.setattr(auth, "get_redis", lambda: redis)
    app.dependency_overrides[get_db] = lambda: db
    users.set_password(db, "Linh", PASSWORD)
    # https: cookie có Secure nên client chỉ gửi lại qua HTTPS.
    yield TestClient(app, base_url="https://testserver")
    app.dependency_overrides.clear()
    get_settings.cache_clear()


def login(client: TestClient, username: str = "linh", password: str = PASSWORD):
    return client.post("/auth/login", json={"username": username, "password": password})


def test_every_other_endpoint_needs_login(client: TestClient) -> None:
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if path in PUBLIC:
            continue
        for method in methods:
            url = path.replace("{item_id}", str(uuid.uuid4()))
            assert client.request(method, url).status_code == 401, f"{method} {path}"
            checked += 1
    assert checked >= 7


def test_login_then_logout(client: TestClient) -> None:
    response = login(client, username=" LINH ")
    assert response.status_code == 204
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    assert client.get("/items").status_code == 200

    token = client.cookies["session"]
    assert client.post("/auth/logout").status_code == 204
    # Dùng lại cookie cũ cũng không được.
    assert client.get("/items", headers={"Cookie": f"session={token}"}).status_code == 401


def test_database_never_holds_the_token_or_password(client: TestClient, db: Session) -> None:
    login(client)
    assert db.scalars(select(LoginSession.token_hash)).one() != client.cookies["session"]
    assert PASSWORD not in db.scalars(select(User.password_hash)).one()


def test_wrong_password_and_unknown_user_look_the_same(client: TestClient) -> None:
    wrong = login(client, password="sai")
    unknown = login(client, username="nguoi-la")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_expired_session_is_rejected(client: TestClient, db: Session) -> None:
    login(client)
    db.execute(update(LoginSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert client.get("/items").status_code == 401


def test_too_many_attempts_block_even_the_right_password(client: TestClient) -> None:
    for _ in range(auth.MAX_ATTEMPTS):
        assert login(client, password="sai").status_code == 401
    assert login(client).status_code == 429


def test_successful_login_resets_the_counter(client: TestClient) -> None:
    for _ in range(auth.MAX_ATTEMPTS - 1):
        login(client, password="sai")
    assert login(client).status_code == 204
    assert login(client, password="sai").status_code == 401


def test_no_login_when_attempts_cannot_be_counted(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down() -> None:
        raise RedisDown

    monkeypatch.setattr(auth, "get_redis", down)
    assert login(client).status_code == 503


def test_changing_the_password_signs_out_every_device(client: TestClient, db: Session) -> None:
    login(client)
    users.set_password(db, "linh", "mat-khau-moi-khac")
    assert client.get("/items").status_code == 401
    assert login(client).status_code == 401
    assert login(client, password="mat-khau-moi-khac").status_code == 204


def test_removing_a_user_signs_them_out(client: TestClient, db: Session) -> None:
    login(client)
    assert users.remove(db, "Linh")
    assert client.get("/items").status_code == 401
    assert not users.remove(db, "linh")


def test_short_password_is_rejected(db: Session) -> None:
    with pytest.raises(ValueError, match="ít nhất 10"):
        users.set_password(db, "linh", "ngan")
