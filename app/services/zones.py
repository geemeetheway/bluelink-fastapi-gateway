# app/services/zones.py
"""
Zones surveillées : heures de surveillance, et position de la voiture par rapport à
chaque zone. Ce module calcule; les automatisations alertent.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import Zone, ZoneWatch
from app.services import charge_plan, history

# Au bord de la zone, la position n'est pas assez précise pour conclure.
MARGIN_KM = 0.1


# ----------------------------------------------------------------------
# Heures
# ----------------------------------------------------------------------
def next_window(rule: ZoneWatch, local: datetime) -> tuple[datetime, datetime] | None:
    """Période de surveillance en cours, sinon la prochaine. Nulle sans aucun jour."""
    begin, finish = (time(), time()) if rule.all_day else (rule.start, rule.end)
    # D'abord celle qui a pu commencer hier soir
    start = charge_plan.last_time(begin, local)
    for days in range(8):
        opening = datetime.combine(start.date() + timedelta(days=days), begin, local.tzinfo)
        closing = charge_plan.next_time(finish, opening)
        if opening.weekday() in rule.days and closing > local:
            return opening, closing
    return None


def is_watched(rule: ZoneWatch, moment: datetime) -> bool:
    """`moment` : heure du relevé, en UTC et sans fuseau."""
    at = moment.replace(tzinfo=UTC)
    if rule.paused_until is not None and at < rule.paused_until:
        return False
    window = next_window(rule, at.astimezone(history.local_zone()))
    return window is not None and window[0] <= at


# ----------------------------------------------------------------------
# Lieux
# ----------------------------------------------------------------------
def zone_key(zone: Zone) -> str:
    """Une zone déplacée ou agrandie repart à neuf : ce n'est pas la voiture qui bouge."""
    return f"{zone.latitude},{zone.longitude},{zone.radius_m}"


def follow(
    zones: list[Zone], known: dict[str, float | None], latest: VehicleStatus | None
) -> tuple[dict[str, float | None], list[Zone]]:
    """
    Met à jour les zones où se trouve la voiture, avec l'odomètre du dernier relevé
    fait à l'intérieur. Retourne aussi celles qu'elle vient de quitter.

    Une sortie demande deux preuves : une position nettement dehors, et un odomètre
    qui a avancé.
    """
    inside: dict[str, float | None] = {}
    left: list[Zone] = []
    for zone in zones:
        key = zone_key(zone)
        beyond = _km_beyond(zone, latest)
        if beyond is not None and beyond <= 0:
            inside[key] = latest.odometer_km
        elif key in known:
            if beyond is not None and beyond > MARGIN_KM and _drove(known[key], latest):
                left.append(zone)
            else:
                inside[key] = known[key]
    return inside, left


def _km_beyond(zone: Zone, latest: VehicleStatus | None) -> float | None:
    """Distance entre la voiture et le bord de la zone. Négative à l'intérieur."""
    if latest is None or latest.latitude is None or latest.longitude is None:
        return None
    distance = history.distance_km(
        zone.latitude, zone.longitude, latest.latitude, latest.longitude
    )
    return distance - zone.radius_m / 1000


def _drove(before: float | None, latest: VehicleStatus) -> bool:
    return None not in (before, latest.odometer_km) and latest.odometer_km > before


def names_text(names: list[str]) -> str:
    """« de la zone « Maison » », « des zones « Maison » et « Travail » »"""
    quoted = [f"« {name} »" for name in names]
    if len(quoted) == 1:
        return f"de la zone {quoted[0]}"
    return f"des zones {', '.join(quoted[:-1])} et {quoted[-1]}"
