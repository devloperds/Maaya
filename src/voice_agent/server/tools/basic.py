import asyncio
import json
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from voice_agent.server.tools.registry import ToolRegistry

_WEATHER_CODES = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


def _fetch_json(url: str, timeout: float = 8.0) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": "voice-agent/0.1"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_current_time(tz_name: str = "UTC") -> dict[str, str]:
    """Return the current date and time for a timezone name ('UTC', 'local', or IANA name)."""
    normalized = (tz_name or "UTC").strip()
    if normalized.upper() in {"UTC", "GMT", "Z"}:
        now = datetime.now(timezone.utc)
        return {"timezone": "UTC", "datetime": now.isoformat(timespec="seconds")}
    if normalized.lower() == "local":
        now = datetime.now().astimezone()
        return {"timezone": str(now.tzinfo), "datetime": now.isoformat(timespec="seconds")}

    try:
        tz = ZoneInfo(normalized)
    except ZoneInfoNotFoundError:
        utc_now = datetime.now(timezone.utc)
        local_now = datetime.now().astimezone()
        return {
            "error": f"timezone data unavailable for '{normalized}'",
            "utc": utc_now.isoformat(timespec="seconds"),
            "local": local_now.isoformat(timespec="seconds"),
        }
    now = datetime.now(tz)
    return {"timezone": normalized, "datetime": now.isoformat(timespec="seconds")}


def _get_weather_sync(city: str) -> dict[str, Any]:
    query = urllib.parse.urlencode({"name": city, "count": 1, "language": "en", "format": "json"})
    geo = _fetch_json(f"https://geocoding-api.open-meteo.com/v1/search?{query}")
    results = geo.get("results") or []
    if not results:
        return {"error": f"could not find location: {city}"}

    place = results[0]
    lat = place["latitude"]
    lon = place["longitude"]
    weather_query = urllib.parse.urlencode(
        {
            "latitude": lat,
            "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
            "timezone": "auto",
        }
    )
    forecast = _fetch_json(f"https://api.open-meteo.com/v1/forecast?{weather_query}")
    current = forecast.get("current") or {}
    code = current.get("weather_code")
    return {
        "location": f"{place.get('name', city)}, {place.get('country', '')}".strip(", "),
        "temperature_c": current.get("temperature_2m"),
        "feels_like_c": current.get("apparent_temperature"),
        "humidity_percent": current.get("relative_humidity_2m"),
        "wind_kmh": current.get("wind_speed_10m"),
        "condition": _WEATHER_CODES.get(code, f"weather code {code}"),
        "observed_at": current.get("time"),
    }


async def get_weather(city: str) -> dict[str, Any]:
    """Fetch current live weather for a city using Open-Meteo."""
    return await asyncio.to_thread(_get_weather_sync, city)


def build_default_registry() -> ToolRegistry:
    """Create a ToolRegistry with the default built-in tools."""
    registry = ToolRegistry()
    registry.register(
        name="get_current_time",
        description="Get the current date and time in a given IANA timezone (e.g. 'Asia/Kolkata', 'UTC').",
        parameters={
            "type": "object",
            "properties": {
                "tz_name": {
                    "type": "string",
                    "description": "IANA timezone name, defaults to UTC.",
                }
            },
        },
        fn=get_current_time,
    )
    registry.register(
        name="get_weather",
        description="Get the current live weather conditions and temperature for a city.",
        parameters={
            "type": "object",
            "properties": {
                "city": {
                    "type": "string",
                    "description": "City name, e.g. 'Bangalore' or 'London'.",
                }
            },
            "required": ["city"],
        },
        fn=get_weather,
    )
    return registry

