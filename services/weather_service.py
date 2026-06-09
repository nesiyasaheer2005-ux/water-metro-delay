"""
services/weather_service.py
============================
Fetches live weather + wave height from Open-Meteo (FREE, no API key).
  - Atmospheric API → wind, rain, temperature, storm codes
  - Marine API      → wave height, wave period
"""

import requests
from datetime import datetime

KOCHI_LAT = 9.9816
KOCHI_LON = 76.2999


def fetch_live_weather():
    """Returns combined atmospheric + marine weather dict."""
    atm    = _fetch_atmospheric()
    marine = _fetch_marine()
    return {**atm, **marine}


def _fetch_atmospheric():
    url = (
        "https://api.open-meteo.com/v1/forecast"
        f"?latitude={KOCHI_LAT}&longitude={KOCHI_LON}"
        "&current=temperature_2m,precipitation,rain,"
        "wind_speed_10m,wind_gusts_10m,weather_code"
        "&wind_speed_unit=kmh&forecast_days=1"
    )
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        c = r.json()["current"]
        return {
            "wind_speed_kmh":   round(c.get("wind_speed_10m", 0), 1),
            "wind_gusts_kmh":   round(c.get("wind_gusts_10m", 0), 1),
            "rain_mm":          round(c.get("rain", 0), 2),
            "precipitation_mm": round(c.get("precipitation", 0), 2),
            "weather_code":     c.get("weather_code", 0),
            "temperature_c":    round(c.get("temperature_2m", 28), 1),
            "description":      _weather_label(c.get("weather_code", 0)),
            "fetched_at":       datetime.now().strftime("%H:%M:%S"),
            "source":           "Open-Meteo (Live)",
        }
    except Exception as e:
        print(f"[WeatherService] Atmospheric error: {e}")
        return {
            "wind_speed_kmh": 10.0, "wind_gusts_kmh": 15.0,
            "rain_mm": 0.0, "precipitation_mm": 0.0,
            "weather_code": 1, "temperature_c": 30.0,
            "description": "Partly Cloudy (estimated)",
            "fetched_at": datetime.now().strftime("%H:%M:%S"),
            "source": "Fallback",
        }


def _fetch_marine():
    url = (
        "https://marine-api.open-meteo.com/v1/marine"
        f"?latitude={KOCHI_LAT}&longitude={KOCHI_LON}"
        "&current=wave_height,wave_period,wind_wave_height"
        "&forecast_days=1"
    )
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        c = r.json()["current"]
        wave_h = round(c.get("wave_height", 0.0), 2)
        return {
            "wave_height_m":      wave_h,
            "wave_period_s":      round(c.get("wave_period", 0.0), 1),
            "wind_wave_height_m": round(c.get("wind_wave_height", 0.0), 2),
            "wave_label":         _wave_label(wave_h),
        }
    except Exception as e:
        print(f"[WeatherService] Marine error: {e}")
        return {
            "wave_height_m": 0.3, "wave_period_s": 4.0,
            "wind_wave_height_m": 0.2,
            "wave_label": "Calm (estimated)",
        }


def _wave_label(h):
    if h < 0.3: return "Calm 🟢"
    if h < 0.6: return "Slight 🟡"
    if h < 1.0: return "Moderate 🟠"
    if h < 1.5: return "Rough 🔴"
    return "Very Rough ⛔"


def _weather_label(code):
    labels = {
        0: "Clear Sky ☀️",
        1: "Mainly Clear 🌤️", 2: "Partly Cloudy ⛅", 3: "Overcast ☁️",
        45: "Foggy 🌫️", 48: "Icy Fog 🌫️",
        51: "Light Drizzle 🌦️", 53: "Moderate Drizzle 🌦️", 55: "Dense Drizzle 🌧️",
        61: "Slight Rain 🌧️", 63: "Moderate Rain 🌧️", 65: "Heavy Rain 🌧️",
        80: "Rain Showers 🌦️", 81: "Moderate Showers 🌧️", 82: "Violent Showers ⛈️",
        95: "Thunderstorm ⛈️", 96: "Thunderstorm + Hail ⛈️", 99: "Heavy Thunderstorm ⛈️",
    }
    return labels.get(code, f"Weather Code {code}")