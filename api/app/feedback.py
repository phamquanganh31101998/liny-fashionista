"""Nhận góp ý từ app. Worker đưa lên Trello sau, người gửi không phải chờ."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app import queue
from app.auth import require_user
from app.db import Db
from app.models import Feedback, User
from app.schemas import FeedbackIn

log = logging.getLogger(__name__)
router = APIRouter(prefix="/feedback", tags=["feedback"])


@router.post("", status_code=status.HTTP_204_NO_CONTENT)
def create_feedback(body: FeedbackIn, db: Db, user: Annotated[User, Depends(require_user)]) -> None:
    feedback = Feedback(kind=body.kind, message=body.message, username=user.username)
    db.add(feedback)
    db.commit()
    try:
        queue.enqueue_feedback(feedback.id)
    except Exception:
        # Đã lưu rồi nên không báo lỗi, kẻo người dùng gửi lại lần nữa. `make feedback` sẽ gửi bù.
        log.exception("Không gửi được job góp ý %s", feedback.id)
