"""Cấu hình đọc từ biến môi trường. Thiếu hoặc sai thì worker dừng ngay khi khởi động."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    redis_url: str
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
