"""
Weather MCP server — exposes weather tools over the Model Context Protocol
using FastMCP, backed by weather_broker.py (Open-Meteo, no API key needed).
"""

import os
from fastmcp import FastMCP
import weather_broker

mcp = FastMCP("weather-tools")

UMBRELLA_THRESHOLD_PCT = 40  # precipitation probability above this = recommend umbrella


@mcp.tool
def get_current_weather(location: str) -> dict:
    """Get current weather conditions for a location.

    Args:
        location: City name, e.g. "Chicago" or "Austin, TX".

    Returns:
        dict with resolved_location, temperature_c, humidity_pct, wind_kmh, conditions.
        On failure, returns {"error": "<message>"} instead of raising.
    """
    try:
        return weather_broker.get_current_conditions(location)
    except weather_broker.WeatherError as e:
        return {"error": str(e)}


@mcp.tool
def get_forecast(location: str, days: int = 3) -> dict:
    """Get a multi-day weather forecast for a location.

    Args:
        location: City name, e.g. "Chicago" or "Austin, TX".
        days: Number of days to forecast (1-16). Defaults to 3.

    Returns:
        dict with resolved_location and a list of daily forecasts (date,
        temp_high_c, temp_low_c, precipitation_probability_pct, conditions).
        On failure, returns {"error": "<message>"} instead of raising.
    """
    try:
        return weather_broker.get_forecast(location, days)
    except weather_broker.WeatherError as e:
        return {"error": str(e)}


@mcp.tool
def predict_umbrella_needed(location: str, days_ahead: int = 1) -> dict:
    """Recommend whether to bring an umbrella, based on forecast precipitation chance.

    Applies a simple threshold: if the precipitation probability for the target
    day exceeds 40%, an umbrella is recommended. This is a derived judgment call
    built on top of get_forecast's raw data, not a passthrough of the API response.

    Args:
        location: City name, e.g. "Chicago" or "Austin, TX".
        days_ahead: How many days from today to check (0 = today, 1 = tomorrow, etc).
            Defaults to 1 (tomorrow).

    Returns:
        dict with resolved_location, date, precipitation_probability_pct,
        umbrella_recommended (bool), and reasoning (str explaining the call).
        On failure, returns {"error": "<message>"} instead of raising.
    """
    try:
        result = weather_broker.get_forecast(location, days=max(days_ahead + 1, 1))
    except weather_broker.WeatherError as e:
        return {"error": str(e)}

    forecast_days = result.get("forecast", [])
    if days_ahead >= len(forecast_days):
        return {"error": f"No forecast data available {days_ahead} day(s) ahead"}

    day = forecast_days[days_ahead]
    precip_pct = day.get("precipitation_probability_pct") or 0
    recommended = precip_pct > UMBRELLA_THRESHOLD_PCT

    reasoning = (
        f"Precipitation probability is {precip_pct}%, which "
        f"{'exceeds' if recommended else 'is below'} the {UMBRELLA_THRESHOLD_PCT}% "
        f"threshold, so an umbrella is {'recommended' if recommended else 'not recommended'}."
    )

    return {
        "resolved_location": result.get("resolved_location"),
        "date": day.get("date"),
        "precipitation_probability_pct": precip_pct,
        "umbrella_recommended": recommended,
        "reasoning": reasoning,
    }


if __name__ == "__main__":
    port = int(os.getenv("FLASK_RUN_PORT", os.getenv("PORT", 8000)))
    mcp.run(transport="streamable-http", host="0.0.0.0", port=port)