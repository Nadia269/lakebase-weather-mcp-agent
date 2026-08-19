"""
Weather broker — adapter module wrapping the Open-Meteo API.
No API key required. All HTTP/parsing logic lives here so the MCP tool
functions in weather_mcp_server.py stay thin.
"""

import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

WEATHER_CODE_DESCRIPTIONS = {
    0: "Clear sky",
    1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}


class WeatherError(Exception):
    """Raised when a location can't be resolved or the API call fails."""
    pass


def _describe_code(code):
    return WEATHER_CODE_DESCRIPTIONS.get(code, f"Unknown conditions (code {code})")


def geocode_location(location: str) -> dict:
    """Resolve a free-text location name to lat/lon via Open-Meteo's geocoding API.

    Args:
        location: City name, e.g. "Chicago" or "Austin, TX".

    Returns:
        dict with keys: name, latitude, longitude, country, admin1 (state/region).

    Raises:
        WeatherError: if the location can't be resolved or the request fails.
    """
    try:
        resp = requests.get(GEOCODING_URL, params={"name": location, "count": 1}, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise WeatherError(f"Geocoding request failed: {e}")

    data = resp.json()
    results = data.get("results")
    if not results:
        raise WeatherError(f"Could not resolve location: {location!r}")

    r = results[0]
    return {
        "name": r.get("name"),
        "latitude": r.get("latitude"),
        "longitude": r.get("longitude"),
        "country": r.get("country"),
        "admin1": r.get("admin1"),
    }


def get_current_conditions(location: str) -> dict:
    """Fetch current weather conditions for a location.

    Args:
        location: City name, e.g. "Chicago".

    Returns:
        dict with resolved_location, temperature_c, humidity_pct, wind_kmh, conditions.

    Raises:
        WeatherError: if the location can't be resolved or the API call fails.
    """
    geo = geocode_location(location)
    params = {
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
        "timezone": "auto",
    }
    try:
        resp = requests.get(FORECAST_URL, params=params, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise WeatherError(f"Forecast request failed: {e}")

    current = resp.json().get("current", {})
    return {
        "resolved_location": f"{geo['name']}, {geo.get('admin1') or geo.get('country')}",
        "temperature_c": current.get("temperature_2m"),
        "humidity_pct": current.get("relative_humidity_2m"),
        "wind_kmh": current.get("wind_speed_10m"),
        "conditions": _describe_code(current.get("weather_code")),
    }


def get_forecast(location: str, days: int = 3) -> dict:
    """Fetch a multi-day forecast for a location.

    Args:
        location: City name, e.g. "Austin".
        days: Number of forecast days to return (1-16, clamped server-side).

    Returns:
        dict with resolved_location and a list of daily forecasts, each with
        date, temp_high_c, temp_low_c, precipitation_probability_pct, conditions.

    Raises:
        WeatherError: if the location can't be resolved or the API call fails.
    """
    days = max(1, min(days, 16))
    geo = geocode_location(location)
    params = {
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "timezone": "auto",
        "forecast_days": days,
    }
    try:
        resp = requests.get(FORECAST_URL, params=params, timeout=10)
        resp.raise_for_status()
    except requests.RequestException as e:
        raise WeatherError(f"Forecast request failed: {e}")

    daily = resp.json().get("daily", {})
    dates = daily.get("time", [])
    highs = daily.get("temperature_2m_max", [])
    lows = daily.get("temperature_2m_min", [])
    precip = daily.get("precipitation_probability_max", [])
    codes = daily.get("weather_code", [])

    forecast_days = []
    for i in range(len(dates)):
        forecast_days.append({
            "date": dates[i],
            "temp_high_c": highs[i] if i < len(highs) else None,
            "temp_low_c": lows[i] if i < len(lows) else None,
            "precipitation_probability_pct": precip[i] if i < len(precip) else None,
            "conditions": _describe_code(codes[i]) if i < len(codes) else "Unknown",
        })

    return {
        "resolved_location": f"{geo['name']}, {geo.get('admin1') or geo.get('country')}",
        "forecast": forecast_days,
    }