# app/services/tomorrow.py
"""
Le soir, la batterie suffit-elle pour la journée du lendemain ?

Tout vient de la voiture elle-même : ce qu'elle roule ce jour-là de la semaine, ce qu'elle
consomme à cette température, ce qu'elle perd la nuit. Chaque prédiction est gardée, puis
comparée à ce qui s'est vraiment passé, pour corriger les suivantes.
"""

from __future__ import annotations

import math
import statistics
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving, Prediction
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import PastPrediction, Tomorrow, VehicleConfig
from app.services import charge_plan, history, standby, trip_estimate, weather
from app.services.operations import utcnow

# Avant cette heure, « demain » est encore la journée qui commence.
NEW_DAY_HOUR = 4
WEEKS = 12
MIN_SAME_WEEKDAY = 4
MIN_SIMILAR_DAYS = 5
# La distance prévue suffit quatre fois sur cinq : la médiane serait trop courte une fois
# sur deux.
COVERED = 0.8
RECENT = timedelta(days=30)
COMPARED = 14
MIN_COMPARED = 5
# Une correction plus forte cacherait une erreur ailleurs.
CORRECTION = (0.85, 1.2)
LISTED = 7


def target_day(local: datetime) -> date:
    return (local - timedelta(hours=NEW_DAY_HOUR)).date() + timedelta(days=1)


def predict(
    db: Session,
    vehicle_id: int,
    config: VehicleConfig,
    latest: VehicleStatus | None,
    now: datetime,
    destination: str | None = None,
) -> Tomorrow:
    """`destination` : « » pour comme d'habitude, nul pour le choix déjà enregistré."""
    local = now.astimezone(history.local_zone())
    day = target_day(local)
    result = Tomorrow(day=day, reserve_percent=config.reserve_percent)
    if latest is None or latest.battery_level is None:
        result.missing = "level"
        return result
    result.level, result.read_at = latest.battery_level, latest.timestamp
    result.plugged = bool(latest.is_plugged)

    rows = _rows(db, vehicle_id, day)
    _set_distance(result, rows, config, day, destination)
    if result.distance_km is None:
        result.missing = "distance"
        return result

    place = history.last_place(latest, config)
    if config.weather_enabled and place:
        result.temperature_c = weather.mean_on(*place, day)
    if not _set_consumption(result, rows, day):
        result.missing = "consumption"
        return result
    result.correction = _correction(_compared(db, vehicle_id, day, rows))

    departure = datetime.combine(day, config.off_peak.departure, local.tzinfo)
    hours = max(0.0, (departure - local) / timedelta(hours=1))
    stays = standby.load(db, vehicle_id, now)
    rate = standby.normal_rate(stays, result.temperature_c)
    loss = (standby.ASSUMED if rate is None else rate) * hours / 24
    result.night_loss = round(loss, 1)
    _judge(result, config, loss, hours, latest.charge_limit_ac or 100)
    return result


def _judge(
    result: Tomorrow, config: VehicleConfig, loss: float, hours: float, limit: int
) -> None:
    result.energy_kwh = round(
        result.distance_km * result.per_100_km * result.correction / 100, 1
    )
    used = result.energy_kwh / config.battery_kwh * 100
    gain = (
        hours
        * config.off_peak.charger_kw
        * history.CHARGE_EFFICIENCY
        / charge_plan.TIME_MARGIN
        / config.battery_kwh
        * 100
    )

    def charged(up_to: int) -> float:
        return max(result.level, min(up_to, result.level + gain))

    morning = charged(limit) if result.plugged else max(0.0, result.level - loss)
    needed = used + config.reserve_percent
    result.morning_level = round(morning)
    result.return_level = round(morning - used)
    if morning - needed >= trip_estimate.TIGHT_MARGIN:
        result.verdict = "enough"
    elif morning >= needed:
        result.verdict = "tight"
    elif charged(limit) >= needed:
        result.verdict = "plug"
    elif charged(100) >= needed:
        result.verdict = "raise"
        result.charge_to = min(100, math.ceil(needed / 5) * 5)
    else:
        result.verdict = "short"


# ----------------------------------------------------------------------
# Distance et consommation
# ----------------------------------------------------------------------
def _rows(db: Session, vehicle_id: int, day: date) -> list[DailyDriving]:
    return list(
        db.scalars(
            select(DailyDriving)
            .where(
                DailyDriving.vehicle_id == vehicle_id,
                DailyDriving.day < day,
                DailyDriving.day >= day - timedelta(days=trip_estimate.HISTORY_DAYS),
            )
            .order_by(DailyDriving.day)
        )
    )


def _set_distance(
    result: Tomorrow,
    rows: list[DailyDriving],
    config: VehicleConfig,
    day: date,
    destination: str | None,
) -> None:
    chosen = config.tomorrow
    if destination is None and chosen is not None and chosen.day == day:
        destination = chosen.destination
    found = next((d for d in config.destinations if d.name == destination), None)
    if found is not None:
        result.distance_km = found.distance_km * 2
        result.distance_basis, result.destination = "destination", found.name
        return

    driven = {row.day: row.distance_km for row in rows}
    # Aujourd'hui n'est pas fini : sa distance tromperait.
    first, last = min(driven, default=day), day - timedelta(days=2)
    days = [last - timedelta(days=i) for i in range((last - first).days + 1)]
    days = [d for d in days if d >= day - timedelta(weeks=WEEKS)]
    weekend = day.weekday() >= 5
    for basis, group, needed in (
        ("weekday", [d for d in days if d.weekday() == day.weekday()], MIN_SAME_WEEKDAY),
        (
            "weekend" if weekend else "workdays",
            [d for d in days if (d.weekday() >= 5) == weekend],
            MIN_SIMILAR_DAYS,
        ),
    ):
        if len(group) >= needed:
            # Une journée sans rien de Hyundai est une journée sans conduite.
            distances = sorted(driven.get(d, 0) for d in group)
            result.distance_km = distances[math.ceil(COVERED * len(distances)) - 1]
            result.distance_basis, result.days_known = basis, len(group)
            return


