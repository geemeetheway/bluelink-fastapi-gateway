# app/services/trip_planner.py
"""
Voyage avec recharges : où s'arrêter, combien de temps et à quel prix.

Le plan ne descend jamais sous la réserve, même si la voiture consomme plus que prévu
selon la prudence choisie. Chaque étape retenue est d'abord vérifiée sur la vraie route :
la distance à vol d'oiseau ne sert qu'à choisir les bornes à essayer.
"""

from __future__ import annotations

import math
import threading
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models.history import DailyDriving
from app.schemas import planner as schemas
from app.schemas.history import VehicleConfig
from app.services import (
    charging_stations,
    fast_charge,
    history,
    routing,
    trip_estimate,
    vehicle_settings,
    vehicles,
    weather,
)
from app.services.charging_stations import Offer, Station

# --- Consommation --------------------------------------------------------
# Une journée si longue se passe surtout sur l'autoroute.
LONG_DAY_KM = 150
# Sinon, la moyenne des journées ne dit rien de l'autoroute : jusqu'à 20 % de plus.
HIGHWAY_KMH, HIGHWAY_EXTRA = (80, 100), 0.20
# Aucune journée aussi froide : environ 1,5 % de plus par degré.
COLD_EXTRA = 0.015
# La météo ne prévoit pas plus loin ici.
FORECAST_DAYS = 2

# --- Arrêts --------------------------------------------------------------
MAX_OFF_ROUTE_KM = 8
# Les rues ne vont pas en ligne droite.
WINDING = 1.4
OFF_ROUTE_KMH = 45
# Trouver la borne, brancher, payer, repartir
STOP_MINUTES = 5
# Ce que vaut une heure. Pas pressé : l'argent décide, sans détour absurde.
HOUR_RELAXED, HOUR_HURRIED = 5.0, 30.0
# Un arrêt de plus se mérite, même gratuit.
STOP_WEIGHT = 1.5
# Au-dessus du niveau habituel : permis s'il évite un arrêt ou s'il le faut.
HIGH_LEVEL_WEIGHT = 0.15
# Une seule borne : si elle est prise ou en panne, il faut attendre.
SINGLE_PORT_WEIGHT = 2.0
SAMPLE_KM = 0.5
BUCKET_KM = 15
KEPT_PER_BUCKET = 2
MAX_ROUTES = 12
BACKUP_KM = 15
MAX_SHAPE = 600

_lock = threading.Lock()


class Refused(Exception):
    """Le message est montré à l'utilisateur."""


@dataclass(frozen=True)
class Consumption:
    per_100_km: float
    basis: str
    highway: bool

    def percent(self, km: float, minutes: float, battery_kwh: float) -> float:
        speed = km / minutes * 60 if minutes else 0
        low, high = HIGHWAY_KMH
        fast = min(1.0, max(0.0, (speed - low) / (high - low))) if self.highway else 0
        return km * self.per_100_km * (1 + HIGHWAY_EXTRA * fast) / battery_kwh


@dataclass(frozen=True)
class Hop:
    """Entre deux arrêts. `percent` : ce que la batterie perd."""

    km: float
    minutes: float
    percent: float
    shape: list[tuple[float, float]] = field(default_factory=list)


@dataclass(frozen=True)
class Mark:
    """Un point du trajet direct, et ce qui précède."""

    latitude: float
    longitude: float
    km: float
    minutes: float
    percent: float


@dataclass(frozen=True)
class Node:
    """Départ, arrivée, ou un type de borne à une station."""

    key: str | int
    mark: Mark
    off_km: float = 0
    station: Station | None = None
    offer: Offer | None = None
    session: fast_charge.Session | None = None


@dataclass(frozen=True)
class State:
    """Arrivée à un point avec ce niveau. `score` : argent et temps réunis."""

    node: int
    level: int
    score: float
    before: State | None = None
    left_at: int = 0


@dataclass(frozen=True)
class Needs:
    start: int
    reserve: int
    arrival: int


