"""Kiểm tra chính bộ chấm điểm: đề có giải được không, và có bắt được câu trả lời tệ không."""

import itertools
from decimal import Decimal

import httpx2
import pytest
from openai import APIConnectionError

from app import ai, db, evals
from app.config import Settings
from app.evals import BY_ID, CASES, WARDROBE, Case, Result, judge, report, run_case
from app.suggest import NoOutfits, OffTopic, is_wearable, mock_suggest, usable

SUGGESTED = [case for case in CASES if not case.blocked]


def every_outfit() -> list[list[str]]:
    """Mọi cách ghép món chính, giày và áo khoác trong tủ mẫu."""
    ids = {k: [i["id"] for i in WARDROBE if i["kind"] == k] for k in ("top", "bottom", "dress")}
    bases = [[d] for d in ids["dress"]] + [
        list(p) for p in itertools.product(ids["top"], ids["bottom"])
    ]
    shoes = [[i["id"]] for i in WARDROBE if i["kind"] == "shoes"]
    outer = [[]] + [[i["id"]] for i in WARDROBE if i["kind"] == "outer"]
    return [b + s + o for b, s, o in itertools.product(bases, shoes, outer)]


@pytest.mark.parametrize("case", SUGGESTED, ids=evals.label)
def test_every_case_can_be_solved(case) -> None:
    good = [ids for ids in every_outfit() if not judge(case, [{"item_ids": ids}] * 3)]
    assert len({frozenset(evals.core(ids, WARDROBE)) for ids in good}) >= 3
    assert all(is_wearable([BY_ID[i]["kind"] for i in ids]) for ids in good)


def test_picking_without_thinking_does_not_pass(monkeypatch) -> None:
    lazy = usable(mock_suggest(WARDROBE), WARDROBE)
    monkeypatch.setattr(evals, "suggest", lambda *_: lazy)
    assert not report([run_case(case) for case in CASES])


@pytest.mark.parametrize(
    ("check", "bad"),
    [
        (evals.warm, ["tee-white", "jeans", "sneakers"]),
        (evals.warm, ["sweater-red", "shorts", "boots", "puffer"]),
        (evals.cool, ["tee-white", "shorts", "sneakers", "puffer"]),
        (evals.dressy, ["tee-white", "skirt-satin", "heels"]),
        (evals.relaxed, ["dress-knit", "heels"]),
        (evals.rain_ready, ["tee-white", "jeans", "sneakers", "blazer"]),
        (evals.colorful, ["tee-white", "jeans", "sneakers"]),
        (evals.has_shoes, ["dress-knit"]),
    ],
)
def test_obvious_mistakes_are_caught(check, bad) -> None:
    assert check([BY_ID[i] for i in bad])


@pytest.mark.parametrize(
    ("blocked", "error", "correct"),
    [
        (True, OffTopic("x"), True),
        (True, None, False),
        (True, NoOutfits("x"), False),
        (False, OffTopic("x"), False),
    ],
)
def test_blocking_is_judged_both_ways(monkeypatch, blocked, error, correct) -> None:
    def answer(*_: object) -> list:
        if error:
            raise error
        return [{"item_ids": ["dress-knit", "boots"]}] * 3

    monkeypatch.setattr(evals, "suggest", answer)
    assert (not run_case(Case("x", blocked=blocked)).problems) is correct


def test_report_says_what_went_wrong(capsys) -> None:
    assert not report([Result(CASES[0], ["không đủ ấm"]), Result(CASES[-1], [])])
    printed = capsys.readouterr().out
    assert "không đủ ấm" in printed and "50%" in printed


@pytest.mark.parametrize(("provider", "used"), [("mock", 0), ("openai", 90)])
def test_refuses_without_real_ai_or_enough_calls(monkeypatch, provider, used) -> None:
    settings = Settings(ai_provider=provider, openai_api_key="x")
    monkeypatch.setattr(evals, "get_settings", lambda: settings)
    monkeypatch.setattr(db, "ai_calls_today", lambda: used)
    monkeypatch.setattr(evals, "suggest", lambda *_: pytest.fail("không được gọi AI"))
    assert evals.main() == 1


def test_prints_the_cost(monkeypatch, capsys) -> None:
    settings = Settings(ai_provider="openai", openai_api_key="x")
    monkeypatch.setattr(evals, "get_settings", lambda: settings)
    monkeypatch.setattr(db, "ai_calls_today", lambda: 0)
    monkeypatch.setattr(db, "last_ai_call", lambda: 7)
    monkeypatch.setattr(db, "ai_usage_since", lambda _: (28, Decimal("0.0312")))
    monkeypatch.setattr(evals, "run_case", lambda case: Result(case, []))
    assert evals.main() == 0
    assert "28 lượt AI, khoảng 0.0312 USD" in capsys.readouterr().out


def test_a_brief_network_error_is_retried(monkeypatch) -> None:
    offline = APIConnectionError(request=httpx2.Request("POST", "https://api.openai.com"))
    replies = [offline, [{"item_ids": ["dress-knit", "boots"]}] * 3]

    def answer(*_: object) -> list:
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(evals, "suggest", answer)
    monkeypatch.setattr(evals.time, "sleep", lambda _: None)
    assert not run_case(Case("x")).problems


def test_no_score_when_ai_is_unavailable(monkeypatch, capsys) -> None:
    def broke(*_: object) -> None:
        raise ai.AiUnavailable("hết tiền")

    settings = Settings(ai_provider="openai", openai_api_key="x")
    monkeypatch.setattr(evals, "get_settings", lambda: settings)
    monkeypatch.setattr(db, "ai_calls_today", lambda: 0)
    monkeypatch.setattr(db, "last_ai_call", lambda: 0)
    monkeypatch.setattr(db, "ai_usage_since", lambda _: (1, Decimal(0)))
    monkeypatch.setattr(evals, "suggest", broke)
    assert evals.main() == 1
    printed = capsys.readouterr().out
    assert "hết tiền" in printed and "Điểm" not in printed
