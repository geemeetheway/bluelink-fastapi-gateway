# app/api/v1/routes_history.py
"""Historique, réglages, journal et alertes."""

from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from sqlalchemy import select

from app.api.v1.routes_vehicles import Db, ExistingVehicle
from app.db.models.history import Event, Trip
from app.schemas.history import (
    AgendaRead,
    Arrival,
    Battery12V,
    BatteryHealth,
    ChargeAlert,
    ChargeHistory,
    ConsumptionHistory,
    EcoHistory,
    EventRead,
    MonthlyReport,
    PaceRead,
    PushEndpoint,
    PushSubscriptionCreate,
    StandbyHistory,
    StormPlan,
    Tomorrow,
    TripEstimate,
    TripRead,
    VehicleConfig,
    ZoneExit,
    ZoneState,
)
from app.services import (
    agenda,
    arrival,
    battery_12v,
    battery_health,
    charge_watch,
    eco,
    history,
    notifications,
    reports,
    standby,
    storm,
    tomorrow,
    trip_estimate,
    trips,
    vehicle_settings,
    zones,
)
from app.services import vehicles as vehicle_service
from app.services.sync import find_pace, loop_state

router = APIRouter()

Days = Annotated[int, Query(ge=1, le=730)]


@router.get(
    "/vehicles/{vehicle_id}/history/charges",
    response_model=ChargeHistory,
    summary="Séances de recharge estimées, et totaux par mois",
)
def charges(vehicle: ExistingVehicle, db: Db, days: Days = 90):
    config = vehicle_settings.get_config(db, vehicle.id)
    return history.charge_history(db, vehicle.id, config, days)


@router.get(
    "/vehicles/{vehicle_id}/history/consumption",
    response_model=ConsumptionHistory,
    summary="Consommation par jour et selon la température",
)
def consumption(vehicle: ExistingVehicle, db: Db, days: Days = 90):
    return history.consumption_history(db, vehicle.id, days)


@router.get(
    "/vehicles/{vehicle_id}/history/eco",
    response_model=EcoHistory,
    summary="Score d'écoconduite, et ce qui coûte de l'autonomie",
)
def eco_score(vehicle: ExistingVehicle, db: Db):
    return eco.eco_history(db, vehicle.id)


@router.get(
    "/vehicles/{vehicle_id}/history/battery",
    response_model=BatteryHealth,
    summary="Capacité estimée de la batterie, par mois",
)
def battery(vehicle: ExistingVehicle, db: Db, days: Days = 730):
    config = vehicle_settings.get_config(db, vehicle.id)
    return battery_health.battery_health(db, vehicle.id, config, days)


@router.get(
    "/vehicles/{vehicle_id}/history/standby",
    response_model=StandbyHistory,
    summary="Ce que la batterie perd à l'arrêt",
)
def standby_loss(vehicle: ExistingVehicle, db: Db):
    config = vehicle_settings.get_config(db, vehicle.id)
    return standby.standby_history(db, vehicle.id, config.battery_kwh, datetime.now(UTC))


@router.get(
    "/vehicles/{vehicle_id}/history/battery-12v",
    response_model=Battery12V,
    summary="Batterie 12 V : état, niveau habituel et tendance",
)
def auxiliary_battery(
    vehicle: ExistingVehicle, db: Db, days: Annotated[int, Query(ge=7, le=365)] = 90
):
    rule = vehicle_settings.get_config(db, vehicle.id).watch_12v
    result = battery_12v.analyse(db, vehicle.id, rule.threshold, datetime.now(UTC), days)
    result.paused = rule.enabled and vehicle_settings.is_paused_12v(db, vehicle.id)
    return result


@router.get(
    "/vehicles/{vehicle_id}/reports",
    response_model=list[MonthlyReport],
    summary="Rapports mensuels, du plus récent au plus ancien",
)
def monthly_reports(
    vehicle: ExistingVehicle, db: Db, months: Annotated[int, Query(ge=1, le=36)] = 13
):
    config = vehicle_settings.get_config(db, vehicle.id)
    return reports.monthly_reports(db, vehicle.id, config, months, history.local_today())


@router.get(
    "/vehicles/{vehicle_id}/trips",
    response_model=list[TripRead],
    summary="Trajets, déduits de l'odomètre",
)
def list_trips(vehicle: ExistingVehicle, db: Db, days: Days = 90):
    config = vehicle_settings.get_config(db, vehicle.id)
    return trips.list_trips(db, vehicle.id, config, days)


@router.get(
    "/vehicles/{vehicle_id}/trips/export",
    summary="Trajets en format CSV",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}}},
)
def export_trips(vehicle: ExistingVehicle, db: Db, days: Days = 730):
    config = vehicle_settings.get_config(db, vehicle.id)
    content = trips.to_csv(trips.list_trips(db, vehicle.id, config, days))
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="trajets.csv"'},
    )


