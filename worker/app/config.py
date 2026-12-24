"""Cấu hình đọc từ biến môi trường. Thiếu hoặc sai thì worker dừng ngay khi khởi động."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    redis_url: str
    database_url: str
    s3_endpoint: str
    s3_bucket: str
    s3_region: str = "us-east-1"
    # Storage local không kiểm tra khoá, nhưng boto3 vẫn cần có giá trị để ký request.
    s3_access_key: str = "local"
    s3_secret_key: str = "local"
    model_path: str = "/models/isnet-general-use.onnx"  # đóng sẵn trong image
    onnx_threads: int = 2
    ai_provider: Literal["mock", "openai"] = "mock"
    openai_api_key: str = ""

    @model_validator(mode="after")
    def require_key_for_openai(self) -> Self:
        if self.ai_provider == "openai" and not self.openai_api_key:
            raise ValueError("AI_PROVIDER=openai thì phải có OPENAI_API_KEY")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