# ----------------------------------------------------------------------
# Demande
# ----------------------------------------------------------------------
def plan(
    db: Session, vehicle_id: int, request: schemas.TripRequest, now: datetime
) -> schemas.TripPlan:
    config = vehicle_settings.get_config(db, vehicle_id)
    latest = vehicles.get_latest_status(db, vehicle_id)
    origin = _origin(request, latest, config)
    destination = (request.destination.latitude, request.destination.longitude)
    start = request.start_level or (latest.battery_level if latest else None)
    if start is None:
        raise Refused("Le niveau de la batterie n'est pas connu. Choisis-le.")
    reserve = config.reserve_percent
    needs = Needs(start, reserve, max(reserve, request.arrival_level or 0))
    outside = _temperature(config, origin, request.departs_at or now, now)
    consumption = estimate_consumption(
        trip_estimate.driving_days(db, vehicle_id), outside, config.planner.caution_percent
    )
    # Un calcul à la fois : il occupe un processeur quelques secondes.
    with _lock:
        direct = routing.route([origin, destination])
        listing = charging_stations.store.get(now)
        built_at = routing.store.state().built_at
        result = schemas.TripPlan(
            verdict="no_history",
            distance_km=round(direct.legs[0].km, 1),
            minutes=round(direct.legs[0].minutes),
            ferry=direct.ferry,
            start_level=start,
            reserve=reserve,
            wanted_arrival=needs.arrival,
            temperature_c=outside,
            basis=None,
            per_100_km=None,
            caution_percent=config.planner.caution_percent,
            level_without_stop=None,
            level_needed=None,
            stuck_after_km=None,
            cheapest=None,
            balanced=None,
            stations_at=listing.fetched_at,
            map_at=built_at,
            prices_on=fast_charge.TARIFF_ON,
        )
        if consumption is None:
            return result
        search = Search(
            direct.legs[0], origin, destination, consumption, config, outside, listing.stations
        )
        return search.fill(result, needs)


def _origin(request: schemas.TripRequest, latest, config: VehicleConfig):
    if isinstance(request.origin, schemas.Point):
        return request.origin.latitude, request.origin.longitude
    if request.origin == "home":
        found = (config.home_latitude, config.home_longitude)
    else:
        found = (latest.latitude, latest.longitude) if latest else (None, None)
    if None in found:
        where = "de la maison" if request.origin == "home" else "de la voiture"
        raise Refused(f"La position {where} n'est pas connue. Choisis un autre départ.")
    return found


def _temperature(
    config: VehicleConfig, origin: tuple[float, float], departs_at: datetime, now: datetime
) -> float | None:
    """Au départ seulement : la destination n'est envoyée nulle part."""
    if not config.weather_enabled:
        return None
    zone = history.local_zone()
    day, today = departs_at.astimezone(zone).date(), now.astimezone(zone).date()
    if day <= today:
        return weather.current_temperature(*origin)
    if day - today > timedelta(days=FORECAST_DAYS):
        return None
    return weather.mean_on(*origin, day)


# ----------------------------------------------------------------------
# Consommation
# ----------------------------------------------------------------------
def estimate_consumption(
    rows: list[DailyDriving], outside: float | None, caution_percent: int
) -> Consumption | None:
    """Tirée de la conduite réelle. Nulle sans assez de journées."""
    long_days = [row for row in rows if row.distance_km >= LONG_DAY_KM]
    found = trip_estimate.first_usable(
        ("long_trips", trip_estimate.similar_to(long_days, outside)),
        ("temperature", trip_estimate.similar_to(rows, outside)),
        ("average", rows),
    )
    if found is None:
        return None
    basis, group = found
    if basis == "average" and outside is None:
        # Sans température, mieux vaut de longues journées que toutes les journées.
        if usual := trip_estimate.first_usable(("long_trips", long_days)):
            basis, group = usual
    measured = history.per_100_km(group)
    if basis == "average" and outside is not None:
        known = [row.temperature_c for row in group if row.temperature_c is not None]
        if known:
            colder = max(0.0, sum(known) / len(known) - outside)
            measured *= 1 + COLD_EXTRA * colder
    return Consumption(
        measured * (1 + caution_percent / 100), basis, highway=basis != "long_trips"
    )


