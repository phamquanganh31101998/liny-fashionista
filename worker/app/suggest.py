"""Chọn các bộ đồ trong tủ cho hôm nay. AI chỉ được chọn món có thật, code kiểm tra lại."""

import itertools
import json
from typing import Annotated, Any

from celery.utils.log import get_task_logger
from pydantic import BaseModel, ConfigDict, Field

from app import ai
from app.classify import Category
from app.db import History

log = get_task_logger(__name__)

# Phải giống luật trong api/app/suggestions.py (có test so hai bên).
TOPS = {Category.T_SHIRT, Category.LONG_SLEEVE, Category.SWEATER}
BOTTOMS = {Category.TROUSERS, Category.JEANS, Category.SKIRT}

MAX_OUTFITS = 4
MAX_RATED = 15  # số bộ thích, không thích gần nhất cho AI xem
WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]

INSTRUCTIONS = """\
Bạn là stylist riêng của một phụ nữ Việt Nam, phối đồ từ chính tủ đồ của cô ấy cho hôm nay.
Dữ liệu là JSON. `tu_do` là các món đang có, mỗi món có `so` để gọi tên.

Chọn 3 đến 4 bộ khác nhau rõ rệt. Tủ ít đồ thì ít bộ hơn cũng được, đừng lặp lại một bộ.
- Mỗi bộ gồm một áo mặc trong (t_shirt, long_sleeve hoặc sweater) với một quần hoặc chân váy,
  hoặc một váy liền không kèm quần hay chân váy. Trong tủ có giày thì thêm đúng một đôi.
- Áo khoác, túi, phụ kiện: chỉ thêm khi hợp. Không quá một túi.
- `mong_muon` quan trọng nhất, sau đó tới thời tiết, rồi tới dịp trong ngày và màu sắc hài hoà.
- warmth 1 rất mát đến 5 rất ấm. Theo nhiệt độ thấp nhất và cao nhất: trên 28 độ mặc đồ 1 đến 2;
  20 đến 28 độ đồ 2 đến 3; 15 đến 20 độ thêm áo khoác hoặc áo len; dưới 15 độ mặc nhiều lớp, đồ 4
  đến 5.
- Có khả năng mưa từ 50% thì ưu tiên món có `di_mua` là true, nhất là giày và áo khoác ngoài.
- formality 1 ở nhà đến 5 trang trọng: các món trong một bộ nên gần mức nhau và hợp dịp.
- Tránh các bộ trong `da_goi_y` nếu còn cách phối khác hợp lý.
- `vua_mac` là các bộ đã mặc trong tuần qua, `ngay_truoc` là mấy ngày trước (0 là hôm nay). Không
  gợi ý lại các bộ này. Áo mặc trong và váy liền đã mặc trong 2 ngày qua thì nên nghỉ; quần, áo
  khoác, giày, túi mặc lại được.
- `thich` và `khong_thich` cho biết gu: phối theo kiểu các bộ đã thích nhưng đừng chép lại y nguyên,
  không gợi ý bộ đã không thích.
- `thoi_tiet` là null nghĩa là không có dữ liệu: đừng nói gì về thời tiết.

title: tên bộ, 2 đến 5 từ, vd "Dạo phố ngày se lạnh".
reason: một hoặc hai câu ngắn nói vì sao hợp hôm nay, giọng thân thiện, không xưng hô.
Chỉ nói về món có trong bộ. Không nhắc số thứ tự hay các mức 1 đến 5. Tủ thiếu món cần cho dịp đó
thì nói thật trong reason."""


class Outfit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Annotated[str, Field(min_length=1, max_length=60)]
    reason: Annotated[str, Field(min_length=1, max_length=400)]
    items: Annotated[list[int], Field(min_length=1, max_length=8)]


class Outfits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outfits: Annotated[list[Outfit], Field(min_length=1, max_length=MAX_OUTFITS)]


class NoOutfits(Exception):
    """Không có bộ nào dùng được. Nội dung lỗi hiện cho người dùng xem."""


def can_dress(categories: set[str]) -> bool:
    return Category.DRESS in categories or bool(categories & TOPS and categories & BOTTOMS)


def is_wearable(categories: list[str]) -> bool:
    """Đủ để mặc ra đường, và không có hai món cùng một chỗ."""

    def count(*wanted: str) -> int:
        return sum(category in wanted for category in categories)

    dresses, bottoms = count(Category.DRESS), count(*BOTTOMS)
    covered = (dresses, bottoms) == (1, 0) or ((dresses, bottoms) == (0, 1) and count(*TOPS) > 0)
    return covered and count(Category.SHOES) <= 1 and count(Category.BAG) <= 1