def _set_consumption(result: Tomorrow, rows: list[DailyDriving], day: date) -> bool:
    typical = [
        row
        for row in rows
        if row.distance_km >= history.MIN_DISTANCE_KM and row.energy_kwh > 0
    ]
    found = trip_estimate.first_usable(
        ("temperature", trip_estimate.similar_to(typical, result.temperature_c)),
        # Sans température, le dernier mois ressemble plus à demain que l'année entière.
        ("recent", [row for row in typical if row.day >= day - RECENT]),
        ("average", typical),
    )
    if found is None:
        return False
    result.basis, group = found
    result.per_100_km = history.per_100_km(group)
    return True


# ----------------------------------------------------------------------
# Comparaison avec ce qui s'est passé
# ----------------------------------------------------------------------
def save(db: Session, vehicle_id: int, result: Tomorrow) -> None:
    """Une par journée : la dernière remplace les autres."""
    if result.verdict is None:
        return
    row = db.scalars(
        select(Prediction).where(
            Prediction.vehicle_id == vehicle_id, Prediction.day == result.day
        )
    ).first()
    if row is None:
        row = Prediction(vehicle_id=vehicle_id, day=result.day)
        db.add(row)
    row.made_at = utcnow()
    for name in ("distance_km", "energy_kwh", "per_100_km", "morning_level", "return_level"):
        setattr(row, name, getattr(result, name))
    db.commit()


def past(db: Session, vehicle_id: int, day: date) -> list[PastPrediction]:
    """Les dernières journées finies, de la plus récente à la plus ancienne."""
    rows = {row.day: row for row in _rows(db, vehicle_id, day)}
    return [
        PastPrediction(
            day=prediction.day,
            distance_km=round(prediction.distance_km),
            energy_kwh=prediction.energy_kwh,
            actual_distance_km=round(driven.distance_km) if driven else 0,
            actual_energy_kwh=round(driven.energy_kwh, 1) if driven else 0,
        )
        for prediction in _predictions(db, vehicle_id, day)[:LISTED]
        for driven in (rows.get(prediction.day),)
    ]


def _predictions(db: Session, vehicle_id: int, day: date) -> list[Prediction]:
    return list(
        db.scalars(
            select(Prediction)
            .where(
                Prediction.vehicle_id == vehicle_id,
                # La journée en cours n'est pas finie.
                Prediction.day < day - timedelta(days=1),
            )
            .order_by(Prediction.day.desc())
            .limit(4 * COMPARED)
        )
    )


def _compared(
    db: Session, vehicle_id: int, day: date, rows: list[DailyDriving]
) -> list[float]:
    """Consommation réelle divisée par la consommation prévue, sans la correction."""
    driven = {row.day: row for row in rows if row.distance_km >= history.MIN_DISTANCE_KM}
    return [
        driven[p.day].energy_kwh / driven[p.day].distance_km * 100 / p.per_100_km
        for p in _predictions(db, vehicle_id, day)
        if p.day in driven and driven[p.day].energy_kwh > 0
    ][:COMPARED]


def _correction(ratios: list[float]) -> float:
    if len(ratios) < MIN_COMPARED:
        return 1.0
    low, high = CORRECTION
    return round(min(high, max(low, statistics.median(ratios))), 2)


# ----------------------------------------------------------------------
# Message du soir
# ----------------------------------------------------------------------
WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def sentence(result: Tomorrow) -> str:
    """Ce qui va avec le verdict, en une ou deux phrases."""
    if round(result.distance_km) == 0:
        return f"Ça suffit pour demain : d'habitude, tu roules peu le {_weekday(result)}."
    trip = f"environ {result.distance_km:.0f} km"
    if result.temperature_c is not None:
        trip += f" à {round(result.temperature_c)} °C".replace("-", "−")
    back = (
        f"elle reviendrait avec environ {result.return_level} %"
        if result.return_level >= 0
        else f"il manquerait environ {-result.return_level} %"
    )
    now = f"la batterie est à {result.level} %"
    match result.verdict:
        case "enough":
            return f"Ça suffit pour demain : {trip}, et {back}."
        case "tight" if result.plugged:
            return f"C'est juste pour demain : {trip}, et {back}."
        case "tight":
            return f"Branche ton auto si tu peux : {now}. Demain, {trip} : {back}."
        case "plug":
            return f"Branche ton auto : {now}. Demain, {trip} : {back}."
        case "raise":
            what = "Monte" if result.plugged else "Branche ton auto et monte"
            return (
                f"{what} la limite de recharge à {result.charge_to} % : {now}. Demain, {trip}."
            )
    return f"Prévois une recharge en route demain : {trip}, trop pour la charge de cette nuit."


def _weekday(result: Tomorrow) -> str:
    return WEEKDAYS[result.day.weekday()]
