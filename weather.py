import json
import logging
import urllib.parse
import urllib.request

from mcp.server.fastmcp import FastMCP

logging.basicConfig(level=logging.INFO)

mcp = FastMCP("weather")


def _http_get_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "mcp-weather-server/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = resp.read().decode("utf-8")
    return json.loads(data)


@mcp.tool()
def get_weather(location: str, units: str = "metric") -> dict:
    """Get current weather for a location.

    Args:
        location: City name, e.g. "San Francisco" or "London".
        units: "metric" or "imperial".
    """
    if not location or not location.strip():
        raise ValueError("location is required")

    units = units.lower().strip()
    if units not in {"metric", "imperial"}:
        raise ValueError("units must be 'metric' or 'imperial'")

    geo_url = (
        "https://geocoding-api.open-meteo.com/v1/search?"
        + urllib.parse.urlencode(
            {
                "name": location,
                "count": 1,
                "language": "en",
                "format": "json",
            }
        )
    )
    geo = _http_get_json(geo_url)
    results = geo.get("results") or []
    if not results:
        raise ValueError(f"No results for location: {location}")

    first = results[0]
    lat = first.get("latitude")
    lon = first.get("longitude")
    name = first.get("name")
    country = first.get("country")

    temp_unit = "celsius" if units == "metric" else "fahrenheit"
    wind_unit = "kmh" if units == "metric" else "mph"

    forecast_url = (
        "https://api.open-meteo.com/v1/forecast?"
        + urllib.parse.urlencode(
            {
                "latitude": lat,
                "longitude": lon,
                "current": "temperature_2m,weather_code,wind_speed_10m",
                "temperature_unit": temp_unit,
                "wind_speed_unit": wind_unit,
            }
        )
    )

    forecast = _http_get_json(forecast_url)
    current = forecast.get("current") or {}

    return {
        "location": {
            "name": name,
            "country": country,
            "latitude": lat,
            "longitude": lon,
        },
        "current": current,
        "units": { 
            "temperature": temp_unit,
            "wind_speed": wind_unit,
        },
        "source": "open-meteo.com",
    }


if __name__ == "__main__":
    mcp.run()
