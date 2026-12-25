import ast
import json
from datetime import date
from pathlib import Path

import pytest

from app import ai
from app import suggest as module
from app.db import History
from app.suggest import (
    NoOutfits,
    OffTopic,
    Outfits,
    describe,
    is_wearable,
    mock_suggest,
    suggest,
    usable,
)

NOTHING = History([], [], [], [])
REQUEST = {"day": date(2026, 12, 24), "wish": "", "holiday": None, "weather": None}


def wardrobe(*kinds: str) -> list[dict]:
    """Món thứ n có id "n"."""
    details = {"colors": ["đen"], "pattern": None, "warmth": 3, "formality": 3, "rain_ok": False}
    return [{"id": str(n), "category": k, "kind": k} | details for n, k in enumerate(kinds, 1)]


def answer(*outfits: list[int], off_topic: bool = False) -> Outfits:
    chosen = [{"title": "t", "reason": "r", "items": items} for items in outfits]
    return Outfits.model_validate({"off_topic": off_topic, "outfits": chosen})


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[Outfits]:
    """Các câu trả lời lần lượt của AI."""
    answers: list[Outfits] = []
    monkeypatch.setattr(ai, "run", lambda *_, **__: answers.pop(0))
    return answers


def test_kinds_exist_in_the_api() -> None:
    source = (Path(__file__).parents[2] / "api/app/models.py").read_text()
    enum = next(
        node
        for node in ast.parse(source).body
        if isinstance(node, ast.ClassDef) and node.name == "CategoryKind"
    )
    in_api = {n.value.value for n in enum.body if isinstance(n, ast.Assign)}
    assert in_api == module.MAIN_KINDS | {"outer", "shoes", "bag", "accessory"}


@pytest.mark.parametrize(
    ("kinds", "expected"),
    [
        (["top", "bottom"], True),
        (["dress"], True),
        (["top", "top", "outer", "bottom", "shoes", "bag", "accessory"], True),
        (["top"], False),
        (["outer", "bottom"], False),  # không có áo mặc trong
        (["dress", "bottom"], False),
        (["top", "bottom", "bottom"], False),
        (["dress", "shoes", "shoes"], False),
    ],
)
def test_wearable(kinds, expected) -> None:
    assert is_wearable(kinds) is expected


def test_only_real_complete_and_different_outfits_are_kept() -> None:
    items = wardrobe("top", "bottom", "dress")
    result = usable(answer([1, 2], [2, 1], [3, 3]), items)
    assert [o["item_ids"] for o in result] == [["1", "2"], ["3"]]
    assert usable(answer([1, 9], [0, 3], [1]), items) == []


def test_asks_again_when_nothing_is_usable(answers) -> None:
    answers += [answer([9]), answer([1])]
    assert suggest(REQUEST, wardrobe("dress"), NOTHING)[0]["item_ids"] == ["1"]


def test_gives_up_after_two_bad_answers(answers) -> None:
    answers += [answer([9])] * 3
    with pytest.raises(NoOutfits):
        suggest(REQUEST, wardrobe("dress"), NOTHING)
    assert len(answers) == 1


def test_does_not_ask_when_the_wardrobe_cannot_dress_anyone(answers) -> None:
    with pytest.raises(NoOutfits, match="chưa đủ đồ"):
        suggest(REQUEST, wardrobe("top", "shoes"), NOTHING)


def test_describe_uses_numbers_and_skips_deleted_items() -> None:
    items = wardrobe("top", "bottom")
    history = History(
        suggested=[["1", "2"], ["1", "deleted"]],
        worn=[(1, ["2", "deleted"])],
        liked=[["1", "2"]],
        disliked=[["deleted"]],
    )
    data = json.loads(describe(REQUEST | {"holiday": "Tết"}, items, history))
    assert data["ngay"] == "Thứ Năm, 24/12/2026"
    assert data["dip"] == "Tết"
    assert data["da_goi_y"] == [[1, 2]]
    assert data["vua_mac"] == [{"ngay_truoc": 1, "do": [2]}]
    assert (data["thich"], data["khong_thich"]) == ([[1, 2]], [])
    assert [item["so"] for item in data["tu_do"]] == [1, 2]


def test_mock_outfits_are_usable() -> None:
    items = wardrobe("top", "top", "bottom", "bottom", "dress", "shoes")
    assert len(usable(mock_suggest(items), items)) == 4


@pytest.mark.parametrize(
    "history",
    [NOTHING._replace(worn=[(1, ["1", "2", "4"])]), NOTHING._replace(disliked=[["1", "2"]])],
)
def test_worn_and_disliked_outfits_are_dropped(answers, history) -> None:
    items = wardrobe("top", "bottom", "dress", "shoes", "shoes")
    # Chỉ đổi giày thì vẫn là bộ vừa mặc.
    answers.append(answer([1, 2, 5], [3, 5]))
    assert [o["item_ids"] for o in suggest(REQUEST, items, history)] == [["3", "5"]]


def test_worn_outfit_is_better_than_nothing(answers) -> None:
    answers.append(answer([1]))
    history = NOTHING._replace(worn=[(1, ["1"])])
    assert suggest(REQUEST, wardrobe("dress"), history)[0]["item_ids"] == ["1"]


@pytest.mark.parametrize("outfits", [[], [[1]]])
def test_off_topic_wish_is_blocked_after_one_call(answers, outfits) -> None:
    # Kể cả khi AI vẫn chọn đồ kèm theo.
    answers += [answer(*outfits, off_topic=True), answer([1])]
    with pytest.raises(OffTopic, match="chỉ nhận ý về quần áo"):
        suggest(REQUEST | {"wish": "giải giúp bài toán"}, wardrobe("dress"), NOTHING)
    assert len(answers) == 1


def test_empty_wish_is_never_blocked(answers) -> None:
    answers.append(answer([1], off_topic=True))
    assert suggest(REQUEST, wardrobe("dress"), NOTHING)[0]["item_ids"] == ["1"]
