"""IST time-of-day and live city weather context (free keyless Open-Meteo API, cached 15 min).

Always fails open to time-of-day only so slow/unreachable external weather calls never block ordering.
"""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx

IST = timezone(timedelta(hours=5, minutes=30))
_WEATHER_CACHE: dict[tuple[float, float], tuple[float, dict[str, object]]] = {}
_CACHE_TTL_SECONDS = 900  # 15 minutes

_WMO_LABELS: dict[int, str] = {
    0: "clear sky",
    1: "mostly clear",
    2: "partly cloudy",
    3: "overcast",
    45: "foggy",
    48: "foggy",
    51: "light drizzle",
    53: "drizzle",
    55: "heavy drizzle",
    61: "light rain",
    63: "rainy",
    65: "heavy rain",
    80: "rain showers",
    81: "rain showers",
    82: "heavy showers",
    95: "thunderstorm",
    96: "thunderstorm",
    99: "thunderstorm",
}


def get_ist_meal_window(now_utc: Optional[datetime] = None) -> tuple[str, str, str]:
    """Return (formatted_ist_time, meal_window_label, suggestion_hint)."""
    now_ist = (now_utc or datetime.now(timezone.utc)).astimezone(IST)
    hour_float = now_ist.hour + now_ist.minute / 60.0
    time_str = now_ist.strftime("%I:%M %p IST")

    if 5.0 <= hour_float < 11.0:
        return time_str, "breakfast", "Light South Indian / morning picks like idli, dosa, upma, or paratha."
    if 11.0 <= hour_float < 15.5:
        return time_str, "lunch", "Filling midday meals like biryani, veg thali, dal makhani, or paneer dishes."
    if 15.5 <= hour_float < 19.0:
        return time_str, "evening snack", "Crisp snacks & street food like vada pav, pav bhaji, pani puri, bhel, or rolls."
    if 19.0 <= hour_float < 22.5:
        return time_str, "dinner", "Hearty dinner dishes like curries, noodles, biryani, dosa, or lighter salads."
    return time_str, "late night", "Comforting late-night cravings like rolls, fried rice, noodles, pav bhaji, or desserts."


async def fetch_city_weather(lat: float, lng: float) -> Optional[dict[str, object]]:
    """Fetch current temp & WMO condition from Open-Meteo (free, no API key), cached 15 min."""
    key = (round(float(lat), 2), round(float(lng), 2))
    now_ts = time.time()
    cached = _WEATHER_CACHE.get(key)
    if cached and (now_ts - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    url = (
        f"https://api.open-meteo.com/v1/forecast"
        f"?latitude={key[0]}&longitude={key[1]}&current=temperature_2m,weather_code"
    )
    try:
        async with httpx.AsyncClient(timeout=2.5) as client:
            resp = await client.get(url)
            resp.raise_for_status()
            current = resp.json().get("current") or {}
            temp_c = current.get("temperature_2m")
            code = int(current.get("weather_code", -1))
            if temp_c is None:
                return None
            condition = _WMO_LABELS.get(code, "mild")
            info = {"temp_c": round(float(temp_c), 1), "condition": condition}
            _WEATHER_CACHE[key] = (now_ts, info)
            return info
    except Exception:
        return None


async def get_local_context(city: str, lat: float, lng: float) -> str:
    """Build a compact single-line context string for Genie's dynamic prompt tail."""
    time_str, meal_window, meal_hint = get_ist_meal_window()
    weather = await fetch_city_weather(lat, lng)
    if not weather:
        return f"{time_str} ({meal_window}) in {city}. Hint: {meal_hint}"

    temp_c = float(weather["temp_c"])
    condition = str(weather["condition"])
    if "rain" in condition or "drizzle" in condition or "thunder" in condition:
        w_hint = "Rainy weather — warm comforting dishes (dosa, pav bhaji, noodles, hot curries) shine."
    elif temp_c >= 31.0:
        w_hint = "Warm/hot weather — lighter or cooling options (salads, curd/rasmalai, fruit custard) fit well."
    elif temp_c <= 18.0:
        w_hint = "Cool weather — warm hearty options (biryani, dal makhani, kathi roll, gulab jamun) fit well."
    else:
        w_hint = meal_hint

    return f"{time_str} ({meal_window}) in {city}; weather: {temp_c}°C, {condition}. Hint: {w_hint}"
