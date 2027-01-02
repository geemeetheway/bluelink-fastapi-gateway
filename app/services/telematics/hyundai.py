# app/services/telematics/hyundai.py
"""
Hyundai Bluelink au Canada, par la bibliothèque hyundai_kia_connect_api.

Cette bibliothèque est communautaire, sans lien officiel avec Hyundai : si
Hyundai change son API, il faut généralement la mettre à jour.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import requests
from hyundai_kia_connect_api import (
    ClimateRequestOptions,
    ScheduleChargingClimateRequestOptions,
    VehicleManager,
)
from hyundai_kia_connect_api import exceptions as lib
from hyundai_kia_connect_api.const import ORDER_STATUS, OTP_NOTIFY_TYPE
from hyundai_kia_connect_api.Token import Token

from app.core.config import Settings
from app.services.telematics.base import (
    OPENINGS,
    CarUnreachable,
    CodeMethod,
    Command,
    CommandState,
    Connection,
    DailyStats,
    InvalidRequest,
    LoginRequired,
    NotConfigured,
    RateLimited,
    RemoteVehicle,
    Snapshot,
    TelematicsError,
    TelematicsProvider,
)

logger = logging.getLogger(__name__)

REGION_CANADA = 2
BRAND_HYUNDAI = 2
KM_PER_MILE = 1.609344

# Déjà dans .env : inutile d'en garder une deuxième copie sur le disque.
_SECRETS_NOT_STORED = ("password", "pin")


@contextmanager
def _translate_errors(*, command: bool = False) -> Iterator[None]:
    """Convertit les erreurs de la bibliothèque en erreurs de notre domaine."""
    try:
        yield
    except lib.AuthenticationOTPRequired as exc:
        raise LoginRequired("Hyundai demande un nouveau code de vérification.") from exc
    except (
        lib.AuthenticationInvalidCredentialsError,
        lib.AuthenticationBlockedError,
    ) as exc:
        # La session vient d'être validée : pour une commande, c'est le NIP qui
        # est refusé. Ne pas insister, Hyundai le verrouille après quelques essais.
        if command:
            raise InvalidRequest(f"Hyundai a refusé le NIP : {exc}") from exc
        raise LoginRequired(f"Hyundai a refusé la connexion : {exc}") from exc
    except lib.AuthenticationError as exc:
        raise LoginRequired(f"Hyundai a refusé la connexion : {exc}") from exc
    except lib.RateLimitingError as exc:
        raise RateLimited("Trop de requêtes chez Hyundai. Réessayer plus tard.") from exc
    except lib.DuplicateRequestError as exc:
        raise RateLimited("Une autre commande est déjà en cours.") from exc
    except lib.UnsupportedControlError as exc:
        raise InvalidRequest("Commande non prise en charge par ce véhicule.") from exc
    except lib.RequestTimeoutError as exc:
        if command:
            raise CarUnreachable(
                "Aucune réponse. La commande a peut-être été exécutée : "
                "vérifier l'état de la voiture avant de recommencer."
            ) from exc
        raise CarUnreachable("La voiture ne répond pas.") from exc
    except lib.HyundaiKiaException as exc:
        raise TelematicsError(f"Erreur de Hyundai : {exc}") from exc
    except requests.RequestException as exc:
        # Pas de détail : l'erreur peut contenir l'adresse et les en-têtes.
        raise TelematicsError("Les serveurs de Hyundai sont injoignables.") from exc
    except (KeyError, TypeError, ValueError, AttributeError, IndexError) as exc:
        logger.exception("Réponse inattendue de Hyundai")
        raise TelematicsError("Réponse inattendue de Hyundai.") from exc


class HyundaiProvider(TelematicsProvider):
    name = "python"

    def __init__(
        self,
        settings: Settings,
        manager_factory: Callable[..., VehicleManager] = VehicleManager,
    ) -> None:
        self._settings = settings
        self._manager_factory = manager_factory
        # Les routes tournent dans plusieurs fils; la session Hyundai est unique.
        self._lock = threading.RLock()
        self._manager: VehicleManager | None = None
        # Voitures dont la position a déjà eu sa deuxième chance
        self._position_retried: set[str] = set()
        token = self._load_token()
        if token is not None:
            self._manager = self._new_manager(token)

    # ------------------------------------------------------------------
    # Session
    # ------------------------------------------------------------------
    def _credentials(self) -> tuple[str, str, str]:
        s = self._settings
        if not (s.BLUELINK_USERNAME and s.BLUELINK_PASSWORD and s.BLUELINK_PIN):
            raise NotConfigured(
                "MYBLUELINK_USERNAME, MYBLUELINK_PASSWORD et MYBLUELINK_PIN "
                "doivent être définis dans .env."
            )
        return (
            s.BLUELINK_USERNAME,
            s.BLUELINK_PASSWORD.get_secret_value(),
            s.BLUELINK_PIN.get_secret_value(),
        )

    def _new_manager(self, token: Token | None = None) -> VehicleManager:
        username, password, pin = self._credentials()
        return self._manager_factory(
            region=REGION_CANADA,
            brand=BRAND_HYUNDAI,
            username=username,
            password=password,
            pin=pin,
            token=token,
        )

    def _load_token(self) -> Token | None:
        try:
            username, password, pin = self._credentials()
            data = json.loads(self._settings.BLUELINK_TOKEN_FILE.read_text("utf-8"))
            if data["username"] != username:
                return None
            return Token.from_dict({**data, "password": password, "pin": pin})
        except (NotConfigured, FileNotFoundError):
            return None
        except (OSError, KeyError, TypeError, ValueError):
            logger.warning("Session Hyundai illisible : une reconnexion sera nécessaire.")
            return None

    def _save_token(self, token: Token) -> None:
        path = self._settings.BLUELINK_TOKEN_FILE
        data = {k: v for k, v in token.to_dict().items() if k not in _SECRETS_NOT_STORED}
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.unlink(missing_ok=True)
        # Lisible par le propriétaire seulement : ce jeton donne accès à la voiture.
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        temp.replace(path)

    def _forget_session(self) -> None:
        self._manager = None
        self._settings.BLUELINK_TOKEN_FILE.unlink(missing_ok=True)

    def connection(self) -> Connection:
        manager = self._manager
        if manager is None:
            return Connection(connected=False)
        if manager.token is not None:
            return Connection(connected=True)
        otp = manager.otp_request
        if otp is None:
            return Connection(connected=False)
        methods = []
        if otp.has_email:
            methods.append(CodeMethod.EMAIL)
        if otp.has_sms:
            methods.append(CodeMethod.SMS)
        return Connection(False, code_required=True, code_methods=tuple(methods))

    def login(self) -> Connection:
        with self._lock:
            if self.connection().connected:
                return self.connection()
            manager = self._new_manager()
            with _translate_errors():
                manager.login()
            self._manager = manager
            if manager.token is not None:
                self._save_token(manager.token)
            return self.connection()

    def _pending_manager(self) -> VehicleManager:
        if self._manager is None or not self.connection().code_required:
            raise LoginRequired("Aucun code attendu. Lancer d'abord la connexion.")
        return self._manager

    def send_code(self, method: CodeMethod) -> None:
        with self._lock:
            manager = self._pending_manager()
            if method not in self.connection().code_methods:
                raise InvalidRequest("Ce mode d'envoi n'est pas offert pour ce compte.")
            notify = (
                OTP_NOTIFY_TYPE.EMAIL if method is CodeMethod.EMAIL else OTP_NOTIFY_TYPE.SMS
            )
            with _translate_errors():
                manager.send_otp(notify)

    def verify_code(self, code: str) -> Connection:
        with self._lock:
            manager = self._pending_manager()
            try:
                with _translate_errors():
                    manager.verify_otp_and_complete_login(code)
            except LoginRequired as exc:
                raise InvalidRequest("Code refusé par Hyundai.") from exc
            finally:
                # Le code est à usage unique : garder le jeton même si la
                # lecture des véhicules, juste après, a échoué.
                if manager.token is not None:
                    self._save_token(manager.token)
            return self.connection()

    def _ready(self) -> VehicleManager:
        """Session valide, renouvelée au besoin."""
        if self._manager is None or self._manager.token is None:
            raise LoginRequired("Non connecté à Hyundai.")
        manager = self._manager
        before = manager.token
        try:
            with _translate_errors():
                manager.check_and_refresh_token()
        except LoginRequired:
            # On s'arrête ici : réessayer en boucle un mot de passe refusé
            # verrouillerait le compte.
            self._forget_session()
            raise
        if manager.token is not None and manager.token is not before:
            self._save_token(manager.token)
        return manager

    def _ready_for(self, external_id: str) -> VehicleManager:
        manager = self._ready()
        if external_id not in manager.vehicles:
            raise InvalidRequest("Ce véhicule n'est pas dans le compte Hyundai connecté.")
        return manager

    # ------------------------------------------------------------------
    # Lecture
    # ------------------------------------------------------------------
    def list_vehicles(self) -> list[RemoteVehicle]:
        with self._lock:
            wanted = self._settings.BLUELINK_VIN
            return [
                RemoteVehicle(v.id, v.VIN, v.name or v.model, v.model, _model_year(v.year))
                for v in self._ready().vehicles.values()
                if wanted is None or v.VIN == wanted
            ]

    def fetch_status(self, external_id: str, *, wake_car: bool = False) -> Snapshot:
        with self._lock:
            manager = self._ready_for(external_id)
            with _translate_errors():
                if wake_car:
                    manager.force_refresh_vehicle_state(external_id)
                else:
                    manager.update_vehicle_with_cached_state(external_id)
                car = manager.get_vehicle(external_id)
                self._forget_stale_position(external_id, car)
                return _snapshot(car)

    def _forget_stale_position(self, external_id: str, car: Any) -> None:
        """
        La bibliothèque relit la position seulement quand l'odomètre a avancé. Si cette
        lecture échoue, elle garde l'ancienne, et la voiture semble encore à son point
        de départ jusqu'au trajet suivant. Une position inconnue vaut mieux qu'une fausse.

        Une seule nouvelle tentative, à la prochaine lecture : chacune envoie le NIP, et
        un NIP refusé à répétition pourrait bloquer le compte.
        """
        if (car.data or {}).get("vehicleLocation", "jamais lue") is not None:
            self._position_retried.discard(external_id)
            return
        car.location = (None, None, None)
        car._location_fetch_attempted = external_id in self._position_retried
        self._position_retried.add(external_id)

    # ------------------------------------------------------------------
    # Commandes
    # ------------------------------------------------------------------
    def send_command(self, external_id: str, command: Command, options: dict[str, Any]) -> str:
        with self._lock:
            manager = self._ready_for(external_id)
            with _translate_errors(command=True):
                match command:
                    case Command.LOCK:
                        action_id = manager.lock(external_id)
                    case Command.UNLOCK:
                        action_id = manager.unlock(external_id)
                    case Command.CLIMATE_START:
                        action_id = manager.start_climate(
                            external_id,
                            ClimateRequestOptions(
                                climate=True,
                                set_temp=options["temperature"],
                                duration=options["duration_minutes"],
                                defrost=options["defrost"],
                                heating=int(options["heated_wheel"]),
                            ),
                        )
                    case Command.CLIMATE_STOP:
                        action_id = manager.stop_climate(external_id)
                    case Command.CHARGE_START:
                        action_id = manager.start_charge(external_id)
                    case Command.CHARGE_STOP:
                        action_id = manager.stop_charge(external_id)
                    case Command.CHARGE_LIMITS:
                        action_id = manager.set_charge_limits(
                            external_id, ac=options["ac"], dc=options["dc"]
                        )
                    case Command.CHARGE_SCHEDULE:
                        action_id = manager.schedule_charging_and_climate(
                            external_id,
                            ScheduleChargingClimateRequestOptions(
                                charging_enabled=options["enabled"],
                                off_peak_start_time=options["start"],
                                off_peak_end_time=options["end"],
                                off_peak_charge_only_enabled=True,
                            ),
                        )
            if not action_id:
                raise TelematicsError("Hyundai n'a pas confirmé la réception de la commande.")
            return action_id

    def command_state(self, external_id: str, action_id: str) -> CommandState:
        with self._lock:
            manager = self._ready_for(external_id)
            with _translate_errors(command=True):
                state = manager.check_action_status(external_id, action_id)
        return {
            ORDER_STATUS.PENDING: CommandState.PENDING,
            ORDER_STATUS.SUCCESS: CommandState.SUCCESS,
            ORDER_STATUS.FAILED: CommandState.FAILED,
        }.get(state, CommandState.UNKNOWN)


def _model_year(value: Any) -> int | None:
    """La bibliothèque met 1900 quand Hyundai ne donne pas l'année."""
    year = _int(value)
    return year if year and year > 1900 else None


