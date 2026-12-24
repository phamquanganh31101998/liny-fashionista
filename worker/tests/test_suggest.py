import ast
import json
from datetime import date
from pathlib import Path

import pytest

from app import ai
from app import suggest as module
from app.db import History
from app.suggest import NoOutfits, Outfits, describe, is_wearable, mock_suggest, suggest, usable

NOTHING = History([], [], [], [])
REQUEST = {"day": date(2026, 12, 24), "wish": "", "holiday": None, "weather": None}


def wardrobe(*categories: str) -> list[dict]:
    """Món thứ n có id "n"."""
    details = {"colors": ["đen"], "pattern": None, "warmth": 3, "formality": 3, "rain_ok": False}
    return [{"id": str(n), "category": c} | details for n, c in enumerate(categories, 1)]


def answer(*outfits: list[int]) -> Outfits:
    return Outfits.model_validate(
        {"outfits": [{"title": "t", "reason": "r", "items": items} for items in outfits]}
    )


@pytest.fixture
def answers(monkeypatch: pytest.MonkeyPatch) -> list[Outfits]:
    """Các câu trả lời lần lượt của AI."""
    answers: list[Outfits] = []
    monkeypatch.setattr(ai, "run", lambda *_, **__: answers.pop(0))
    return answers


def test_rules_match_the_api() -> None:
    source = (Path(__file__).parents[2] / "api/app/suggestions.py").read_text()
    in_api = {
        node.targets[0].id: {attribute.attr.lower() for attribute in node.value.elts}
        for node in ast.parse(source).body
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Set)
    }
    assert in_api == {"TOPS": set(module.TOPS), "BOTTOMS": set(module.BOTTOMS)}


@pytest.mark.parametrize(
    ("categories", "expected"),
    [
        (["t_shirt", "jeans"], True),
        (["dress"], True),
        (["long_sleeve", "sweater", "puffer", "skirt", "shoes", "bag", "accessory"], True),
        (["t_shirt"], False),
        (["puffer", "jeans"], False),  # không có áo mặc trong
        (["dress", "jeans"], False),
        (["t_shirt", "jeans", "skirt"], False),
        (["dress", "shoes", "shoes"], False),
    ],
)
def test_wearable(categories, expected) -> None:
    assert is_wearable(categories) is expected


def test_only_real_complete_and_different_outfits_are_kept() -> None:
    items = wardrobe("t_shirt", "jeans", "dress")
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
        suggest(REQUEST, wardrobe("t_shirt", "shoes"), NOTHING)


def test_describe_uses_numbers_and_skips_deleted_items() -> None:
    items = wardrobe("t_shirt", "jeans")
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
    items = wardrobe("t_shirt", "sweater", "jeans", "skirt", "dress", "shoes")
    assert len(usable(mock_suggest(items), items)) == 4


@pytest.mark.parametrize(
    "history",
    [NOTHING._replace(worn=[(1, ["1", "2", "4"])]), NOTHING._replace(disliked=[["1", "2"]])],
)
def test_worn_and_disliked_outfits_are_dropped(answers, history) -> None:
    items = wardrobe("t_shirt", "jeans", "dress", "shoes", "shoes")
    # Chỉ đổi giày thì vẫn là bộ vừa mặc.
    answers.append(answer([1, 2, 5], [3, 5]))
    assert [o["item_ids"] for o in suggest(REQUEST, items, history)] == [["3", "5"]]


def test_worn_outfit_is_better_than_nothing(answers) -> None:
    answers.append(answer([1]))
    history = NOTHING._replace(worn=[(1, ["1"])])
    assert suggest(REQUEST, wardrobe("dress"), history)[0]["item_ids"] == ["1"]
