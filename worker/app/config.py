"""Cấu hình đọc từ biến môi trường. Thiếu hoặc sai thì worker dừng ngay khi khởi động."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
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
    openai_api_key: SecretStr = SecretStr("")
    ai_daily_limit: int = Field(default=100, ge=0)  # số lần gọi AI thật trong 24 giờ
    ai_image_daily_limit: int = Field(default=5, ge=0)  # số lần vẽ tranh thật trong 24 giờ
    # Nơi nhận góp ý từ app. Để trống cả bốn thì góp ý chỉ nằm trong database.
    trello_api_key: SecretStr = SecretStr("")
    trello_token: SecretStr = SecretStr("")
    trello_bug_list_id: str = ""
    trello_idea_list_id: str = ""
    metrics_port: int = 9000  # chỉ cho Prometheus, không mở ra ngoài

    @model_validator(mode="after")
    def openai_needs_a_key(self) -> Self:
        if self.ai_provider == "openai" and not self.openai_api_key.get_secret_value().strip():
            raise ValueError("AI_PROVIDER=openai thì phải có OPENAI_API_KEY")
        return self

    @model_validator(mode="after")
    def trello_is_all_or_nothing(self) -> Self:
        given = [
            bool(value.strip())
            for value in (
                self.trello_api_key.get_secret_value(),
                self.trello_token.get_secret_value(),
                self.trello_bug_list_id,
                self.trello_idea_list_id,
            )
        ]
        if any(given) and not all(given):
            raise ValueError("Phải điền đủ cả bốn biến TRELLO_, hoặc để trống hết")
        return self

    @property
    def trello_enabled(self) -> bool:
        return bool(self.trello_api_key.get_secret_value().strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()
