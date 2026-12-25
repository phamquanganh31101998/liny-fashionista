"""OpenAI giả ở tầng HTTP: kiểm tra đúng thứ gửi đi, không tốn tiền."""

import base64
import io
from decimal import Decimal

import httpx2 as httpx
import pytest
from celery.exceptions import Retry
from openai import APITimeoutError, OpenAI
from PIL import Image

from app import ai, db, illustrate, storage, tasks
from app.config import Settings

ITEM = {"category": "Áo len", "kind": "top", "colors": ["be"], "pattern": None, "cutout_key": "a"}
GOOD = {
    "created": 0,
    "data": [{"b64_json": base64.b64encode(b"cat").decode()}],
    "usage": {
        "input_tokens": 1300,
        "input_tokens_details": {"text_tokens": 300, "image_tokens": 1000},
        "output_tokens": 700,
        "total_tokens": 2000,
    },
}


def cutout(color: str = "red", size: tuple[int, int] = (300, 900)) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", size, color).save(out, "WEBP", lossless=True)
    return out.getvalue()


class World:
    def __init__(self) -> None:
        self.items: list[dict] | None = [ITEM]
        self.files = {"a": cutout()}
        self.saved: dict = {}
        self.exists = True
        self.calls: list[tuple] = []
        self.drawn_today = 0
        self.requests: list[httpx.Request] = []
        self.reply: httpx.Response | Exception = httpx.Response(200, json=GOOD)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply

    def finish(self, _: str, key: str, is_mock: bool) -> bool:
        if self.exists:
            self.saved = {"key": key, "is_mock": is_mock}
        return self.exists


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    world = World()
    use(monkeypatch, "openai")
    http = httpx.Client(transport=httpx.MockTransport(world.handle))
    client = OpenAI(api_key="test", max_retries=0, http_client=http)
    monkeypatch.setattr(ai, "get_client", lambda: client)
    monkeypatch.setattr(db, "ai_calls_today", lambda: 0)
    monkeypatch.setattr(db, "drawings_today", lambda: world.drawn_today)
    monkeypatch.setattr(db, "record_ai_call", lambda *a, **k: world.calls.append((a, k)))
    monkeypatch.setattr(db, "load_illustration", lambda _: world.items)
    monkeypatch.setattr(db, "finish_illustration", world.finish)
    monkeypatch.setattr(db, "fail_illustration", lambda _, error: world.saved.update(error=error))
    monkeypatch.setattr(storage, "get", world.files.__getitem__)
    monkeypatch.setattr(storage, "put", lambda key, data, _: world.files.update({key: data}))
    monkeypatch.setattr(storage, "delete", world.files.pop)
    monkeypatch.setattr(tasks.draw_outfit, "retry", lambda **_: Retry())
    return world


def use(monkeypatch: pytest.MonkeyPatch, provider: str) -> None:
    settings = Settings(ai_provider=provider, openai_api_key="x")
    for module in (ai, illustrate, tasks):
        monkeypatch.setattr(module, "get_settings", lambda: settings)


def run(retries: int = 0) -> None:
    tasks.draw_outfit.push_request(retries=retries, called_directly=False)
    try:
        tasks.draw_outfit.run("1")
    finally:
        tasks.draw_outfit.pop_request()


def test_draws_saves_and_records_the_cost(world) -> None:
    run()
    assert world.saved == {"key": "illustration/1.webp", "is_mock": False}
    assert world.files["illustration/1.webp"] == b"cat"
    [(args, kwargs)] = world.calls
    assert args[:3] == (None, "draw", illustrate.MODEL)
    # 300 * 5 + 1000 * 8 + 700 * 30, chia 1 triệu
    assert kwargs["cost_usd"] == Decimal("0.0305")


def test_sends_one_sheet_at_the_agreed_quality(world) -> None:
    run()
    [request] = world.requests
    body = request.content
    assert request.url.path.endswith("/images/edits")
    assert body.count(b"filename=") == 1
    for value in (illustrate.MODEL, "low", "1024x1536", "Áo len"):
        assert value.encode() in body


def test_daily_limit_stops_before_paying(world) -> None:
    world.drawn_today = 5
    run()
    assert "5 lượt vẽ" in world.saved["error"]
    assert not world.requests and not world.calls


def test_mock_is_free_and_marked(world, monkeypatch) -> None:
    use(monkeypatch, "mock")
    world.drawn_today = 99
    run()
    assert world.saved["is_mock"] and not world.requests
    assert Image.open(io.BytesIO(world.files["illustration/1.webp"])).size == (1024, 1536)


def test_finished_drawing_is_not_paid_for_twice(world) -> None:
    world.items = None
    run()
    assert not world.requests and not world.saved


def error(status: int, code: str) -> httpx.Response:
    return httpx.Response(status, json={"error": {"message": "x", "code": code}})


def test_refused_jobs_are_retried_then_fail(world) -> None:
    world.reply = error(429, "rate_limit_exceeded")
    with pytest.raises(Retry):
        run()
    assert not world.saved
    with pytest.raises(ai.RateLimitError):
        run(retries=2)
    assert world.saved["error"]


def test_timeout_is_not_retried_because_it_may_have_cost_money(world) -> None:
    world.reply = httpx.ReadTimeout("chậm")
    with pytest.raises(APITimeoutError):
        run()
    assert world.saved["error"] and len(world.requests) == 1


@pytest.mark.parametrize(
    ("reply", "message"),
    [
        (error(400, "moderation_blocked"), "từ chối"),
        (error(403, "x"), "xác minh"),
        (error(401, "invalid_api_key"), "API key"),
    ],
)
def test_the_user_is_told_why(world, reply, message) -> None:
    world.reply = reply
    run()
    assert message in world.saved["error"]


def test_outfit_deleted_midway_leaves_no_file(world) -> None:
    world.exists = False
    run()
    assert list(world.files) == ["a"]


def test_a_paid_drawing_that_cannot_be_saved_is_not_retried(world, monkeypatch) -> None:
    def broken(*_: object) -> None:
        raise ConnectionError

    monkeypatch.setattr(storage, "put", broken)
    with pytest.raises(ConnectionError):
        run()
    assert len(world.requests) == 1 and "chưa lưu được" in world.saved["error"]


@pytest.mark.parametrize("count", [1, 2, 3, 5, 8])
def test_every_piece_is_fully_on_the_sheet(count) -> None:
    colors = ["red", "lime", "blue", "yellow", "cyan", "magenta", "white", "black"][:count]
    sheet = illustrate.make_sheet([cutout(color) for color in colors])
    assert sheet.size == (1024, 1024)
    assert len(sheet.getcolors()) == count + 1  # các món và nền
    edges = [sheet.getpixel((x, y)) for x in (0, 1023) for y in (0, 1023)]
    assert set(edges) == {illustrate.BACKGROUND}
