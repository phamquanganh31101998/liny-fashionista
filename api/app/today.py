"""Hôm nay là ngày gì, thời tiết ra sao. Dùng cho màn hình Hôm nay và để gợi ý đồ."""

import json
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import holidays
import httpx
from fastapi import APIRouter

from app.clients import get_redis
from app.config import get_settings
from app.schemas import Today, Weather

log = logging.getLogger(__name__)
router = APIRouter(tags=["today"])

TIMEZONE = ZoneInfo("Asia/Ho_Chi_Minh")
CACHE_KEY = "weather"
CACHE_SECONDS = 30 * 60

# Không phải ngày nghỉ, nhưng có ảnh hưởng tới việc mặc gì.
OCCASIONS = {
    (2, 14): "Lễ tình nhân",
    (3, 8): "Quốc tế Phụ nữ",
    (10, 20): "Phụ nữ Việt Nam",
    (11, 20): "Nhà giáo Việt Nam",
    (12, 24): "Đêm Giáng sinh",
    (12, 25): "Giáng sinh",
}

# Mã thời tiết WMO, gộp lại theo mức cần biết để chọn đồ.
CONDITIONS = {
    "Nắng": {0, 1},
    "Có mây": {2},
    "Nhiều mây": {3},
    "Sương mù": {45, 48},
    "Mưa phùn": {51, 53, 55, 56, 57},
    "Mưa": {61, 63, 66, 80, 81},
    "Mưa to": {65, 67, 82},
    "Tuyết": {71, 73, 75, 77, 85, 86},
    "Mưa giông": {95, 96, 99},
}


def today() -> date:
    return datetime.now(TIMEZONE).date()


def holiday_name(day: date) -> str | None:
    official = holidays.country_holidays("VN", years=day.year, language="vi").get(day)
    return official or OCCASIONS.get((day.month, day.day))


def fetch_weather() -> Weather:
    settings = get_settings()
    response = httpx.get(
        "https://api.open-meteo.com/v1/forecast",
        params={
            "latitude": settings.weather_latitude,
            "longitude": settings.weather_longitude,
            "timezone": TIMEZONE.key,
            "forecast_days": 1,
            "current": "temperature_2m,apparent_temperature",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max",
        },
        timeout=3,
    )
    response.raise_for_status()
    body = response.json()
    now, day = body["current"], body["daily"]
    code = day["weather_code"][0]
    return Weather(
        place=settings.weather_place,
        # Cả ngày chứ không phải lúc này: sáng nắng chiều mưa thì vẫn phải tính tới mưa.
        condition=next((name for name, codes in CONDITIONS.items() if code in codes), "Không rõ"),
        temperature=round(now["temperature_2m"]),
        feels_like=round(now["apparent_temperature"]),
        low=round(day["temperature_2m_min"][0]),
        high=round(day["temperature_2m_max"][0]),
        rain_chance=day["precipitation_probability_max"][0],
    )


def get_weather() -> Weather | None:
    """None khi không lấy được: vẫn gợi ý được, chỉ là không tính tới thời tiết."""
    # Kèm ngày trong khoá, để qua nửa đêm không dùng dự báo của hôm trước.
    key = f"{CACHE_KEY}:{today()}"
    try:
        if cached := get_redis().get(key):
            return Weather.model_validate(json.loads(cached))
        weather = fetch_weather()
        get_redis().set(key, weather.model_dump_json(), ex=CACHE_SECONDS)
        return weather
    except Exception:
        log.warning("Không lấy được thời tiết", exc_info=True)
        return None


@router.get("/today")
def read_today() -> Today:
    day = today()
    return Today(day=day, holiday=holiday_name(day), weather=get_weather())
