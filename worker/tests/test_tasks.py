import httpx2 as httpx
import psycopg
import pytest
from celery.exceptions import Retry, SoftTimeLimitExceeded
from openai import APITimeoutError

from app import db, storage, tasks
from app.ai import AiUnavailable
from app.cutout import NothingFound
from app.db import ItemFiles

FIELDS = {"category_id": "c1", "warmth": 3}


class World:
    """Database và bucket giả, chỉ có một món đồ."""

    def __init__(self) -> None:
        self.item: ItemFiles | None = ItemFiles("original/1.jpg", None)
        self.files = {"original/1.jpg": b"photo"}
        self.error: str | None = None
        self.result: dict | None = None

    def save_cutout(self, _: str, key: str) -> bool:
        if self.item is None:
            return False
        self.item = self.item._replace(cutout_key=key)
        return True

    def finish(self, _: str, fields: dict) -> bool:
        self.result = fields
        return self.item is not None

    def fail(self, _: str, message: str) -> None:
        self.error = message


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> World:
    world = World()
    monkeypatch.setattr(db, "start", lambda _: world.item)
    monkeypatch.setattr(db, "save_cutout", world.save_cutout)
    monkeypatch.setattr(db, "finish", world.finish)
    monkeypatch.setattr(db, "fail", world.fail)
    monkeypatch.setattr(db, "load_categories", list)
    monkeypatch.setattr(storage, "get", world.files.__getitem__)
    monkeypatch.setattr(storage, "put", lambda key, data, _: world.files.update({key: data}))
    monkeypatch.setattr(storage, "delete", world.files.pop)
    monkeypatch.setattr(tasks, "remove_background", lambda data: data + b" cut")
    monkeypatch.setattr(tasks, "classify", lambda *_: FIELDS)
    return world


def raising(exc: Exception):
    def raise_it(*_: object) -> None:
        raise exc

    return raise_it


def run(retries: int = 0) -> None:
    tasks.process_item.push_request(retries=retries, called_directly=False)
    try:
        tasks.process_item.run("1")
    finally:
        tasks.process_item.pop_request()


@pytest.fixture(autouse=True)
def no_broker(monkeypatch: pytest.MonkeyPatch) -> None:
    """retry() gửi lại job vào Redis; ở đây chỉ cần biết nó có được gọi."""
    monkeypatch.setattr(tasks.process_item, "retry", lambda **_: Retry())


def test_saves_the_cutout_and_the_classification(world) -> None:
    run()
    assert world.item.cutout_key == "cutout/1.webp"
    assert world.files["cutout/1.webp"] == b"photo cut"
    assert world.result == FIELDS
    assert world.error is None


def test_deleted_item_is_skipped(world) -> None:
    world.item = None
    run()
    assert list(world.files) == ["original/1.jpg"]


def test_second_run_does_not_cut_again(world, monkeypatch) -> None:
    run()
    monkeypatch.setattr(tasks, "remove_background", raising(AssertionError()))
    seen = []
    monkeypatch.setattr(tasks, "classify", lambda _, image, __: seen.append(image) or FIELDS)
    run()
    assert seen == [b"photo cut"]


def test_item_deleted_midway_leaves_no_file(world, monkeypatch) -> None:
    def delete_then_cut(data: bytes) -> bytes:
        world.item = None
        return data

    monkeypatch.setattr(tasks, "remove_background", delete_then_cut)
    run()
    assert list(world.files) == ["original/1.jpg"]
    assert world.result is None  # đã xoá thì không tốn tiền gọi AI


def test_nothing_found_fails_without_retry(world, monkeypatch) -> None:
    monkeypatch.setattr(tasks, "remove_background", raising(NothingFound()))
    run()
    assert "Không thấy món đồ" in world.error


def test_connection_errors_are_retried_then_fail(world, monkeypatch) -> None:
    monkeypatch.setattr(storage, "get", raising(psycopg.OperationalError()))
    with pytest.raises(Retry):
        run()
    assert world.error is None
    with pytest.raises(psycopg.OperationalError):
        run(retries=3)
    assert world.error


def test_openai_timeout_is_retried(world, monkeypatch) -> None:
    timeout = APITimeoutError(httpx.Request("POST", "http://openai"))
    monkeypatch.setattr(tasks, "classify", raising(timeout))
    with pytest.raises(Retry):
        run()
    assert world.error is None


def test_ai_unavailable_tells_the_user_why(world, monkeypatch) -> None:
    monkeypatch.setattr(tasks, "classify", raising(AiUnavailable("hết lượt")))
    run()
    assert world.error == "hết lượt" and world.item.cutout_key


def test_classify_error_keeps_the_cutout(world, monkeypatch) -> None:
    monkeypatch.setattr(tasks, "classify", raising(ValueError()))
    with pytest.raises(ValueError):
        run()
    assert world.item.cutout_key and world.error


@pytest.mark.parametrize("exc", [SoftTimeLimitExceeded(), ValueError()])
def test_other_errors_fail_at_once(world, monkeypatch, exc) -> None:
    monkeypatch.setattr(tasks, "remove_background", raising(exc))
    with pytest.raises(type(exc)):
        run()
    assert world.error


# --- Gợi ý bộ đồ ---


@pytest.fixture
def suggestion(monkeypatch: pytest.MonkeyPatch) -> dict:
    saved: dict = {}
    monkeypatch.setattr(db, "load_suggestion", lambda _: {"day": None})
    monkeypatch.setattr(db, "ready_items", list)
    monkeypatch.setattr(db, "load_history", lambda _: None)
    monkeypatch.setattr(db, "finish_suggestion", lambda _, outfits: saved.update(outfits=outfits))
    monkeypatch.setattr(db, "fail_suggestion", lambda _, message: saved.update(error=message))
    monkeypatch.setattr(tasks.suggest_outfits, "retry", lambda **_: Retry())
    monkeypatch.setattr(tasks, "suggest", lambda *_: ["bộ 1"])
    return saved


def run_suggest(retries: int = 0) -> None:
    tasks.suggest_outfits.push_request(retries=retries, called_directly=False)
    try:
        tasks.suggest_outfits.run("1")
    finally:
        tasks.suggest_outfits.pop_request()


def test_suggestion_is_saved(suggestion) -> None:
    run_suggest()
    assert suggestion == {"outfits": ["bộ 1"]}


def test_finished_suggestion_is_not_paid_for_twice(suggestion, monkeypatch) -> None:
    monkeypatch.setattr(db, "load_suggestion", lambda _: None)
    monkeypatch.setattr(tasks, "suggest", raising(AssertionError()))
    run_suggest()
    assert not suggestion


@pytest.mark.parametrize("exc", [AiUnavailable("hết lượt"), tasks.NoOutfits("hết lượt")])
def test_suggestion_problems_tell_the_user_why(suggestion, monkeypatch, exc) -> None:
    monkeypatch.setattr(tasks, "suggest", raising(exc))
    run_suggest()
    assert suggestion == {"error": "hết lượt"}


def test_suggestion_connection_errors_are_retried_then_fail(suggestion, monkeypatch) -> None:
    monkeypatch.setattr(tasks, "suggest", raising(psycopg.OperationalError()))
    with pytest.raises(Retry):
        run_suggest()
    assert not suggestion
    with pytest.raises(psycopg.OperationalError):
        run_suggest(retries=2)
    assert suggestion["error"]
