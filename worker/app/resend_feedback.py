"""Gửi lại lên Trello các góp ý chưa gửi được.

Chạy: make feedback
"""

import sys

from app import db
from app.config import get_settings
from app.tasks import send_feedback


def main() -> int:
    if not get_settings().trello_enabled:
        print("Chưa cấu hình Trello. Điền các biến TRELLO_ trong .env rồi chạy `make up` trước.")
        return 1
    waiting = db.unsent_feedback()
    for feedback_id in waiting:
        send_feedback.delay(feedback_id)
    print(f"Đã xếp hàng {len(waiting)} góp ý để gửi lên Trello.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
