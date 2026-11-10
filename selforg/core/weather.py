"""Current weather + today's forecast from Open-Meteo (free, no API key).

Location comes from the `weather_location` setting (a city name like
"Raleigh, NC" or "lat,lon"). If it's empty, we guess from your IP address via
ipapi.co. Network calls are blocking; run them in a worker thread.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlencode

_HEADERS = {"User-Agent": "SelfOrg weather"}
_GEOCODE = "https://geocoding-api.open-meteo.com/v1/search?"
_FORECAST = "https://api.open-meteo.com/v1/forecast?"
_IP_LOOKUP = "https://ipapi.co/json/"
_LATLON_RE = re.compile(r"^\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*$")

# WMO weather codes -> (day symbol, description)
_CODES = {
    0: ("☀", "Clear"), 1: ("☀", "Mostly clear"), 2: ("☁", "Partly cloudy"), 3: ("☁", "Overcast"),
    45: ("≋", "Fog"), 48: ("≋", "Freezing fog"),
    51: ("☂", "Light drizzle"), 53: ("☂", "Drizzle"), 55: ("☂", "Heavy drizzle"),
    56: ("☂", "Freezing drizzle"), 57: ("☂", "Freezing drizzle"),
    61: ("☂", "Light rain"), 63: ("☂", "Rain"), 65: ("☂", "Heavy rain"),
    66: ("☂", "Freezing rain"), 67: ("☂", "Freezing rain"),
    71: ("❄", "Light snow"), 73: ("❄", "Snow"), 75: ("❄", "Heavy snow"), 77: ("❄", "Snow grains"),
    80: ("☂", "Rain showers"), 81: ("☂", "Rain showers"), 82: ("☂", "Heavy showers"),
    85: ("❄", "Snow showers"), 86: ("❄", "Heavy snow showers"),
    95: ("⚡", "Thunderstorm"), 96: ("⚡", "Thunderstorm, hail"), 99: ("⚡", "Thunderstorm, hail"),
}


@dataclass
class Place:
    lat: float
    lon: float
    label: str


@dataclass
class Weather:
    place: str = ""
    temp: float | None = None
    feels_like: float | None = None
    code: int | None = None
    is_day: bool = True
    high: float | None = None
    low: float | None = None
    rain_chance: int | None = None
    unit: str = "F"
    lat: float | None = None
    lon: float | None = None
    error: str | None = None

    @property
    def symbol(self) -> str:
        sym = _CODES.get(self.code, ("?", ""))[0]
        return "☾" if sym == "☀" and not self.is_day else sym

    @property
    def description(self) -> str:
        return _CODES.get(self.code, ("", "Unknown"))[1]


def _get_json(url: str, timeout: float = 8) -> dict:
    req = urllib.request.Request(url, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def resolve_place(location: str) -> Place | None:
    """City name or 'lat,lon' -> Place. Empty string -> guess from IP."""
    location = location.strip()
    if m := _LATLON_RE.match(location):
        return Place(float(m.group(1)), float(m.group(2)), location)
    if not location:
        data = _get_json(_IP_LOOKUP)
        if "latitude" not in data:
            return None
        label = ", ".join(p for p in (data.get("city"), data.get("region_code")) if p)
        return Place(data["latitude"], data["longitude"], label or "your area")
    # Geocoding matches on the city name only; use the rest ("NC", "France") to pick among results.
    city, _, hint = location.partition(",")
    data = _get_json(_GEOCODE + urlencode({"name": city.strip(), "count": 10}))
    results = data.get("results") or []
    hint = hint.strip().lower()
    if hint:
        def matches(r):
            fields = (r.get("admin1", ""), r.get("country", ""), r.get("country_code", ""))
            return any(hint == f.lower() or hint in f.lower() for f in fields if f) or _us_state(hint) == r.get("admin1")
        results = [r for r in results if matches(r)] or results
    if not results:
        return None
    r = results[0]
    label = ", ".join(p for p in (r.get("name"), r.get("admin1") or r.get("country")) if p)
    return Place(r["latitude"], r["longitude"], label)


def fetch_weather(place: Place, unit: str = "fahrenheit") -> Weather:
    params = {
        "latitude": place.lat, "longitude": place.lon,
        "current": "temperature_2m,apparent_temperature,weather_code,is_day",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "temperature_unit": unit, "timezone": "auto", "forecast_days": 1,
    }
    data = _get_json(_FORECAST + urlencode(params))
    cur, daily = data.get("current", {}), data.get("daily", {})
    first = lambda key: (daily.get(key) or [None])[0]  # noqa: E731
    return Weather(
        place=place.label,
        temp=cur.get("temperature_2m"),
        feels_like=cur.get("apparent_temperature"),
        code=cur.get("weather_code"),
        is_day=bool(cur.get("is_day", 1)),
        high=first("temperature_2m_max"),
        low=first("temperature_2m_min"),
        rain_chance=first("precipitation_probability_max"),
        unit="C" if unit == "celsius" else "F",
        lat=place.lat,
        lon=place.lon,
    )


def get_weather(location: str, unit: str = "fahrenheit") -> Weather:
    """Resolve the location and fetch weather; never raises."""
    try:
        place = resolve_place(location)
        if place is None:
            return Weather(error=f"Couldn't find '{location}'" if location else "Couldn't detect location")
        return fetch_weather(place, unit)
    except (urllib.error.URLError, TimeoutError, OSError):
        return Weather(error="Weather unavailable (offline?)")
    except (ValueError, KeyError):
        return Weather(error="Weather service gave a bad response")


_STATES = {
    "al": "Alabama", "ak": "Alaska", "az": "Arizona", "ar": "Arkansas", "ca": "California", "co": "Colorado",
    "ct": "Connecticut", "de": "Delaware", "fl": "Florida", "ga": "Georgia", "hi": "Hawaii", "id": "Idaho",
    "il": "Illinois", "in": "Indiana", "ia": "Iowa", "ks": "Kansas", "ky": "Kentucky", "la": "Louisiana",
    "me": "Maine", "md": "Maryland", "ma": "Massachusetts", "mi": "Michigan", "mn": "Minnesota",
    "ms": "Mississippi", "mo": "Missouri", "mt": "Montana", "ne": "Nebraska", "nv": "Nevada",
    "nh": "New Hampshire", "nj": "New Jersey", "nm": "New Mexico", "ny": "New York", "nc": "North Carolina",
    "nd": "North Dakota", "oh": "Ohio", "ok": "Oklahoma", "or": "Oregon", "pa": "Pennsylvania",
    "ri": "Rhode Island", "sc": "South Carolina", "sd": "South Dakota", "tn": "Tennessee", "tx": "Texas",
    "ut": "Utah", "vt": "Vermont", "va": "Virginia", "wa": "Washington", "wv": "West Virginia",
    "wi": "Wisconsin", "wy": "Wyoming", "dc": "District of Columbia",
}


def _us_state(abbrev: str) -> str | None:
    return _STATES.get(abbrev.lower())
