# app/services/eco.py
"""
Score d'écoconduite : chaque journée, comparée à des journées semblables de la même auto.

100 est la consommation habituelle. 105 veut dire 5 % de mieux que prévu pour cette
température et cette distance. Le score parle d'énergie, pas de sécurité : Hyundai ne
donne ni la vitesse, ni les freinages, et rien ne dit s'il ventait ou s'il neigeait.
"""

from __future__ import annotations

import statistics
from collections import defaultdict
from collections.abc import Callable
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving
from app.schemas.history import EcoDay, EcoEffects, EcoHistory, EcoPeriod, EnergySplit
from app.services import history

POOL_DAYS = 365
# Autant de journées plus froides que de plus douces. Sinon, la journée la plus froide
# serait comparée à des plus douces, et le froid ferait baisser le score à lui seul.
EACH_SIDE = range(3, 6)
# Sans égard à la distance, il y a plus de journées : la médiane est plus stable.
EACH_SIDE_ANY_DISTANCE = range(3, 16)
TEMPERATURE_SPREAD = 5
DISTANCE_RATIO = 1.5
# Le froid vient par vagues : sans cet écart, une mauvaise semaine serait comparée à
# elle-même, et rien ne paraîtrait.
DAYS_APART = 7
# En kWh aux 100 km. En dessous, un écart ne mérite pas d'explication.
NOTABLE = 0.5
RECENT_DAYS = 30
LISTED_DAYS = 7
WEEKS = 26
MIN_DAYS_PER_WEEK = 3
MIN_DAYS_PER_MONTH = 5
POSTS = ("drivetrain_kwh", "climate_kwh", "accessories_kwh", "battery_care_kwh")


def eco_history(db: Session, vehicle_id: int) -> EcoHistory:
    today = history.local_today()
    rows = history.driving_days(db, vehicle_id, today - timedelta(days=POOL_DAYS))
    rows = [row for row in rows if row.distance_km >= history.MIN_DISTANCE_KM]
    return summarize(rows, today)


def summarize(rows: list[DailyDriving], today: date) -> EcoHistory:
    """`rows` : les journées de l'année, de la plus ancienne à la plus récente."""
    measured = [row for row in rows if row.temperature_c is not None]
    usual = statistics.median(map(_per_100, measured)) if measured else None
    days = [_day(row, measured, usual) for row in rows]
    recent = today - timedelta(days=RECENT_DAYS)
    return EcoHistory(
        usual_per_100_km=None if usual is None else round(usual, 1),
        days_with_temperature=len(measured),
        recent=_period(recent, [day for day in days if day.day >= recent], MIN_DAYS_PER_MONTH),
        weeks=_weeks(days, _week(today)),
        months=_periods(days, lambda day: day.replace(day=1), MIN_DAYS_PER_MONTH)[::-1],
        days=days[: -LISTED_DAYS - 1 : -1],
        split=_split([row for row in rows if row.day >= recent]),
    )


# ----------------------------------------------------------------------
# Une journée
# ----------------------------------------------------------------------
def _day(row: DailyDriving, pool: list[DailyDriving], usual: float | None) -> EcoDay:
    actual = _per_100(row)
    day = EcoDay(
        day=row.day,
        distance_km=round(row.distance_km, 1),
        per_100_km=round(actual, 1),
        temperature_c=row.temperature_c,
    )
    if row.temperature_c is None:
        return day
    similar = _similar(row, pool, EACH_SIDE, DISTANCE_RATIO)
    if not similar:
        return day

    expected = statistics.median(map(_per_100, similar))
    any_distance = _similar(row, pool, EACH_SIDE_ANY_DISTANCE)
    for_temperature = statistics.median(map(_per_100, any_distance))
    heating = 0.0
    known = [r.climate_kwh / r.distance_km for r in similar if r.climate_kwh is not None]
    if row.climate_kwh is not None and len(known) == len(similar):
        heating = (row.climate_kwh / row.distance_km - statistics.median(known)) * 100
    day.expected_per_100_km = round(expected, 2)
    day.score = round(100 * expected / actual)
    # Leur somme est l'écart avec la consommation habituelle.
    day.effects = _effects(
        temperature=for_temperature - usual,
        distance=expected - for_temperature,
        heating=heating,
        driving=actual - expected - heating,
    )
    day.main = _main(day.effects)
    return day


