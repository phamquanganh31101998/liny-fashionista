import pytest
from pydantic import ValidationError

from app.config import Settings


@pytest.mark.parametrize("key", ["", "  "])
def test_openai_needs_a_key(key) -> None:
    with pytest.raises(ValidationError, match="phải có OPENAI_API_KEY"):
        Settings(ai_provider="openai", openai_api_key=key)


def test_key_is_not_printed() -> None:
    assert "sk-123" not in repr(Settings(ai_provider="openai", openai_api_key="sk-123"))
