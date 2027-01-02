# app/services/charging_stations.py
"""
Bornes rapides publiques du Canada, selon le département de l'Énergie des États-Unis.

Cette base reçoit chaque jour les bornes du Circuit électrique et de FLO, entre autres.
On télécharge la liste entière, une fois par jour au plus : le service n'apprend rien du
trajet. Elle ne dit pas si une borne est libre en ce moment.
https://developer.nlr.gov/docs/transportation/alt-fuel-stations-v1/all/
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import requests

from app.core.config import settings

logger = logging.getLogger(__name__)

URL = "https://developer.nlr.gov/api/alt-fuel-stations/v1.json"
REFRESH_EVERY = timedelta(hours=24)
# Après un échec, la vieille liste sert sans refaire attendre chaque calcul.
RETRY_AFTER = timedelta(minutes=10)
# Connecteurs de la base. L'Ioniq 5 2024 accepte le premier, et l'autre avec un adaptateur.
PLUGS = {"J1772COMBO": "ccs", "TESLA": "tesla", "J3271": None}


class Unavailable(Exception):
    """Le message est montré à l'utilisateur."""


@dataclass(frozen=True)
class Offer:
    """Un type de borne à cet endroit. Puissance nulle : inconnue."""

    plug: str
    power_kw: float | None
    ports: int


@dataclass(frozen=True)
class Station:
    id: int
    name: str
    address: str
    latitude: float
    longitude: float
    network: str | None
    pricing: str | None
    hours: str | None
    confirmed_on: date | None
    offers: tuple[Offer, ...]


@dataclass(frozen=True)
class Listing:
    stations: tuple[Station, ...]
    fetched_at: datetime


class StationStore:
    def __init__(self, folder: Path | None = None) -> None:
        self._folder = folder
        self._lock = threading.Lock()
        self._listing: Listing | None = None
        self._tried_at: datetime | None = None

    @property
    def _path(self) -> Path:
        return (self._folder or settings.ROUTING_DIR) / "stations.json"

    @property
    def configured(self) -> bool:
        return settings.STATIONS_API_KEY is not None

    def known(self) -> Listing | None:
        """Sans rien demander."""
        if self._listing is None:
            self._listing = self._load()
        return self._listing

    def get(self, now: datetime) -> Listing:
        """La liste du jour, sinon la dernière connue : sa date est montrée."""
        with self._lock:
            known = self.known()
            if known and now - known.fetched_at < REFRESH_EVERY:
                return known
            if not self.configured:
                if known:
                    return known
                raise Unavailable("Il manque la clé gratuite de la liste des bornes.")
            if self._tried_at is None or now - self._tried_at >= RETRY_AFTER:
                self._tried_at = now
                try:
                    self._save(Listing(_fetch(), now))
                except Unavailable:
                    if known is None:
                        self._tried_at = None
                        raise
            if self._listing is None:
                raise Unavailable("La liste des bornes ne répond pas. Réessaie plus tard.")
            return self._listing

    def _load(self) -> Listing | None:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
            return Listing(
                tuple(_restore(row) for row in data["stations"]),
                datetime.fromisoformat(data["fetched_at"]),
            )
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _save(self, listing: Listing) -> None:
        self._listing = listing
        content = {
            "fetched_at": listing.fetched_at.isoformat(),
            "stations": [asdict(station) for station in listing.stations],
        }
        fresh = self._path.with_suffix(".new")
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            fresh.write_text(json.dumps(content, default=str), encoding="utf-8")
            os.replace(fresh, self._path)
        except OSError as exc:
            # En mémoire jusqu'au prochain démarrage
            logger.warning("Liste des bornes non enregistrée : %s", exc)


store = StationStore()


def _restore(row: dict) -> Station:
    offers = tuple(Offer(**offer) for offer in row["offers"])
    day = row["confirmed_on"]
    return Station(
        **{
            **row,
            "offers": offers,
            "confirmed_on": date.fromisoformat(day) if day else None,
        }
    )


def _fetch() -> tuple[Station, ...]:
    key = settings.STATIONS_API_KEY
    try:
        response = requests.get(
            URL,
            params={
                "api_key": key.get_secret_value() if key else "",
                "country": "CA",
                "fuel_type": "ELEC",
                "ev_charging_level": "dc_fast",
                "status": "E",
                "access": "public",
                "limit": "all",
            },
            timeout=60,
        )
    except requests.RequestException as exc:
        # Sans détail : l'adresse de la demande contient la clé.
        logger.warning("Liste des bornes : %s", type(exc).__name__)
        raise Unavailable("La liste des bornes ne répond pas. Réessaie plus tard.") from None
    if response.status_code in (401, 403):
        raise Unavailable("La clé de la liste des bornes est refusée. Vérifie-la dans .env.")
    if response.status_code == 429:
        raise Unavailable("La clé de la liste des bornes a trop servi. Réessaie plus tard.")
    try:
        rows = response.json()["fuel_stations"] if response.ok else []
        found = tuple(station for row in rows if (station := _read(row)))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        logger.warning("Liste des bornes illisible : %s", type(exc).__name__)
        found = ()
    if not found:
        # Jamais « aucune borne au Canada » : c'est une panne.
        raise Unavailable("La liste des bornes ne répond pas. Réessaie plus tard.")
    return found


def _read(row: dict) -> Station | None:
    offers = _offers(row)
    if not offers or row.get("restricted_access") or row.get("latitude") is None:
        return None
    day = row.get("date_last_confirmed")
    network = row.get("ev_network")
    return Station(
        id=int(row["id"]),
        name=str(row.get("station_name") or "Borne"),
        address=", ".join(
            str(part) for part in (row.get("street_address"), row.get("city")) if part
        ),
        latitude=float(row["latitude"]),
        longitude=float(row["longitude"]),
        network=None if network in (None, "Non-Networked") else str(network),
        pricing=row.get("ev_pricing_fr") or row.get("ev_pricing"),
        hours=_hours(row),
        confirmed_on=date.fromisoformat(day) if day else None,
        offers=offers,
    )


def _hours(row: dict) -> str | None:
    """En français s'il existe. Presque toutes ont la même phrase, parfois sans traduction."""
    text = row.get("access_days_time_fr") or row.get("access_days_time")
    return "24 h sur 24" if str(text).strip().lower() == "24 hours daily" else text


def _offers(row: dict) -> tuple[Offer, ...]:
    """Une offre par type de prise et par puissance."""
    ports: dict[tuple[str, float | None], int] = defaultdict(int)
    for unit in row.get("ev_charging_units") or []:
        if unit.get("charging_level") != "dc_fast":
            continue
        for name, connector in (unit.get("connectors") or {}).items():
            if plug := PLUGS.get(name):
                power = connector.get("power_kw")
                ports[plug, float(power) if power else None] += int(
                    connector.get("port_count") or 1
                )
    if not ports:
        # Station sans détail : on sait seulement qu'elle est rapide.
        count = int(row.get("ev_dc_fast_num") or 1)
        for name in row.get("ev_connector_types") or []:
            if plug := PLUGS.get(name):
                ports[plug, None] = count
    return tuple(
        Offer(plug, power, count)
        for (plug, power), count in sorted(
            ports.items(), key=lambda item: (item[0][0], item[0][1] or 0)
        )
    )
