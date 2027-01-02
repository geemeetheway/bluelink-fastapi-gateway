# app/schemas/planner.py
from datetime import date
from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints

from app.schemas.vehicle import UtcDatetime


class Point(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class Place(Point):
    name: str


class PlaceSearch(BaseModel):
    """Dans le corps de la demande : le texte cherché ne va pas dans les journaux."""

    text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)
    ]


class MapRead(BaseModel):
    """
    `stage` : `download`, `build` ou `pack` pendant la préparation. L'ancienne carte sert
    jusqu'à la fin.
    """

    name: str
    built_at: UtcDatetime | None = Field(description="Nul : aucune carte, rien ne se calcule.")
    stage: Literal["download", "build", "pack"] | None
    percent: int | None = Field(description="Du téléchargement seulement.")
    error: str | None


class StationsRead(BaseModel):
    configured: bool = Field(description="La clé STATIONS_API_KEY est définie.")
    fetched_at: UtcDatetime | None
    count: int


class PlannerRead(BaseModel):
    map: MapRead
    stations: StationsRead
    search: bool = Field(description="Recherche d'un endroit par son nom.")


class TripRequest(BaseModel):
    origin: Literal["car", "home"] | Point
    destination: Point
    start_level: int | None = Field(None, ge=1, le=100, description="Nul : niveau actuel.")
    arrival_level: int | None = Field(
        None, ge=0, le=90, description="Voulu à l'arrivée. Nul : la réserve habituelle."
    )
    departs_at: AwareDatetime | None = Field(None, description="Nul : maintenant.")


class Backup(Point):
    name: str
    network: str | None
    km: float = Field(description="À vol d'oiseau, depuis l'arrêt.")


class Stop(Point):
    name: str
    address: str
    network: str | None
    plug: Literal["ccs", "tesla"]
    power_kw: float | None = Field(description="Nul : inconnue, calculée comme 50 kW.")
    ports: int
    hours: str | None
    confirmed_on: date | None
    km: float = Field(description="Depuis le départ.")
    after_minutes: int = Field(description="Arrivée à la borne, après le départ.")
    arrival_level: int
    departure_level: int
    minutes: int = Field(description="Recharge, sans le temps de s'installer.")
    kwh: float
    cost: float | None = Field(description="Taxes comprises. Nul : prix inconnu.")
    pricing: str | None = Field(description="Prix affiché par la base, tel quel.")
    backup: Backup | None = Field(description="Une autre borne proche, si elle est prise.")


class Plan(BaseModel):
    distance_km: float
    minutes: int = Field(description="Route, arrêts et recharges.")
    charging_minutes: int
    cost: float = Field(description="Des arrêts dont le prix est connu.")
    unknown_costs: int = Field(description="Nombre d'arrêts à prix inconnu.")
    arrival_level: int
    stops: list[Stop]
    shape: list[tuple[float, float]]


class TripPlan(BaseModel):
    """
    `verdict` : `ok`; `impossible`, rien ne tient au-dessus de la réserve; `no_history`,
    pas assez de conduite pour estimer.
    """

    verdict: Literal["ok", "impossible", "no_history"]
    distance_km: float = Field(description="Sans arrêt.")
    minutes: int
    ferry: bool = Field(description="Un traversier : son attente n'est pas comptée.")
    start_level: int
    reserve: int
    wanted_arrival: int
    temperature_c: float | None
    basis: Literal["long_trips", "temperature", "average"] | None
    per_100_km: float | None = Field(description="Avec l'autoroute, le froid et la prudence.")
    caution_percent: int
    level_without_stop: int | None = Field(description="Niveau de départ pour ne pas arrêter.")
    level_needed: int | None = Field(description="Si c'est impossible : niveau qui suffirait.")
    stuck_after_km: float | None = Field(description="Si c'est impossible : le plus loin.")
    cheapest: Plan | None = Field(description="Pas pressé : le moins cher.")
    balanced: Plan | None = Field(description="Pressé : le meilleur rapport coût-temps.")
    stations_at: UtcDatetime
    map_at: UtcDatetime
    prices_on: date
