# app/services/places.py
"""
Recherche d'un endroit par son nom, avec Nominatim (OpenStreetMap).

Seul le texte cherché est envoyé, à la demande : jamais le départ, la position de la
voiture ni le trajet. Conditions du service : une demande par seconde au plus, et pas de
suggestions pendant la frappe.
https://operations.osmfoundation.org/policies/nominatim/
"""

from __future__ import annotations

import logging
import threading
import time
from functools import lru_cache

import requests

from app.core.config import settings
from app.schemas.planner import Place

logger = logging.getLogger(__name__)

AGENT = "bluelink-fastapi-gateway (https://github.com/geemeetheway/bluelink-fastapi-gateway)"
SECONDS_BETWEEN = 1.0
MAX_RESULTS = 5

_lock = threading.Lock()
_last = 0.0


class Unavailable(Exception):
    """Le message est montré à l'utilisateur."""


def search(text: str) -> list[Place]:
    if not settings.GEOCODER_URL:
        raise Unavailable("La recherche par nom est désactivée. Choisis sur la carte.")
    return list(_search(" ".join(text.split()).casefold()))


# La même recherche ne repart pas : les conditions du service le demandent.
@lru_cache(maxsize=200)
def _search(text: str) -> tuple[Place, ...]:
    global _last
    with _lock:
        time.sleep(max(0.0, _last + SECONDS_BETWEEN - time.monotonic()))
        try:
            response = requests.get(
                settings.GEOCODER_URL,
                params={
                    "q": text,
                    "format": "jsonv2",
                    "limit": MAX_RESULTS,
                    "countrycodes": "ca,us",
                    "accept-language": "fr-CA,fr",
                },
                headers={"User-Agent": AGENT},
                timeout=10,
            )
            response.raise_for_status()
            return tuple(
                Place(
                    name=row["display_name"],
                    latitude=float(row["lat"]),
                    longitude=float(row["lon"]),
                )
                for row in response.json()
            )
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            # Sans détail : l'adresse de la demande contient le texte cherché.
            logger.warning("Recherche d'un endroit : %s", type(exc).__name__)
            raise Unavailable(
                "La recherche ne répond pas. Réessaie, ou choisis sur la carte."
            ) from None
        finally:
            _last = time.monotonic()