@router.delete(
    "/vehicles/{vehicle_id}/trips/{trip_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Effacer un trajet et son lieu d'arrivée",
)
def delete_trip(trip_id: int, vehicle: ExistingVehicle, db: Db):
    trip = db.get(Trip, trip_id)
    if trip is None or trip.vehicle_id != vehicle.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Trajet inconnu.")
    trips.forget_trip(db, trip, vehicle_settings.get_config(db, vehicle.id))


@router.delete(
    "/vehicles/{vehicle_id}/trips",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Effacer tous les trajets et toutes les positions",
)
def delete_all_trips(vehicle: ExistingVehicle, db: Db):
    trips.forget_all(db, vehicle.id, vehicle_settings.get_config(db, vehicle.id))


@router.get(
    "/vehicles/{vehicle_id}/trip-estimate",
    response_model=TripEstimate,
    summary="Estimer si la batterie suffit pour une distance",
)
def estimate_trip(
    vehicle: ExistingVehicle, db: Db, distance_km: Annotated[float, Query(gt=0, le=4000)]
):
    return trip_estimate.estimate(db, vehicle.id, distance_km)


@router.get(
    "/vehicles/{vehicle_id}/tomorrow",
    response_model=Tomorrow,
    summary="La batterie suffit-elle pour demain ?",
)
def predict_tomorrow(
    vehicle: ExistingVehicle,
    db: Db,
    destination: Annotated[
        str | None,
        Query(
            max_length=40,
            description="Une destination enregistrée, aller-retour. « » : comme d'habitude.",
        ),
    ] = None,
):
    config = vehicle_settings.get_config(db, vehicle.id)
    latest = vehicle_service.get_latest_status(db, vehicle.id)
    now = datetime.now(UTC)
    result = tomorrow.predict(db, vehicle.id, config, latest, now, destination)
    result.past = tomorrow.past(db, vehicle.id, result.day)
    return result


@router.get(
    "/vehicles/{vehicle_id}/arrival",
    response_model=Arrival,
    summary="Heure d'arrivée, et message prêt à envoyer",
)
def prepare_arrival(
    vehicle: ExistingVehicle,
    db: Db,
    distance_km: Annotated[float, Query(gt=0, le=2000)],
    duration_minutes: Annotated[int, Query(ge=1, le=1440)],
    leave_in: Annotated[int, Query(ge=0, le=720, description="En minutes.")] = 0,
    place: Annotated[
        str | None, Query(max_length=40, description="Vide : la destination n'est pas dite.")
    ] = None,
    battery: bool = True,
):
    return arrival.prepare(
        db,
        vehicle.id,
        distance_km,
        duration_minutes,
        datetime.now(UTC),
        leave_in=leave_in,
        place=place,
        with_battery=battery,
    )


@router.get(
    "/vehicles/{vehicle_id}/storm",
    response_model=StormPlan | None,
    summary="Mode tempête : le prochain préchauffage part-il plus tôt ?",
)
def storm_plan(vehicle: ExistingVehicle, db: Db):
    config = vehicle_settings.get_config(db, vehicle.id)
    state = vehicle_settings.get_row(db, vehicle.id).state
    told = state.get("storm") or {}
    usual = storm.next_preheat(config.preheat, datetime.now(history.local_zone()))
    if (
        not (config.preheat.enabled and config.storm.enabled)
        or usual is None
        or not told.get("expected")
        or told["usual"] != usual.isoformat()
        or state.get("storm_run") == told["usual"]
    ):
        return None
    return StormPlan(
        day=usual.date(),
        starts_at=storm.early_start(config.storm, usual),
        usual_at=usual,
        snow_cm=told["snow_cm"],
        ice=told["ice_mm"] >= storm.ICE_MM,
        lowest=told["lowest"],
    )


@router.get(
    "/vehicles/{vehicle_id}/agenda",
    response_model=AgendaRead,
    summary="Prochains préchauffages selon l'agenda",
)
def planned_preheats(
    vehicle: ExistingVehicle,
    db: Db,
    refresh: Annotated[bool, Query(description="Relire l'agenda maintenant.")] = False,
):
    now = datetime.now(UTC)
    if not agenda.reader.configured:
        return AgendaRead(
            configured=False, read_at=None, error=None, appointments=0, planned=[]
        )
    age = agenda.JUST_BEFORE / 4 if refresh else agenda.READ_EVERY
    reading = agenda.reader.read(now, age)
    config = vehicle_settings.get_config(db, vehicle.id)
    return AgendaRead(
        configured=True,
        read_at=reading.read_at,
        error=reading.error,
        appointments=len(reading.appointments),
        planned=agenda.plan(reading.appointments, config.agenda, config.preheat, now),
    )


