# app/services/reports.py
"""Rapport mensuel : distance, énergie, coût et comparaison avec l'essence."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving
from app.schemas.history import ChargeMonth, MonthlyReport, VehicleConfig
from app.services import history

MONTHS = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def first_of_month(day: date, months_back: int = 0) -> date:
    index = day.year * 12 + day.month - 1 - months_back
    return date(index // 12, index % 12 + 1, 1)


def monthly_reports(
    db: Session, vehicle_id: int, config: VehicleConfig, months: int, today: date
) -> list[MonthlyReport]:
    """Un rapport par mois qui a des données, du plus récent au plus ancien."""
    first = first_of_month(today, months - 1)
    sessions = history.charge_sessions(db, vehicle_id, config, first)
    charges = {item.month: item for item in history.charge_months(sessions)}
    driving: dict[str, list[DailyDriving]] = defaultdict(list)
    for row in history.driving_days(db, vehicle_id, first):
        driving[row.day.strftime("%Y-%m")].append(row)
    current = today.strftime("%Y-%m")
    return [
        _report(month, month < current, driving[month], charges.get(month), config)
        for month in sorted({*charges, *driving}, reverse=True)
        if month <= current
    ]


def _report(
    month: str,
    complete: bool,
    days: list[DailyDriving],
    charge: ChargeMonth | None,
    config: VehicleConfig,
) -> MonthlyReport:
    distance = sum(row.distance_km for row in days)
    cost = charge.cost if charge else 0
    gas_cost = None
    if config.gas_l_per_100_km and config.gas_price and distance:
        gas_cost = round(distance / 100 * config.gas_l_per_100_km * config.gas_price, 2)
    return MonthlyReport(
        month=month,
        complete=complete,
        distance_km=round(distance, 1),
        per_100_km=history.per_100_km(days) if days else None,
        charged_kwh=charge.energy_kwh if charge else 0,
        cost=cost,
        public_sessions=charge.public_sessions if charge else 0,
        public_energy_kwh=charge.public_energy_kwh if charge else 0,
        gas_cost=gas_cost,
        savings=None if gas_cost is None else round(gas_cost - cost, 2),
    )


def summary(report: MonthlyReport) -> str:
    """Texte de l'alerte du premier du mois."""
    name = MONTHS[int(report.month[5:]) - 1].capitalize()
    parts = [
        f"{name} : {_number(report.distance_km)} km, "
        f"{_number(report.charged_kwh)} kWh rechargés, {_money(report.cost)}."
    ]
    if report.savings is not None:
        verb = "Économie" if report.savings >= 0 else "Surcoût"
        parts.append(f"{verb} d'environ {_number(abs(report.savings))} $ sur l'essence.")
    if report.public_sessions:
        plural = "s" if report.public_sessions > 1 else ""
        parts.append(
            f"{report.public_sessions} recharge{plural} publique{plural} à coût inconnu."
        )
    return " ".join(parts)


def _number(value: float) -> str:
    return f"{value:,.0f}".replace(",", "\u202f")


def _money(value: float) -> str:
    return f"{value:.2f} $".replace(".", ",")
