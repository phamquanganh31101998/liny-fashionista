import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app import queue
from app.db import Db
from app.illustrations import find_illustrations
from app.models import (
    Category,
    CategoryKind,
    Item,
    ItemStatus,
    OutfitRating,
    Suggestion,
    SuggestionStatus,
    WearLog,
)
from app.schemas import SuggestionIn, SuggestionOut
from app.today import get_weather, holiday_name, today

log = logging.getLogger(__name__)
router = APIRouter(prefix="/suggestions", tags=["suggestions"])

# Worker bị kill giữa chừng thì yêu cầu không bao giờ xong, quá lâu thì coi như lỗi.
GIVE_UP_AFTER = timedelta(minutes=10)


def can_dress(kinds: set[str]) -> bool:
    """Có đủ món cho ít nhất một bộ. Giống can_dress trong worker/app/suggest.py."""
    return CategoryKind.DRESS in kinds or {CategoryKind.TOP, CategoryKind.BOTTOM} <= kinds


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def create_suggestion(body: SuggestionIn, db: Db) -> SuggestionOut:
    ready = (
        select(Category.kind)
        .join(Item, Item.category_id == Category.id)
        .where(Item.status == ItemStatus.READY)
        .distinct()
    )
    if not can_dress(set(db.scalars(ready))):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Tủ chưa đủ đồ để phối: cần một áo với quần hoặc chân váy, hoặc một váy liền",
        )
    day = today()
    weather = get_weather()
    suggestion = Suggestion(
        day=day,
        wish=body.wish,
        holiday=holiday_name(day),
        weather=weather.model_dump() if weather else None,
    )
    db.add(suggestion)
    db.commit()
    db.refresh(suggestion)
    try:
        queue.enqueue_suggestion(suggestion.id)
    except Exception as exc:
        log.exception("Không gửi được job gợi ý %s", suggestion.id)
        db.delete(suggestion)
        db.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Chưa gợi ý được, thử lại sau"
        ) from exc
    return SuggestionOut.model_validate(suggestion)


@router.get("/latest")
def read_latest(db: Db) -> SuggestionOut | None:
    """Lần gợi ý mới nhất của hôm nay. null nếu hôm nay chưa hỏi."""
    suggestion = db.scalars(
        select(Suggestion)
        .where(Suggestion.day == today())
        .order_by(Suggestion.created_at.desc())
        .limit(1)
    ).one_or_none()
    if suggestion is None:
        return None
    out = SuggestionOut.model_validate(suggestion)
    keys = [tuple(sorted(outfit.item_ids)) for outfit in out.outfits]
    worn = set(db.scalars(select(WearLog.item_ids).where(WearLog.day == today())))
    rated = select(OutfitRating.item_ids, OutfitRating.liked)
    rows = db.execute(rated.where(OutfitRating.item_ids.in_(keys)))
    ratings = {row.item_ids: row.liked for row in rows}
    illustrations = find_illustrations(db, keys)
    for outfit, key in zip(out.outfits, keys, strict=True):
        outfit.illustration = illustrations.get(key)
        outfit.worn, outfit.liked = key in worn, ratings.get(key)
    if (
        out.status == SuggestionStatus.PENDING
        and datetime.now(UTC) - out.created_at > GIVE_UP_AFTER
    ):
        out.status, out.error = SuggestionStatus.FAILED, "Chưa gợi ý được, thử lại nhé"
    return out


@router.delete("/{suggestion_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_suggestion(suggestion_id: uuid.UUID, db: Db) -> None:
    suggestion = db.get(Suggestion, suggestion_id)
    if suggestion is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy lần gợi ý")
    db.delete(suggestion)
    db.commit()