@router.get(
    "/vehicles/{vehicle_id}/charge-alert",
    response_model=ChargeAlert | None,
    summary="Alerte en cours : branchée, mais ne charge pas",
)
def charge_alert(vehicle: ExistingVehicle, db: Db):
    told = vehicle_settings.get_row(db, vehicle.id).state.get("not_charging")
    latest = vehicle_service.get_latest_status(db, vehicle.id)
    if not told or not told["alerted"] or latest is None or latest.is_charging:
        return None
    plug = charge_watch.plugged_at(db, latest)
    if plug is None or plug.isoformat() != told["plug"] or latest.battery_level is None:
        return None
    return ChargeAlert(
        level=latest.battery_level,
        expected_at=datetime.fromisoformat(told["expected"]),
        planned=told["planned"],
        schedule_known=latest.charge_schedule_on is not None,
    )


@router.get(
    "/vehicles/{vehicle_id}/zones",
    response_model=ZoneState,
    summary="Zones surveillées : où est la voiture, et la sortie à signaler",
)
def zone_state(vehicle: ExistingVehicle, db: Db):
    rule = vehicle_settings.get_config(db, vehicle.id).zones
    state = vehicle_settings.get_row(db, vehicle.id).state
    now = datetime.now(UTC)
    inside = state.get("zones_inside") or {}
    told = state.get("zone_exit")
    window = zones.next_window(rule, now.astimezone(history.local_zone()))
    seen = told and rule.acknowledged == datetime.fromisoformat(told["at"])
    return ZoneState(
        inside=[zone.name for zone in rule.places if zones.zone_key(zone) in inside],
        window_start=window and window[0],
        window_end=window and window[1],
        exit=ZoneExit(names=told["names"], at=told["at"]) if told and not seen else None,
        sync_minutes=loop_state.sync_minutes,
    )


@router.get(
    "/vehicles/{vehicle_id}/pace",
    response_model=PaceRead,
    summary="Rythme des lectures automatiques, en ce moment",
)
def reading_pace(vehicle: ExistingVehicle, db: Db):
    now = datetime.now(UTC)
    found = find_pace(db, vehicle.id, loop_state, now)
    until = loop_state.slowed_until.get(vehicle.id)
    return PaceRead(
        state=found.state,
        minutes=found.minutes,
        usual_minutes=loop_state.sync_minutes,
        slowed_until=until if found.state == "slowed" else None,
    )


@router.get(
    "/vehicles/{vehicle_id}/events",
    response_model=list[EventRead],
    summary="Journal des automatisations et des alertes",
)
def events(vehicle: ExistingVehicle, db: Db, limit: Annotated[int, Query(ge=1, le=200)] = 30):
    query = select(Event).where(Event.vehicle_id == vehicle.id)
    return list(db.scalars(query.order_by(Event.at.desc(), Event.id.desc()).limit(limit)))


@router.get(
    "/vehicles/{vehicle_id}/settings",
    response_model=VehicleConfig,
    summary="Lire les réglages",
)
def read_settings(vehicle: ExistingVehicle, db: Db):
    return vehicle_settings.get_config(db, vehicle.id)


@router.put(
    "/vehicles/{vehicle_id}/settings",
    response_model=VehicleConfig,
    summary="Remplacer les réglages",
)
def write_settings(payload: VehicleConfig, vehicle: ExistingVehicle, db: Db):
    return vehicle_settings.save_config(db, vehicle.id, payload)


@router.post(
    "/vehicles/{vehicle_id}/settings/home",
    response_model=VehicleConfig,
    summary="Définir la dernière position connue comme la maison",
)
def set_home(vehicle: ExistingVehicle, db: Db):
    latest = vehicle_service.get_latest_status(db, vehicle.id)
    if latest is None or latest.latitude is None or latest.longitude is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Position de la voiture inconnue.")
    config = vehicle_settings.get_config(db, vehicle.id)
    config.home_latitude, config.home_longitude = latest.latitude, latest.longitude
    return vehicle_settings.save_config(db, vehicle.id, config)


@router.get("/push/key", summary="Clé publique pour s'abonner aux alertes")
def push_key() -> dict[str, str]:
    return {"key": notifications.public_key()}


@router.post(
    "/push/subscriptions",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Abonner cet appareil aux alertes",
)
def subscribe(
    payload: PushSubscriptionCreate, db: Db, user_agent: Annotated[str, Header()] = ""
):
    notifications.subscribe(db, payload, user_agent)


@router.post(
    "/push/subscriptions/remove",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Désabonner un appareil",
)
def unsubscribe(payload: PushEndpoint, db: Db):
    notifications.unsubscribe(db, payload.endpoint)


@router.post("/push/test", summary="Envoyer une alerte d'essai")
def push_test(db: Db) -> dict[str, int]:
    return {"sent": notifications.notify(db, "Bluelink Gateway", "Les alertes fonctionnent.")}