# ----------------------------------------------------------------------
# Recherche
# ----------------------------------------------------------------------
class Search:
    def __init__(
        self,
        direct: routing.Leg,
        origin: tuple[float, float],
        destination: tuple[float, float],
        consumption: Consumption,
        config: VehicleConfig,
        outside: float | None,
        stations: tuple[Station, ...],
    ) -> None:
        self.consumption = consumption
        self.battery_kwh = config.battery_kwh
        self.top_level = config.planner.top_level
        self.outside = outside
        self.points = {"start": origin, "end": destination}
        self.marks = self._marks(direct)
        last = self.marks[-1]
        allowed = {"ccs", "tesla"} if config.planner.tesla else {"ccs"}
        self.stations = stations
        self.allowed = allowed
        self.nodes = [
            Node("start", self.marks[0]),
            *self._choose(self._nearby(stations)),
            Node("end", last),
        ]
        for node in self.nodes:
            if node.station:
                self.points[node.key] = (node.station.latitude, node.station.longitude)
        # Étapes déjà calculées sur la vraie route
        self.hops: dict[tuple, Hop] = {
            ("start", "end"): Hop(last.km, last.minutes, last.percent, direct.shape)
        }
        self.routes = 0

    def fill(self, result: schemas.TripPlan, needs: Needs) -> schemas.TripPlan:
        total = self.marks[-1]
        result.basis = self.consumption.basis
        result.per_100_km = round(total.percent * self.battery_kwh / total.km, 1)
        full = math.ceil(total.percent + needs.arrival)
        result.level_without_stop = full if full <= 100 else None
        cheapest = self._plan(needs, HOUR_RELAXED)
        balanced = self._plan(needs, HOUR_HURRIED)
        if cheapest or balanced:
            result.verdict = "ok"
            result.cheapest, result.balanced = cheapest or balanced, balanced or cheapest
            return result
        result.verdict = "impossible"
        result.stuck_after_km = round(self._furthest(needs))
        result.level_needed = self._level_needed(needs)
        return result

    # --- Trajet direct ---------------------------------------------------
    def _marks(self, leg: routing.Leg) -> list[Mark]:
        """Un point tous les 500 mètres environ, avec le temps et la batterie dépensés."""
        ends = [(0.0, 0.0, 0.0)]
        for step in leg.steps:
            km, minutes, percent = ends[-1]
            used = self.consumption.percent(step.km, step.minutes, self.battery_kwh)
            ends.append((km + step.km, minutes + step.minutes, percent + used))
        drawn = [0.0]
        for before, after in zip(leg.shape, leg.shape[1:], strict=False):
            drawn.append(drawn[-1] + history.distance_km(*before, *after))
        # Le dessin est un peu plus court que la route.
        scale = ends[-1][0] / drawn[-1] if drawn[-1] else 1
        marks: list[Mark] = []
        index = 0
        for (latitude, longitude), length in zip(leg.shape, drawn, strict=True):
            km = length * scale
            is_last = length == drawn[-1]
            if marks and km - marks[-1].km < SAMPLE_KM and not is_last:
                continue
            while index < len(ends) - 2 and ends[index + 1][0] < km:
                index += 1
            low, high = ends[index], ends[min(index + 1, len(ends) - 1)]
            part = (km - low[0]) / (high[0] - low[0]) if high[0] > low[0] else 0
            part = min(1.0, max(0.0, part))
            marks.append(
                Mark(
                    latitude,
                    longitude,
                    km,
                    low[1] + part * (high[1] - low[1]),
                    low[2] + part * (high[2] - low[2]),
                )
            )
        return marks

    # --- Bornes à essayer --------------------------------------------------
    def _nearby(self, stations: tuple[Station, ...]) -> list[Node]:
        latitudes = [mark.latitude for mark in self.marks]
        longitudes = [mark.longitude for mark in self.marks]
        north = MAX_OFF_ROUTE_KM / 111
        east = north / max(0.2, math.cos(math.radians(max(map(abs, latitudes)))))
        box = (
            min(latitudes) - north,
            max(latitudes) + north,
            min(longitudes) - east,
            max(longitudes) + east,
        )
        found = []
        for station in stations:
            if not (
                box[0] <= station.latitude <= box[1] and box[2] <= station.longitude <= box[3]
            ):
                continue
            mark, distance = self._closest(station)
            if distance <= MAX_OFF_ROUTE_KM:
                found += [
                    Node(
                        station.id,
                        mark,
                        distance * WINDING,
                        station,
                        offer,
                        fast_charge.session(
                            offer.plug,
                            offer.power_kw,
                            station.network,
                            station.pricing,
                            self.battery_kwh,
                            self.outside,
                        ),
                    )
                    for offer in station.offers
                    if offer.plug in self.allowed
                ]
        return found

    def _closest(self, station: Station) -> tuple[Mark, float]:
        narrow = math.cos(math.radians(station.latitude))

        def gap(mark: Mark) -> float:
            # Assez juste sur quelques kilomètres, et beaucoup plus rapide
            return math.hypot(
                mark.latitude - station.latitude, (mark.longitude - station.longitude) * narrow
            )

        mark = min(self.marks, key=gap)
        return mark, gap(mark) * 111.2

    def _choose(self, nodes: list[Node]) -> list[Node]:
        """Les meilleures de chaque bout de route, pressé ou non. Les autres ralentiraient."""
        buckets: dict[int, list[Node]] = defaultdict(list)
        for node in nodes:
            buckets[int(node.mark.km // BUCKET_KM)].append(node)
        kept = {}
        for bucket in buckets.values():
            for hour in (HOUR_RELAXED, HOUR_HURRIED):
                bucket.sort(key=lambda node, hour=hour: self._merit(node, hour))
                for node in bucket[:KEPT_PER_BUCKET]:
                    kept[node.key, node.offer] = node
        return sorted(kept.values(), key=lambda node: (node.mark.km, str(node.key)))

    def _merit(self, node: Node, hour: float) -> float:
        usual = node.session.between(20, 70)
        around = 2 * node.off_km
        return (
            usual.weight
            + hour * (usual.minutes + around / OFF_ROUTE_KMH * 60) / 60
            + self._single(node)
        )

    @staticmethod
    def _single(node: Node) -> float:
        return SINGLE_PORT_WEIGHT if node.offer.ports < 2 else 0

    # --- Étapes ----------------------------------------------------------
    def _hop(self, first: Node, last: Node) -> Hop:
        if known := self.hops.get((first.key, last.key)):
            return known
        around = first.off_km + last.off_km
        minutes = around / OFF_ROUTE_KMH * 60
        return Hop(
            last.mark.km - first.mark.km + around,
            last.mark.minutes - first.mark.minutes + minutes,
            last.mark.percent
            - first.mark.percent
            + self.consumption.percent(around, minutes, self.battery_kwh),
        )

    def _verify(self, keys: list) -> None:
        """Mesure sur la vraie route les étapes de ce trajet."""
        self.routes += 1
        found = routing.route([self.points[key] for key in keys])
        for pair, leg in zip(zip(keys, keys[1:], strict=False), found.legs, strict=True):
            self.hops[pair] = Hop(
                leg.km,
                leg.minutes,
                sum(
                    self.consumption.percent(step.km, step.minutes, self.battery_kwh)
                    for step in leg.steps
                ),
                leg.shape,
            )

    # --- Meilleur plan -----------------------------------------------------
    def _plan(self, needs: Needs, hour: float) -> schemas.Plan | None:
        while best := self._best(needs, hour):
            path = _path(best)
            keys = [self.nodes[state.node].key for state in path]
            if all(pair in self.hops for pair in zip(keys, keys[1:], strict=False)):
                return self._describe(path)
            if self.routes >= MAX_ROUTES:
                # Trop d'essais : seulement les étapes déjà vérifiées.
                known = self._best(needs, hour, verified_only=True)
                return self._describe(_path(known)) if known else None
            self._verify(keys)
        return None

    def _states(
        self, needs: Needs, hour: float, verified_only: bool = False
    ) -> list[list[State]]:
        """
        De point en point vers l'arrivée. À une borne, on recharge juste assez pour la
        suivante, ou davantage : la meilleure suite l'emporte.
        """
        nodes = self.nodes
        end = len(nodes) - 1
        reached: list[list[State]] = [[] for _ in nodes]
        reached[0] = [State(0, needs.start, 0.0)]
        for i, node in enumerate(nodes[:-1]):
            reached[i] = states = _useful(reached[i])
            if not states:
                continue
            highest = needs.start if i == 0 else 100
            for j in range(i + 1, end + 1):
                following = nodes[j]
                if following.key == node.key:
                    continue
                if verified_only and (node.key, following.key) not in self.hops:
                    continue
                hop = self._hop(node, following)
                floor = needs.arrival if j == end else needs.reserve
                need = math.ceil(floor + hop.percent - 1e-9)
                if need > highest:
                    continue
                score = hour * hop.minutes / 60
                if following.station:
                    score += STOP_WEIGHT + self._single(following) + hour * STOP_MINUTES / 60
                for state in states:
                    for leave in self._leaves(state.level, need, i == 0):
                        spent = 0.0
                        if leave > state.level:
                            charge = node.session.between(state.level, leave)
                            spent = charge.weight + hour * charge.minutes / 60
                            spent += HIGH_LEVEL_WEIGHT * max(0, leave - self.top_level)
                        level = math.floor(leave - hop.percent + 1e-9)
                        reached[j].append(
                            State(j, level, state.score + score + spent, state, leave)
                        )
        return reached

    def _leaves(self, level: int, need: int, at_start: bool) -> set[int]:
        """Niveaux auxquels repartir. Un arrêt sans recharge ne sert à rien."""
        if at_start:
            return {level} if level >= need else set()
        more = {leave for leave in (60, 70, self.top_level) if leave > max(level, need)}
        return more | ({need} if need > level else set())

    def _best(self, needs: Needs, hour: float, verified_only: bool = False) -> State | None:
        arrivals = self._states(needs, hour, verified_only)[-1]
        return min(arrivals, key=lambda state: state.score, default=None)

    def _furthest(self, needs: Needs) -> float:
        """Jusqu'où on se rend, réserve comprise, en rechargeant partout à 100 %."""
        nodes = self.nodes
        furthest = 0.0
        for node, states in zip(nodes, self._states(needs, HOUR_HURRIED), strict=True):
            for state in states[:1]:
                level = needs.start if node.key == "start" else 100
                usable = max(level, state.level) - needs.reserve + node.mark.percent
                reach = max(
                    (mark.km for mark in self.marks if mark.percent <= usable), default=0
                )
                furthest = max(furthest, reach)
        return furthest

    def _level_needed(self, needs: Needs) -> int | None:
        """Le plus petit niveau de départ qui suffirait. Nul : même 100 % ne suffit pas."""

        def works(level: int) -> bool:
            changed = Needs(level, needs.reserve, needs.arrival)
            return self._plan(changed, HOUR_HURRIED) is not None

        low, high = needs.start, 100
        if low >= high or not works(high):
            return None
        while high - low > 1:
            middle = (low + high) // 2
            low, high = (low, middle) if works(middle) else (middle, high)
        return high

    # --- Résultat ----------------------------------------------------------
    def _describe(self, path: list[State]) -> schemas.Plan:
        km = minutes = charging = cost = 0.0
        unknown = 0
        stops, shape = [], []
        for before, state in zip(path, path[1:], strict=False):
            node, here = self.nodes[state.node], self.nodes[before.node]
            if here.station:
                charge = here.session.between(before.level, state.left_at)
                stops.append(
                    self._stop(here, before.level, state.left_at, charge, km, minutes)
                )
                minutes += STOP_MINUTES + charge.minutes
                charging += charge.minutes
                cost += charge.cost or 0
                unknown += charge.cost is None
            hop = self.hops[here.key, node.key]
            km += hop.km
            minutes += hop.minutes
            shape += hop.shape
        every = max(1, math.ceil(len(shape) / MAX_SHAPE))
        return schemas.Plan(
            distance_km=round(km, 1),
            minutes=round(minutes),
            charging_minutes=round(charging),
            cost=round(cost, 2),
            unknown_costs=unknown,
            arrival_level=path[-1].level,
            stops=stops,
            shape=[*shape[:-1:every], *shape[-1:]],
        )

    def _stop(
        self,
        node: Node,
        arrival: int,
        departure: int,
        charge: fast_charge.Charge,
        km: float,
        minutes: float,
    ) -> schemas.Stop:
        station, offer = node.station, node.offer
        return schemas.Stop(
            name=station.name,
            address=station.address,
            latitude=station.latitude,
            longitude=station.longitude,
            network=station.network,
            plug=offer.plug,
            power_kw=offer.power_kw,
            ports=offer.ports,
            hours=station.hours,
            confirmed_on=station.confirmed_on,
            km=round(km, 1),
            after_minutes=round(minutes),
            arrival_level=arrival,
            departure_level=departure,
            minutes=round(charge.minutes),
            kwh=round(charge.kwh, 1),
            cost=charge.cost,
            pricing=station.pricing,
            backup=self._backup(station),
        )

    def _backup(self, station: Station) -> schemas.Backup | None:
        others = [
            (
                history.distance_km(
                    station.latitude, station.longitude, other.latitude, other.longitude
                ),
                other,
            )
            for other in self.stations
            if other.id != station.id
            and abs(other.latitude - station.latitude) < BACKUP_KM / 100
            and any(offer.plug in self.allowed for offer in other.offers)
        ]
        distance, other = min(others, key=lambda item: item[0], default=(math.inf, None))
        if distance > BACKUP_KM:
            return None
        return schemas.Backup(
            name=other.name,
            network=other.network,
            latitude=other.latitude,
            longitude=other.longitude,
            km=round(distance, 1),
        )


def _useful(states: list[State]) -> list[State]:
    """Retire ceux qui ont moins de batterie et un moins bon score qu'un autre."""
    kept: list[State] = []
    for state in sorted(states, key=lambda state: (-state.level, state.score)):
        if not kept or state.score < kept[-1].score:
            kept.append(state)
    return kept


def _path(state: State | None) -> list[State]:
    path = []
    while state:
        path.append(state)
        state = state.before
    return path[::-1]
