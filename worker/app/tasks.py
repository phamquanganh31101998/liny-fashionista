import time

import psycopg
from botocore.exceptions import BotoCoreError, ClientError
from celery import Task
from celery.utils.log import get_task_logger

from app import ai, db, storage, trello
from app.celery_app import app
from app.classify import classify
from app.config import get_settings
from app.cutout import NothingFound, remove_background
from app.suggest import NoOutfits, suggest

log = get_task_logger(__name__)

# Lỗi kết nối tới Postgres, storage hoặc OpenAI: thường tự hết, đáng để thử lại.
TRANSIENT = (psycopg.OperationalError, BotoCoreError, ClientError, *ai.TRANSIENT)


@app.task(name="process_item", bind=True, max_retries=3)
def process_item(self: Task, item_id: str) -> None:
    """Xử lý ảnh một món đồ. Có thể chạy lại nhiều lần cho cùng một món mà không sao."""
    try:
        run_steps(item_id)
    except NothingFound:
        log.info("Món đồ %s: không thấy vật nào trong ảnh", item_id)
        db.fail(item_id, "Không thấy món đồ trong ảnh, thử chụp lại trên nền trơn")
    except ai.AiUnavailable as exc:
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


@app.task(name="suggest_outfits", bind=True, max_retries=2)
def suggest_outfits(self: Task, suggestion_id: str) -> None:
    """Chọn các bộ đồ cho một lần hỏi "hôm nay mặc gì"."""
    try:
        request = db.load_suggestion(suggestion_id)
        if request is None:
            log.info("Gợi ý %s đã bị xoá hoặc đã xong, bỏ qua", suggestion_id)
            return
        outfits = suggest(request, db.ready_items(), db.load_history(request["day"]))
        db.finish_suggestion(suggestion_id, outfits)
        log.info("Gợi ý %s: xong, %d bộ", suggestion_id, len(outfits))
    except (ai.AiUnavailable, NoOutfits) as exc:
        log.error("Gợi ý %s: %s", suggestion_id, exc)
        db.fail_suggestion(suggestion_id, str(exc))
    except TRANSIENT as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=3) from exc  # người dùng đang chờ
        db.fail_suggestion(suggestion_id, "Chưa gợi ý được, thử lại sau")
        raise
    except Exception:
        db.fail_suggestion(suggestion_id, "Chưa gợi ý được, thử lại sau")
        raise


@app.task(name="send_feedback", bind=True, max_retries=3)
def send_feedback(self: Task, feedback_id: str) -> None:
    """Đưa một góp ý lên Trello. Không gửi được thì góp ý vẫn còn, `make feedback` gửi bù."""
    if not get_settings().trello_enabled:
        log.warning("Góp ý %s: chưa cấu hình Trello, chỉ lưu trong database", feedback_id)
        return
    try:
        feedback = db.load_feedback(feedback_id)
        if feedback is None:
            log.info("Góp ý %s đã lên Trello hoặc không còn, bỏ qua", feedback_id)
            return
        url = trello.create_card(feedback)
    except (psycopg.OperationalError, *trello.TRANSIENT) as exc:
        if self.request.retries < self.max_retries:
            raise self.retry(exc=exc, countdown=30 * 2**self.request.retries) from exc
        db.fail_feedback(feedback_id, str(exc) or type(exc).__name__)
        raise
    except Exception as exc:
        db.fail_feedback(feedback_id, str(exc) or type(exc).__name__)
        raise
    # Ngoài khối trên: thẻ đã tạo, thử lại sẽ thành hai thẻ.
    db.finish_feedback(feedback_id, url)
    log.info("Góp ý %s: đã tạo thẻ %s", feedback_id, url)


def run_steps(item_id: str) -> None:
    item = db.start(item_id)
    if item is None:
        log.info("Món đồ %s đã bị xoá hoặc đã xong, bỏ qua", item_id)
        return
    # Job chạy lại thì dùng luôn ảnh đã tách nền, không làm lại từ đầu.
    cutout = storage.get(item.cutout_key) if item.cutout_key else cut_out(item_id, item.image_key)
    if cutout is None:
        return
    if db.finish(item_id, classify(item_id, cutout, db.load_categories())):
        log.info("Món đồ %s: phân loại xong", item_id)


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