def usable(answer: Outfits, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Bỏ các bộ có món không tồn tại, thiếu món hoặc trùng nhau."""
    good, seen = [], set()
    for outfit in answer.outfits:
        numbers = frozenset(outfit.items)
        if numbers in seen or not all(1 <= n <= len(items) for n in numbers):
            continue
        chosen = [items[n - 1] for n in dict.fromkeys(outfit.items)]
        if not is_wearable([item["category"] for item in chosen]):
            continue
        seen.add(numbers)
        ids = [item["id"] for item in chosen]
        good.append({"title": outfit.title, "reason": outfit.reason, "item_ids": ids})
    return good


def core(ids: list[str], items: list[dict[str, Any]]) -> frozenset[str]:
    """Các món chính của bộ. Chỉ đổi giày hay túi thì vẫn là bộ cũ."""
    main = {i["id"] for i in items if i["category"] in TOPS | BOTTOMS | {Category.DRESS}}
    return frozenset(ids) & main


def prefer_fresh(
    outfits: list[dict[str, Any]], items: list[dict[str, Any]], history: History
) -> list[dict[str, Any]]:
    """Bỏ bộ vừa mặc trong tuần và bộ không thích, trừ khi không còn bộ nào khác."""
    stale = {core(ids, items) for ids in [ids for _, ids in history.worn] + history.disliked}
    return [o for o in outfits if core(o["item_ids"], items) not in stale] or outfits


def describe(request: dict[str, Any], items: list[dict[str, Any]], history: History) -> str:
    """Số thứ tự thay cho id: ngắn hơn, và AI khó chép sai hơn."""
    number = {item["id"]: n for n, item in enumerate(items, 1)}
    day = request["day"]

    def numbers(ids: list[str]) -> list[int]:
        return [number[i] for i in ids if i in number]

    def complete(outfits: list[list[str]]) -> list[list[int]]:
        """Bộ có món đã bị xoá thì không còn nói lên điều gì về gu."""
        return [numbers(ids) for ids in outfits if number.keys() >= set(ids)][:MAX_RATED]

    return json.dumps(
        {
            "ngay": f"{WEEKDAYS[day.weekday()]}, {day:%d/%m/%Y}",
            "dip": request["holiday"],
            "thoi_tiet": request["weather"],
            "mong_muon": request["wish"] or None,
            "da_goi_y": complete(history.suggested),
            "vua_mac": [{"ngay_truoc": ago, "do": numbers(ids)} for ago, ids in history.worn],
            "thich": complete(history.liked),
            "khong_thich": complete(history.disliked),
            "tu_do": [
                {
                    "so": number[item["id"]],
                    "loai": item["category"],
                    "mau": item["colors"],
                    "hoa_tiet": item["pattern"],
                    "warmth": item["warmth"],
                    "formality": item["formality"],
                    "di_mua": item["rain_ok"],
                }
                for item in items
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def mock_suggest(items: list[dict[str, Any]]) -> Outfits:
    """Ghép đại các món theo thứ tự, không xét thời tiết hay mong muốn."""

    def numbers(*wanted: str) -> list[int]:
        return [n for n, item in enumerate(items, 1) if item["category"] in wanted]

    pairs = itertools.product(numbers(*TOPS), numbers(*BOTTOMS))
    bases = [[n] for n in numbers(Category.DRESS)] + [list(pair) for pair in pairs]
    return Outfits(
        outfits=[
            Outfit(
                title=f"Bộ thử {n}",
                reason="Kết quả giả để chạy thử, chưa dùng AI.",
                items=base + numbers(Category.SHOES)[:1],
            )
            for n, base in enumerate(bases[:MAX_OUTFITS], 1)
        ]
    )


def suggest(
    request: dict[str, Any], items: list[dict[str, Any]], history: History
) -> list[dict[str, Any]]:
    # Món đồ có thể vừa bị xoá sau khi api kiểm tra: đừng tốn tiền hỏi khi không ghép được.
    if not can_dress({item["category"] for item in items}):
        raise NoOutfits("Tủ chưa đủ đồ để phối, thêm áo, quần hoặc váy nhé")
    text = describe(request, items, history)
    for _ in range(2):
        answer = ai.run(
            "suggest",
            mock=lambda: mock_suggest(items),
            real=lambda: ai.ask(
                Outfits,
                INSTRUCTIONS,
                {"type": "input_text", "text": text},
                effort="medium",
                max_output_tokens=6000,
            ),
        )
        good = usable(answer, items)
        if len(good) < len(answer.outfits):
            log.warning("AI chọn sai %d bộ", len(answer.outfits) - len(good))
        if good:
            return prefer_fresh(good, items, history)
    raise NoOutfits("Chưa ghép được bộ nào hợp lý, thử lại nhé")
