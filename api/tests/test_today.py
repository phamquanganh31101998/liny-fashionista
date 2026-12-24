from datetime import date
from types import SimpleNamespace

import httpx
import pytest

from app import today
from app.config import Settings

# Rút gọn từ câu trả lời thật của Open-Meteo.
FORECAST = {
    "current": {"temperature_2m": 19.9, "apparent_temperature": 21.6},
    "daily": {
        "weather_code": [61],
        "temperature_2m_max": [20.4],
        "temperature_2m_min": [15.0],
        "precipitation_probability_max": [70],
    },
}


@pytest.fixture
def cache(monkeypatch: pytest.MonkeyPatch) -> dict:
    cache: dict = {}
    redis = SimpleNamespace(get=cache.get, set=lambda key, value, ex: cache.update({key: value}))
    monkeypatch.setattr(today, "get_redis", lambda: redis)
    settings = Settings(database_url="x", redis_url="x", s3_endpoint="x", s3_bucket="x")
    monkeypatch.setattr(today, "get_settings", lambda: settings)
    return cache


@pytest.fixture
def requests(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Open-Meteo giả."""
    requests: list[dict] = []

    def get(url: str, params: dict, timeout: float) -> httpx.Response:
        requests.append(params)
        return httpx.Response(200, json=FORECAST, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    return requests


@pytest.mark.parametrize(
    ("day", "name"),
    [
        (date(2027, 2, 6), "Tết Nguyên Đán"),  # âm lịch
        (date(2026, 12, 24), "Đêm Giáng sinh"),
        (date(2026, 12, 23), None),
    ],
)
def test_holidays(day, name) -> None:
    assert today.holiday_name(day) == name


def test_weather_is_read_once_then_cached(cache, requests) -> None:
    weather = today.get_weather()
    assert (weather.place, weather.condition, weather.rain_chance) == ("Hà Nội", "Mưa", 70)
    assert (weather.temperature, weather.feels_like, weather.low, weather.high) == (20, 22, 15, 20)
    assert today.get_weather() == weather
    assert len(requests) == 1


def test_weather_can_be_missing(cache, monkeypatch) -> None:
    def down(*_: object, **__: object) -> None:
        raise httpx.ConnectTimeout("x")

    monkeypatch.setattr(httpx, "get", down)
    assert today.get_weather() is None
    assert not cache
