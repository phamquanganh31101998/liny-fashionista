"""Đánh dấu một bộ đồ là đã mặc, thích hay không thích. Bộ đồ gọi tên bằng các món trong đó."""

import uuid
from datetime import timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.db import Db
from app.illustrations import find_illustrations
from app.models import Item, OutfitRating, WearLog
from app.schemas import RatingIn, WornIn, WornOut
from app.today import today

router = APIRouter(prefix="/outfits", tags=["outfits"])


HISTORY = timedelta(days=365)


def require_items(item_ids: list[uuid.UUID], db: Db) -> None:
    found = db.scalar(select(func.count()).select_from(Item).where(Item.id.in_(item_ids)))
    if found != len(item_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Có món không còn trong tủ")


@router.get("/worn")
def list_worn(db: Db) -> list[WornOut]:
    """Các bộ đã mặc trong một năm qua, mới nhất trước."""
    rows = db.scalars(
        select(WearLog)
        .where(WearLog.day > today() - HISTORY)
        .order_by(WearLog.day.desc(), WearLog.created_at.desc())
    ).all()
    illustrations = find_illustrations(db, list({row.item_ids for row in rows}))
    return [
        WornOut(
            day=row.day,
            item_ids=list(row.item_ids),
            illustration=illustrations.get(row.item_ids),
        )
        for row in rows
    ]


@router.put("/worn", status_code=status.HTTP_204_NO_CONTENT)
def set_worn(body: WornIn, db: Db) -> None:
    """Hôm nay có mặc bộ này không. Gọi lại nhiều lần cũng không sao."""
    if body.worn:
        require_items(body.item_ids, db)
        row = insert(WearLog).values(day=today(), item_ids=body.item_ids)
        db.execute(row.on_conflict_do_nothing())
    else:
        db.execute(delete(WearLog).where(WearLog.day == today(), WearLog.item_ids == body.item_ids))
    db.commit()


@router.put("/rating", status_code=status.HTTP_204_NO_CONTENT)
def set_rating(body: RatingIn, db: Db) -> None:
    if body.liked is None:
        db.execute(delete(OutfitRating).where(OutfitRating.item_ids == body.item_ids))
    else:
        require_items(body.item_ids, db)
        row = insert(OutfitRating).values(item_ids=body.item_ids, liked=body.liked)
        db.execute(
            row.on_conflict_do_update(
                index_elements=[OutfitRating.item_ids],
                set_={"liked": body.liked, "updated_at": func.now()},
            )
        )
    db.commit()
