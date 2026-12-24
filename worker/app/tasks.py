from celery.utils.log import get_task_logger

from app.celery_app import app

log = get_task_logger(__name__)


@app.task(name="ping")
def ping() -> str:
    """Kiểm tra đường đi Redis → worker (`make smoke`). Task xử lý ảnh sẽ thêm ở đây."""
    log.info("pong")
    return "pong"
