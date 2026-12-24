"""Phân loại lại bằng AI thật các món đang mang kết quả giả, và các món bị lỗi sau khi tách nền.

Chạy: make reclassify
"""

import sys

from app import db
from app.classify import MOCK_SAMPLES
from app.config import get_settings
from app.tasks import process_item


def untouched(fields: dict) -> bool:
    """Còn y nguyên một mẫu giả. Khác đi nghĩa là người dùng đã sửa, không được ghi đè."""
    return any(fields == {"category": name} | sample for name, sample in MOCK_SAMPLES)


def main() -> int:
    settings = get_settings()
    if settings.ai_provider == "mock":
        print("Đang dùng AI_PROVIDER=mock. Đổi thành openai trong .env rồi chạy `make up` trước.")
        return 1

    found = db.items_to_reclassify()
    todo = [item_id for item_id, status, fields in found if status != "ready" or untouched(fields)]
    # Gửi quá số lượt còn lại thì món đang dùng được sẽ thành lỗi.
    left = max(0, settings.ai_daily_limit - db.ai_calls_today())
    sending = todo[:left]
    for item_id in sending:
        # Lỗi giữa chừng thì chạy lại lệnh này: món đang chờ cũng được lấy.
        db.requeue(item_id)
        process_item.delay(item_id)

    print(f"Đã gửi {len(sending)} món đi phân loại lại.")
    if edited := len(found) - len(todo):
        print(f"Giữ nguyên {edited} món bạn đã sửa tay.")
    if waiting := len(todo) - len(sending):
        print(
            f"Còn {waiting} món vượt giới hạn {settings.ai_daily_limit} lượt/24 giờ, mai chạy lại."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
