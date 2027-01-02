# app/services/weather.py
"""
Température extérieure, par Open-Meteo (gratuit, sans compte, usage non commercial).

Hyundai ne la fournit pas au Canada. La position envoyée est arrondie à un
dixième de degré, soit environ 10 km.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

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


@dataclass(frozen=True)
class Night:
    snow_cm: float
    # Pluie ou bruine verglaçante. Estimation : toute l'eau des heures où elle est prévue.
    ice_mm: float
    lowest: float


# Codes de l'OMM : bruine et pluie verglaçantes
FREEZING_RAIN = (56, 57, 66, 67)


def _hours(
    latitude: float,
    longitude: float,
    start: datetime,
    end: datetime,
    variables: tuple[str, ...],
    **params,
) -> list[dict[str, float]] | None:
    """Heures prévues après `start` et jusqu'à `end`. Nul si la prévision manque."""
    data = _get(latitude, longitude, hourly=",".join(variables), forecast_days=2, **params)
    try:
        if data is None:
            return None
        # Les heures sont locales, avec un décalage fixe, même s'il change cette nuit-là.
        offset = timedelta(seconds=data["utc_offset_seconds"])
        rows = zip(
            data["hourly"]["time"], *(data["hourly"][name] for name in variables), strict=True
        )
        return [
            {name: float(value) for name, value in zip(variables, values, strict=True)}
            for hour, *values in rows
            if None not in values
            and start < (datetime.fromisoformat(hour) - offset).replace(tzinfo=UTC) <= end
        ]
    except (KeyError, TypeError, ValueError):
        return None


def lowest_until(
    latitude: float, longitude: float, now: datetime, end: datetime
) -> float | None:
    """La température la plus basse prévue d'ici `end`. Nul si la prévision manque."""
    current_hour = now - timedelta(hours=1)
    hours = _hours(latitude, longitude, current_hour, end, ("temperature_2m",))
    return min((hour["temperature_2m"] for hour in hours or ()), default=None)


def night(latitude: float, longitude: float, start: datetime, end: datetime) -> Night | None:
    """
    Neige et verglas entre ces deux moments. Ce qui est déjà passé compte aussi :
    il est sur la voiture. Nul si une seule heure manque.
    """
    hours = _hours(
        latitude,
        longitude,
        start,
        end,
        ("snowfall", "precipitation", "weather_code", "temperature_2m"),
        past_days=1,
    )
    if not hours or len(hours) < (end - start) // timedelta(hours=1):
        return None
    return Night(
        snow_cm=round(sum(hour["snowfall"] for hour in hours), 1),
        ice_mm=round(
            sum(h["precipitation"] for h in hours if h["weather_code"] in FREEZING_RAIN), 1
        ),
        lowest=min(hour["temperature_2m"] for hour in hours),
    )


def mean_on(latitude: float, longitude: float, day: date) -> float | None:
    """Moyenne prévue pour demain ou après-demain."""
    return daily_means(latitude, longitude, 0, forecast_days=3).get(day)


def daily_means(
    latitude: float, longitude: float, days: int, forecast_days: int = 1
) -> dict[date, float]:
    data = _get(
        latitude,
        longitude,
        daily="temperature_2m_mean",
        past_days=min(days, MAX_PAST_DAYS),
        forecast_days=forecast_days,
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
