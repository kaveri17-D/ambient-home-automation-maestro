"""Weather Agent data provider using Open-Meteo (default) or OpenWeather with Redis cache."""

from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.redis_client import redis_manager

logger = logging.getLogger("ambient.weather")


async def fetch_outdoor_weather() -> dict[str, Any]:
    """Fetch outdoor weather context with Redis caching and safe offline fallback."""
    cached = await redis_manager.get_json("weather:outdoor:latest")
    if isinstance(cached, dict):
        return cached

    settings = get_settings()
    lat = settings.DEFAULT_LATITUDE
    lon = settings.DEFAULT_LONGITUDE

    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            if settings.OPENWEATHER_API_KEY:
                resp = await client.get(
                    "https://api.openweathermap.org/data/2.5/weather",
                    params={
                        "lat": lat,
                        "lon": lon,
                        "appid": settings.OPENWEATHER_API_KEY,
                        "units": "metric",
                    },
                )
                resp.raise_for_status()
                raw = resp.json()
                data = {
                    "provider": "openweather",
                    "temperature_c": round(float(raw["main"]["temp"]), 1),
                    "humidity_pct": int(raw["main"]["humidity"]),
                    "condition": str(raw["weather"][0]["description"]).title(),
                    "wind_kph": round(float(raw["wind"]["speed"]) * 3.6, 1),
                    "live": True,
                }
            else:
                resp = await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": lat,
                        "longitude": lon,
                        "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                    },
                )
                resp.raise_for_status()
                cur = resp.json().get("current", {})
                code = int(cur.get("weather_code", 0))
                condition = "Clear Sky" if code == 0 else "Partly Cloudy" if code < 4 else "Rain / Overcast"
                data = {
                    "provider": "open-meteo",
                    "temperature_c": round(float(cur.get("temperature_2m", 27.5)), 1),
                    "humidity_pct": int(cur.get("relative_humidity_2m", 62)),
                    "condition": condition,
                    "wind_kph": round(float(cur.get("wind_speed_10m", 11.0)), 1),
                    "live": True,
                }
        await redis_manager.set_json("weather:outdoor:latest", data, ttl_seconds=600)
        return data
    except Exception as exc:
        logger.debug("Weather lookup fell back to local estimate: %s", exc)
        return {
            "provider": "fallback",
            "temperature_c": 27.2,
            "humidity_pct": 60,
            "condition": "Warm & Clear (Offline Estimate)",
            "wind_kph": 9.5,
            "live": False,
        }