def _km(value: Any, unit: str | None) -> float | None:
    if value is None:
        return None
    return round(float(value) * (KM_PER_MILE if unit in ("mi", "miles") else 1), 1)


def _bool(value: Any) -> bool | None:
    return None if value is None else bool(value)


def _openings(car: Any) -> dict[str, bool] | None:
    values = {name: getattr(car, f"{name}_is_open") for name in OPENINGS}
    return {name: bool(value) for name, value in values.items() if value is not None} or None


def _int(value: Any) -> int | None:
    return None if value is None else int(value)


def _kwh(watt_hours: float | None) -> float | None:
    return None if watt_hours is None else watt_hours / 1000


def _daily(car: Any) -> tuple[DailyStats, ...]:
    """Journées avec un trajet. Hyundai donne l'énergie en wattheures."""
    return tuple(
        DailyStats(
            day=stat.date.date(),
            distance_km=_km(stat.distance, stat.distance_unit),
            energy_kwh=stat.total_consumed / 1000,
            drivetrain_kwh=_kwh(stat.engine_consumption),
            climate_kwh=_kwh(stat.climate_consumption),
            accessories_kwh=_kwh(stat.onboard_electronics_consumption),
            battery_care_kwh=_kwh(stat.battery_care_consumption),
            regen_kwh=_kwh(stat.regenerated_energy),
        )
        for stat in car.daily_stats or ()
        if stat.date and stat.distance and stat.total_consumed
    )


