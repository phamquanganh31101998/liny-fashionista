import uuid
from datetime import date, datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.models import Category, ItemStatus, SuggestionStatus

Color = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Pattern = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
Level = Annotated[int, Field(ge=1, le=5)]


class ItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: ItemStatus
    error: str | None
    has_cutout: bool
    category: Category | None
    colors: list[str]
    pattern: str | None
    warmth: int | None
    formality: int | None
    rain_ok: bool | None
    created_at: datetime


class ItemPatch(BaseModel):
    """Chỉ sửa field có gửi lên. Field lạ thì báo lỗi, để gõ sai tên không bị bỏ qua âm thầm."""

    model_config = ConfigDict(extra="forbid")

    category: Category | None = None
    colors: Annotated[list[Color], Field(max_length=5)] | None = None
    pattern: Pattern | None = None
    warmth: Level | None = None
    formality: Level | None = None
    rain_ok: bool | None = None

    @model_validator(mode="after")
    def only_pattern_can_be_cleared(self) -> Self:
        for name in self.model_fields_set - {"pattern"}:
            if getattr(self, name) is None:
                raise ValueError(f"{name} không được để trống")
        return self


class Weather(BaseModel):
    """Nhiệt độ là °C. `condition`, `low`, `high`, `rain_chance` tính cho cả ngày."""

    place: str
    condition: str
    temperature: int
    feels_like: int
    low: int
    high: int
    rain_chance: int | None


class Today(BaseModel):
    day: date
    holiday: str | None
    weather: Weather | None


class SuggestionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wish: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] = ""


class Outfit(BaseModel):
    title: str
    reason: str
    item_ids: list[uuid.UUID]


class SuggestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    status: SuggestionStatus
    error: str | None
    wish: str
    weather: Weather | None
    outfits: list[Outfit]
    created_at: datetime
