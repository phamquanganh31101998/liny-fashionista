import pytest
from pydantic import ValidationError

from app.config import Settings


def test_openai_is_rejected_until_it_exists() -> None:
    with pytest.raises(ValidationError, match="Chưa làm phần gọi OpenAI"):
        Settings(ai_provider="openai", openai_api_key="x")
