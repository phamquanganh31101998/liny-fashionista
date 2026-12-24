import time

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from celery import Task
from celery.utils.log import get_task_logger

from app import db, openai_provider, storage
from app.celery_app import app
from app.classify import AiUnavailable, classify
from app.cutout import NothingFound, remove_background

log = get_task_logger(__name__)

# Lỗi kết nối tới Postgres, storage hoặc OpenAI: thường tự hết, đáng để thử lại.
TRANSIENT = (psycopg.OperationalError, BotoCoreError, ClientError, *openai_provider.TRANSIENT)


@app.task(name="process_item", bind=True, max_retries=3)
def process_item(self: Task, item_id: str) -> None:
    """Xử lý ảnh một món đồ. Có thể chạy lại nhiều lần cho cùng một món mà không sao."""
    try:
        run_steps(item_id)
    except NothingFound:
        log.info("Món đồ %s: không thấy vật nào trong ảnh", item_id)
        db.fail(item_id, "Không thấy món đồ trong ảnh, thử chụp lại trên nền trơn")
    except AiUnavailable as exc:
        log.error("Món đồ %s: %s", item_id, exc)
        db.fail(item_id, str(exc))
    except TRANSIENT as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=5 * 2**self.request.retries) from exc
        db.fail(item_id, "Không xử lý được ảnh, thử lại sau")
        raise
    except Exception:
        # Gồm cả quá thời gian (SoftTimeLimitExceeded). Thử lại cũng sẽ lỗi như vậy.
        db.fail(item_id, "Không xử lý được ảnh")
        raise


def run_steps(item_id: str) -> None:
    item = db.start(item_id)
    if item is None:
        log.info("Món đồ %s đã bị xoá hoặc đã xong, bỏ qua", item_id)
        return
    # Job chạy lại thì dùng luôn ảnh đã tách nền, không làm lại từ đầu.
    cutout = storage.get(item.cutout_key) if item.cutout_key else cut_out(item_id, item.image_key)
    if cutout is None:
        return
    fields = classify(item_id, cutout).model_dump(mode="json")
    if db.finish(item_id, fields):
        log.info("Món đồ %s: phân loại xong, %s", item_id, fields["category"])


def cut_out(item_id: str, image_key: str) -> bytes | None:
    """None: món đồ đã bị xoá trong lúc xử lý."""
    started = time.monotonic()
    key = f"cutout/{item_id}.webp"
    cutout = remove_background(storage.get(image_key))
    storage.put(key, cutout, "image/webp")
    if not db.save_cutout(item_id, key):
        storage.delete(key)
        log.info("Món đồ %s bị xoá trong lúc xử lý, đã dọn ảnh", item_id)
        return None
    log.info("Món đồ %s: tách nền xong sau %.1fs", item_id, time.monotonic() - started)
    return cutout