def _snapshot(car: Any) -> Snapshot:
    """Convertit le véhicule de la bibliothèque vers notre format."""
    updated: datetime | None = car.last_updated_at
    return Snapshot(
        timestamp=updated.astimezone(UTC) if updated else None,
        battery_level=_int(car.ev_battery_percentage),
        battery_12v_level=_int(car.car_battery_percentage),
        odometer_km=_km(car.odometer, car.odometer_unit),
        doors_locked=_bool(car.is_locked),
        climate_on=_bool(car.air_control_is_on),
        # Sans l'heure du relevé, impossible de savoir si c'est encore vrai.
        openings=_openings(car) if updated else None,
        is_charging=_bool(car.ev_battery_is_charging),
        is_plugged=_bool(car.ev_battery_is_plugged_in),
        total_range_km=_km(car.ev_driving_range, car.ev_driving_range_unit),
        remaining_charge_minutes=_int(car.ev_estimated_current_charge_duration),
        charge_limit_ac=_int(car.ev_charge_limits_ac),
        charge_limit_dc=_int(car.ev_charge_limits_dc),
        charge_schedule_on=_bool(car.ev_schedule_charge_enabled),
        charge_schedule_start=car.ev_off_peak_start_time,
        charge_schedule_end=car.ev_off_peak_end_time,
        latitude=car.location_latitude,
        longitude=car.location_longitude,
        daily=_daily(car),
        raw=json.loads(json.dumps(car.data or {}, default=str)),
    )
