# app/services/fast_charge.py
"""
Durée et prix d'une recharge rapide, pour une Ioniq 5 à batterie de 77,4 kWh.

La puissance baisse quand la batterie se remplit : une recharge se calcule donc un pour
cent à la fois. Repères de Hyundai, de 10 à 80 % : 18 minutes à 350 kW, 25 à 150 kW et
73 à 50 kW.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from itertools import pairwise

# Puissance mesurée à une borne de 350 kW, selon le niveau :
# https://evkx.net/models/hyundai/ioniq_5/ioniq_5_long_range_awd_gen1/chargingcurve/
CURVE = (
    (0, 205),
    (10, 221),
    (40, 232),
    (50, 186),
    (70, 184),
    (80, 158),
    (85, 122),
    (90, 63),
    (95, 40),
    (100, 12),
)
CURVE_BATTERY_KWH = 77.4
# Ce que la batterie reçoit, pour retrouver les durées de Hyundai
RECEIVED = 0.9
# La borne facture aussi ce qui se perd entre elle et la batterie.
BILLED = 1.05
# Borne dont la puissance n'est pas donnée : la plus courante des anciennes
UNKNOWN_POWER_KW = 50
# Un Superchargeur de Tesla V3 fonctionne à 400 V : essais autour de 126 à 135 kW.
# https://insideevs.com/news/747623/2025-ioniq-5-tesla-supercharger/
TESLA_LIMIT_KW = 120
# Batterie froide : trois essais entre -5 et 0 °C ont pris 30 minutes, à 150 comme à 350 kW.
# https://insideevs.com/news/578869/hyundai-ioniq-5-charging-analysis/
COLD_C, COLD_LIMIT_KW = 5, 108
# Plus froid encore, aucune mesure : prudence.
VERY_COLD_C, VERY_COLD_LIMIT_KW = -10, 75

# Grille du Circuit électrique, taxes comprises. Indexée au début de chaque année.
# https://www.lecircuitelectrique.com/tarifs
TARIFF_ON = date(2027, 1, 2)
# Par puissance de borne : (jusqu'à tant de kW, $/h, $/h après 90 %), puis les paliers
# (jusqu'à tant de kW, $/kWh).
_ALWAYS = float("inf")
TARIFFS = (
    (50, (10, 8.14, 8.14), ((_ALWAYS, 0.38),)),
    (100, (20, 13.80, 27.59), ((_ALWAYS, 0.38),)),
    (120, (20, 17.00, 34.00), ((50, 0.49), (_ALWAYS, 0.44))),
    (
        _ALWAYS,
        (20, 19.22, 38.46),
        ((50, 0.55), (90, 0.44), (180, 0.55), (_ALWAYS, 0.62)),
    ),
)
SLOW_AFTER = 90
# Pour comparer seulement, quand le prix n'est pas connu. Jamais montré comme un prix.
ASSUMED_PER_KWH = 0.65


@dataclass(frozen=True)
class Charge:
    minutes: float
    kwh: float
    # Nul : prix inconnu
    cost: float | None
    # Pour comparer les arrêts entre eux, prix inconnus compris
    weight: float


@dataclass(frozen=True)
class Session:
    """Une recharge possible à une borne. `totals[n]` : depuis 0 jusqu'à n %."""

    totals: tuple[tuple[float, float, float], ...]
    priced: bool

    def between(self, start: int, end: int) -> Charge:
        first, last = self.totals[start], self.totals[end]
        minutes, kwh, dollars = (b - a for a, b in zip(first, last, strict=True))
        cost = round(dollars, 2) if self.priced else None
        return Charge(minutes, kwh, cost, dollars)


def limit(plug: str, power_kw: float | None, outside: float | None) -> float:
    """Ce que la borne et la voiture peuvent faire de mieux, avant la courbe."""
    found = power_kw or UNKNOWN_POWER_KW
    if plug == "tesla":
        found = min(found, TESLA_LIMIT_KW)
    found *= RECEIVED
    if outside is not None and outside <= VERY_COLD_C:
        return min(found, VERY_COLD_LIMIT_KW)
    if outside is not None and outside <= COLD_C:
        return min(found, COLD_LIMIT_KW)
    return found


@lru_cache(maxsize=500)
def session(
    plug: str,
    power_kw: float | None,
    network: str | None,
    pricing: str | None,
    battery_kwh: float,
    outside: float | None,
) -> Session:
    cap = limit(plug, power_kw, outside)
    step = battery_kwh / 100
    free = is_free(pricing)
    circuit = is_circuit_electrique(network) and power_kw is not None
    minutes = kwh = dollars = 0.0
    totals = [(minutes, kwh, dollars)]
    for level in range(100):
        power = min(cap, _accepted(level + 0.5, battery_kwh))
        hours = step / power
        minutes += hours * 60
        billed = step * BILLED
        kwh += billed
        if circuit and not free:
            dollars += circuit_price(power_kw, power, billed, hours, level >= SLOW_AFTER)
        elif not free:
            dollars += billed * ASSUMED_PER_KWH
        totals.append((minutes, kwh, dollars))
    return Session(tuple(totals), priced=free or circuit)


def _accepted(level: float, battery_kwh: float) -> float:
    """Une autre batterie suit la même courbe, en proportion de sa taille."""
    for (low, first), (high, last) in pairwise(CURVE):
        if level <= high:
            power = first + (last - first) * (level - low) / (high - low)
            return power * RECEIVED * battery_kwh / CURVE_BATTERY_KWH
    return CURVE[-1][1] * RECEIVED


def circuit_price(
    station_kw: float, power: float, kwh: float, hours: float, slow: bool
) -> float:
    """À l'heure quand la recharge est lente, au kilowattheure sinon."""
    _, (slowest, hourly, hourly_slow), steps = next(
        tariff for tariff in TARIFFS if station_kw < tariff[0]
    )
    if power <= slowest:
        return hours * (hourly_slow if slow else hourly)
    return kwh * next(price for up_to, price in steps if power <= up_to)


def is_circuit_electrique(network: str | None) -> bool:
    plain = unicodedata.normalize("NFKD", network or "").encode("ascii", "ignore").decode()
    return plain.lower().strip() in ("circuit electrique", "le circuit electrique")


def is_free(pricing: str | None) -> bool:
    return (pricing or "").strip().strip(".").lower() in ("free", "gratuit", "gratuite")
