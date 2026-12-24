"""Cấu hình đọc từ biến môi trường. Thiếu biến bắt buộc thì dừng ngay khi khởi động."""

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    redis_url: str
    s3_endpoint: str
    s3_bucket: str
    s3_region: str = "us-east-1"
    # Storage local không kiểm tra khoá, nhưng boto3 vẫn cần có giá trị để ký request.
    s3_access_key: str = "local"
    s3_secret_key: str = "local"
    # Cookie đăng nhập chỉ gửi qua HTTPS. Chỉ tắt khi chạy local bằng HTTP.
    cookie_secure: bool = True
    # Nơi xem thời tiết. Đổi chỗ ở thì đổi cả ba.
    weather_place: str = "Hà Nội"
    weather_latitude: float = 21.03
    weather_longitude: float = 105.85
    metrics_port: int = 9000  # chỉ cho Prometheus, không mở ra ngoài


@lru_cache
def get_settings() -> Settings:
    return Settings()
