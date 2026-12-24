import pytest
from pydantic import ValidationError

from app.config import Settings
from app.tasks import ping


def test_ping() -> None:
    assert ping() == "pong"


def test_openai_requires_api_key() -> None:
    with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
        Settings(ai_provider="openai", openai_api_key="")