def _similar(
    row: DailyDriving,
    pool: list[DailyDriving],
    each_side: range,
    ratio: float | None = None,
) -> list[DailyDriving]:
    """Les plus proches par la température, moitié plus froides, moitié plus douces."""
    outside = row.temperature_c
    near = sorted(
        (
            other
            for other in pool
            if abs((other.day - row.day).days) > DAYS_APART
            and abs(other.temperature_c - outside) <= TEMPERATURE_SPREAD
            and (ratio is None or 1 / ratio <= other.distance_km / row.distance_km <= ratio)
        ),
        key=lambda other: abs(other.temperature_c - outside),
    )
    colder = [other for other in near if other.temperature_c <= outside]
    warmer = [other for other in near if other.temperature_c > outside]
    count = min(len(colder), len(warmer), each_side[-1])
    return colder[:count] + warmer[:count] if count in each_side else []


# ----------------------------------------------------------------------
# Une période
# ----------------------------------------------------------------------
def _periods(
    days: list[EcoDay], start_of: Callable[[date], date], minimum: int
) -> list[EcoPeriod]:
    groups: dict[date, list[EcoDay]] = defaultdict(list)
    for day in days:
        groups[start_of(day.day)].append(day)
    return [_period(start, group, minimum) for start, group in sorted(groups.items())]


def _weeks(days: list[EcoDay], last: date) -> list[EcoPeriod]:
    """Sans trou : une semaine sans conduite garde sa place dans le graphique."""
    known = {period.start: period for period in _periods(days, _week, MIN_DAYS_PER_WEEK)}
    starts = [last - timedelta(weeks=ago) for ago in range(WEEKS - 1, -1, -1)]
    return [
        known.get(start) or EcoPeriod(start=start, days=0, scored_days=0)
        for start in starts
        if known and start >= min(known)
    ]


def _period(start: date, days: list[EcoDay], minimum: int) -> EcoPeriod:
    """Les longues journées pèsent plus : c'est l'énergie totale qui est comparée."""
    scored = [day for day in days if day.score is not None]
    period = EcoPeriod(start=start, days=len(days), scored_days=len(scored))
    if len(scored) < minimum:
        return period
    distance = sum(day.distance_km for day in scored)

    def mean(value: Callable[[EcoDay], float]) -> float:
        return sum(value(day) * day.distance_km for day in scored) / distance

    actual = mean(lambda day: day.per_100_km)
    period.per_100_km = round(actual, 1)
    period.score = round(100 * mean(lambda day: day.expected_per_100_km) / actual)
    period.temperature_c = round(statistics.fmean(day.temperature_c for day in scored), 1)
    period.effects = _effects(
        **{
            name: mean(lambda day, name=name: getattr(day.effects, name))
            for name in EcoEffects.model_fields
        }
    )
    period.main = _main(period.effects)
    # Le conseil va d'abord à ce qui se change.
    period.advice = _main(period.effects, ("heating", "driving")) or period.main
    return period


def _effects(**values: float) -> EcoEffects:
    return EcoEffects(**{name: round(value, 2) for name, value in values.items()})


def _main(effects: EcoEffects, names: tuple[str, ...] | None = None) -> str | None:
    """La cause qui a coûté le plus, si elle compte vraiment."""
    values = effects.model_dump(include=set(names) if names else None)
    name = max(values, key=values.get)
    return name if values[name] >= NOTABLE else None


def _split(rows: list[DailyDriving]) -> EnergySplit | None:
    """Où va l'énergie. Seulement les journées dont chaque poste est connu."""
    known = [row for row in rows if None not in [getattr(row, post) for post in POSTS]]
    if not known:
        return None
    regenerated = [row.regen_kwh for row in known if row.regen_kwh is not None]
    return EnergySplit(
        days=len(known),
        **{post: round(sum(getattr(row, post) for row in known), 1) for post in POSTS},
        regen_kwh=round(sum(regenerated), 1) if regenerated else None,
    )


def _week(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _per_100(row: DailyDriving) -> float:
    return row.energy_kwh / row.distance_km * 100
