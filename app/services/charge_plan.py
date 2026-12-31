# app/services/charge_plan.py
"""Plage de recharge : la nuit, prolongée seulement si elle ne suffit pas."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from app.schemas.history import OffPeak
from app.services.history import CHARGE_EFFICIENCY

# Le froid ralentit la recharge, surtout au début.
TIME_MARGIN = 1.15
STEP = timedelta(minutes=15)
# La voiture répète la même plage chaque jour : elle ne peut pas durer 24 h.
MAX_WINDOW = timedelta(hours=23)


@dataclass(frozen=True)
class Plan:
    """Plage à écrire dans la voiture. Elle contient toujours la nuit complète."""

    start: datetime
    end: datetime
    extended: bool
    # Faux si même une recharge immédiate ne suffit pas avant le départ
    ready: bool


def next_time(at: time, after: datetime) -> datetime:
    """Prochaine fois qu'il sera cette heure, strictement après le moment donné."""
    moment = datetime.combine(after.date(), at, after.tzinfo)
    return moment if moment > after else moment + timedelta(days=1)


def last_time(at: time, until: datetime) -> datetime:
    """Dernière fois qu'il a été cette heure, au moment donné ou avant."""
    moment = datetime.combine(until.date(), at, until.tzinfo)
    return moment if moment <= until else moment - timedelta(days=1)


def make_plan(
    rule: OffPeak, now: datetime, level: int, limit: int, battery_kwh: float
) -> Plan:
    """`now` est en heure locale. Le début est avancé avant de retarder la fin."""
    departure = next_time(rule.departure, now)
    if contains(rule.start, rule.end, departure):
        night_end = next_time(rule.end, departure)
    else:
        night_end = last_time(rule.end, departure)
    night_start = last_time(rule.start, night_end)
    usable_end = min(night_end, departure)

    energy = (limit - level) / 100 * battery_kwh
    needed = timedelta(hours=energy / (rule.charger_kw * CHARGE_EFFICIENCY) * TIME_MARGIN)
    if usable_end - max(night_start, now) >= needed:
        return Plan(night_start, night_end, extended=False, ready=True)

    # Ce qu'il faut pour cette recharge, puis la nuit complète autour
    must_start = _floor(max(now, usable_end - needed))
    must_end = _ceil(min(departure, max(now, usable_end - needed) + needed))
    start, end = min(must_start, night_start), max(must_end, night_end)
    if end - start > MAX_WINDOW:
        end = max(must_end, start + MAX_WINDOW)
        start = max(start, end - MAX_WINDOW)
    return Plan(start, end, extended=True, ready=now + needed <= departure)


def covers(start: time, end: time, plan: Plan, now: datetime) -> bool:
    """La plage déjà dans la voiture suffit-elle pour ce plan ?"""
    wanted = max(plan.start, now)
    opened = last_time(start, wanted)
    return next_time(end, opened) >= plan.end


def contains(start: time, end: time, now: datetime) -> bool:
    return next_time(end, last_time(start, now)) > now


def _floor(moment: datetime) -> datetime:
    extra = timedelta(minutes=moment.minute % 15, seconds=moment.second)
    return moment - extra - timedelta(microseconds=moment.microsecond)


def _ceil(moment: datetime) -> datetime:
    floor = _floor(moment)
    return floor if floor == moment else floor + STEP
