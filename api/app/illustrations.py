"""Vẽ nhân vật đầu mèo mặc một bộ đồ. Chỉ vẽ khi người dùng bấm, vì mỗi tranh đều tốn tiền."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app import queue
from app.db import Db
from app.items import delete_files, image_response
from app.models import Illustration, IllustrationStatus, Item, ItemStatus
from app.schemas import IllustrationIn, IllustrationOut

log = logging.getLogger(__name__)
router = APIRouter(prefix="/illustrations", tags=["illustrations"])

# Worker bị kill giữa chừng thì không bao giờ xong, quá lâu thì coi như lỗi.
GIVE_UP_AFTER = timedelta(minutes=15)


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def draw(body: IllustrationIn, db: Db) -> None:
    """Đang vẽ hoặc đã có tranh thì không làm gì, nên bấm nhiều lần cũng chỉ tốn tiền một lần."""
    ready = select(Item.id).where(Item.id.in_(body.item_ids), Item.status == ItemStatus.READY)
    if len(db.scalars(ready).all()) != len(body.item_ids):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Có món không còn trong tủ")
    old = db.scalars(
        delete(Illustration)
        .where(
            Illustration.item_ids == body.item_ids,
            or_(
                Illustration.status == IllustrationStatus.FAILED,
                Illustration.is_mock,
                (Illustration.status == IllustrationStatus.PENDING)
                & (Illustration.created_at < datetime.now(UTC) - GIVE_UP_AFTER),
            ),
        )
        .returning(Illustration.image_key)
    ).all()
    new_id = db.scalar(
        insert(Illustration)
        .values(item_ids=body.item_ids)
        .on_conflict_do_nothing()
        .returning(Illustration.id)
    )
    db.commit()
    delete_files(*old)
    if new_id is None:
        return
    try:
        queue.enqueue_illustration(new_id)
    except Exception as exc:
        log.exception("Không gửi được job vẽ %s", new_id)
        db.execute(delete(Illustration).where(Illustration.id == new_id))
        db.commit()
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Chưa vẽ được, thử lại sau"
        ) from exc


@router.get("/{illustration_id}/image", response_class=Response)
def read_illustration(illustration_id: uuid.UUID, db: Db) -> Response:
    illustration = db.get(Illustration, illustration_id)
    return image_response(illustration and illustration.image_key, "image/webp")


def find_illustrations(
    db: Session, keys: list[tuple[uuid.UUID, ...]]
) -> dict[tuple[uuid.UUID, ...], IllustrationOut]:
    found = {}
    for row in db.scalars(select(Illustration).where(Illustration.item_ids.in_(keys))):
        out = IllustrationOut.model_validate(row)
        if (
            out.status == IllustrationStatus.PENDING
            and datetime.now(UTC) - row.created_at > GIVE_UP_AFTER
        ):
            out.status, out.error = IllustrationStatus.FAILED, "Chưa vẽ được, thử lại nhé"
        found[row.item_ids] = out
    return found
