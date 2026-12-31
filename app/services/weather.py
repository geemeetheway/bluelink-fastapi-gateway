# app/services/weather.py
"""
Température extérieure, par Open-Meteo (gratuit, sans compte, usage non commercial).

Hyundai ne la fournit pas au Canada. La position envoyée est arrondie à un
dixième de degré, soit environ 10 km.
"""

from __future__ import annotations

import logging
from datetime import date

import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

URL = "https://api.open-meteo.com/v1/forecast"
MAX_PAST_DAYS = 92


def _get(latitude: float, longitude: float, **params) -> dict | None:
    try:
        response = requests.get(
            URL,
            params={
                "latitude": round(latitude, 1),
                "longitude": round(longitude, 1),
                "timezone": settings.TIMEZONE,
                **params,
            },
            timeout=10,
        )
        response.raise_for_status()
        return response.json()
    except (requests.RequestException, ValueError):
        # Sans détail : l'adresse de la requête contient la position.
        logger.warning("Météo indisponible")
        return None


def current_temperature(latitude: float, longitude: float) -> float | None:
    data = _get(latitude, longitude, current="temperature_2m", forecast_days=1)
    try:
        return float(data["current"]["temperature_2m"]) if data else None
    except (KeyError, TypeError, ValueError):
        return None


def daily_means(latitude: float, longitude: float, days: int) -> dict[date, float]:
    data = _get(
        latitude,
        longitude,
        daily="temperature_2m_mean",
        past_days=min(days, MAX_PAST_DAYS),
        forecast_days=1,
    )
    try:
        daily = data["daily"] if data else {"time": [], "temperature_2m_mean": []}
        return {
            date.fromisoformat(day): float(value)
            for day, value in zip(daily["time"], daily["temperature_2m_mean"], strict=True)
            if value is not None
        }
    except (KeyError, TypeError, ValueError):
        return {}
