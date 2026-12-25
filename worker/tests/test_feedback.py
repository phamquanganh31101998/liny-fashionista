"""Trello giả ở tầng HTTP: kiểm tra đúng thứ gửi đi, không tạo thẻ thật."""

import json

import httpx2 as httpx
import psycopg
import pytest
from celery.exceptions import Retry
from pydantic import ValidationError

from app import db, resend_feedback, tasks, trello
from app.config import Settings

TRELLO = {
    "trello_api_key": "key1",
    "trello_token": "token1",
    "trello_bug_list_id": "bugs",
    "trello_idea_list_id": "ideas",
}
FEEDBACK = {
    "kind": "bug",
    "message": "Ảnh bị ngược\nkhi chụp ngang",
    "username": "linh",
    "sent_at": "25/12/2026 09:00",
}


class World:
    def __init__(self) -> None:
        self.feedback: dict | None = FEEDBACK
        self.reply: httpx.Response | Exception = httpx.Response(
            200, json={"shortUrl": "https://trello.com/c/1"}
        )
        self.requests: list[httpx.Request] = []
        self.saved: dict = {}

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    world = World()
    settings = Settings(**TRELLO)
    for module in (tasks, trello, resend_feedback):
        monkeypatch.setattr(module, "get_settings", lambda: settings)
    client = httpx.Client(transport=httpx.MockTransport(world.handle))
    monkeypatch.setattr(trello, "post", client.post)
    monkeypatch.setattr(db, "load_feedback", lambda _: world.feedback)
    monkeypatch.setattr(db, "finish_feedback", lambda _, url: world.saved.update(url=url))
    monkeypatch.setattr(db, "fail_feedback", lambda _, error: world.saved.update(error=error))
    monkeypatch.setattr(tasks.send_feedback, "retry", lambda **_: Retry())
    return world


def run(retries: int = 0) -> None:
    tasks.send_feedback.push_request(retries=retries, called_directly=False)
    try:
        tasks.send_feedback.run("1")
    finally:
        tasks.send_feedback.pop_request()


def test_creates_a_card(world) -> None:
    run()
    [request] = world.requests
    card = json.loads(request.content)
    assert card["idList"] == "bugs"
    assert card["name"] == "[Lỗi] Ảnh bị ngược khi chụp ngang"
    assert card["desc"].startswith(FEEDBACK["message"]) and "linh" in card["desc"]
    assert world.saved == {"url": "https://trello.com/c/1"}
    # Key và token không nằm trong địa chỉ, vì địa chỉ hay bị ghi vào log.
    assert str(request.url) == trello.URL
    assert "key1" in request.headers["Authorization"]
    assert "token1" in request.headers["Authorization"]


def test_ideas_go_to_their_own_list_with_a_short_title(world) -> None:
    world.feedback = FEEDBACK | {"kind": "idea", "message": "a" * 500}
    run()
    card = json.loads(world.requests[0].content)
    assert card["idList"] == "ideas"
    assert len(card["name"]) == len("[Góp ý] ") + trello.MAX_TITLE
    assert "a" * 500 in card["desc"]


def test_sent_feedback_does_not_make_a_second_card(world) -> None:
    world.feedback = None
    run()
    assert not world.requests


@pytest.mark.parametrize(
    "reply", [httpx.Response(429), httpx.Response(503), httpx.ConnectTimeout("chậm")]
)
def test_temporary_problems_are_retried_then_fail(world, reply) -> None:
    world.reply = reply
    with pytest.raises(Retry):
        run()
    assert not world.saved
    with pytest.raises(trello.TRANSIENT):
        run(retries=3)
    assert world.saved["error"]


def test_wrong_token_fails_at_once(world) -> None:
    world.reply = httpx.Response(401, text="invalid token")
    with pytest.raises(trello.TrelloRejected):
        run()
    assert "401" in world.saved["error"] and "token1" not in world.saved["error"]


def test_database_error_after_the_card_is_not_retried(world, monkeypatch) -> None:
    def broken(*_: object) -> None:
        raise psycopg.OperationalError

    monkeypatch.setattr(db, "finish_feedback", broken)
    with pytest.raises(psycopg.OperationalError):
        run()
    assert len(world.requests) == 1


def test_without_trello_nothing_is_sent(world, monkeypatch) -> None:
    monkeypatch.setattr(tasks, "get_settings", Settings)
    run()
    assert not world.requests and not world.saved


def test_resend_queues_everything_unsent(world, monkeypatch) -> None:
    sent: list[str] = []
    monkeypatch.setattr(db, "unsent_feedback", lambda: ["1", "2"])
    monkeypatch.setattr(tasks.send_feedback, "delay", sent.append)
    assert resend_feedback.main() == 0
    assert sent == ["1", "2"]


def test_half_configured_trello_stops_the_worker() -> None:
    with pytest.raises(ValidationError, match="TRELLO_"):
        Settings(trello_api_key="key1")
    assert "token1" not in repr(Settings(**TRELLO))
