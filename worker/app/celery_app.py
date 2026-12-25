"""Chạy worker:  celery -A app.celery_app worker --loglevel=info"""

from celery import Celery
from kombu import Exchange, Queue

from app import metrics  # noqa: F401 # nối các signal đo job
from app.config import get_settings

app = Celery("fashionista", broker=get_settings().redis_url, include=["app.tasks"])

app.conf.update(
    timezone="UTC",
    # Không lưu kết quả task: trạng thái thật sẽ nằm trong Postgres.
    task_ignore_result=True,
    # Chỉ xác nhận (ack) sau khi làm xong, nên worker chết giữa chừng thì job được giao lại.
    # Đổi lại một job có thể chạy 2 lần: task phải chịu được điều đó.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Các queue api gửi job vào. Worker lấy luân phiên, nên gợi ý không phải chờ hết ảnh.
    # Phải ghi rõ exchange và khoá: để trống thì queue nào cũng nhận job của queue mặc định.
    task_queues=[
        Queue(n, Exchange(n), routing_key=n)
        for n in ("images", "suggestions", "illustrations", "feedback")
    ],
    task_default_queue="images",
    # Quá giờ thì báo lỗi, vẫn không dừng thì kill. Phải ngắn hơn stop_grace_period (160s).
    # Job vẽ tranh có giới hạn riêng, dài hơn.
    task_soft_time_limit=45,
    task_time_limit=55,
    # Worker bị kill đột ngột thì sau 10 phút Redis giao lại job (mặc định 1 tiếng).
    broker_transport_options={"visibility_timeout": 600},
    # Xử lý ảnh lâu và nặng, nên mỗi process chỉ giữ trước 1 job.
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
)
