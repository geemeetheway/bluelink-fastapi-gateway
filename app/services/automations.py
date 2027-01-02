# app/services/automations.py
"""
Règles qui agissent ou alertent toutes seules.

Principes, parce qu'elles touchent une vraie voiture :
- tout est désactivé tant que l'utilisateur ne l'a pas activé;
- une commande est notée comme tentée AVANT son envoi : un redémarrage au
  mauvais moment ne la répète pas;
- dans le doute (météo indisponible, état inconnu), on n'agit pas;
- chaque action laisse une ligne dans le journal.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from datetime import time as clock
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models.history import Event, PushSubscription
from app.db.models.parking import ParkingSpot
from app.db.models.vehicle import Vehicle
from app.db.models.vehicle_status import VehicleStatus
from app.schemas.history import Battery12V, PlannedPreheat, VehicleConfig
from app.services import (
    agenda,
    battery_12v,
    charge_plan,
    charge_watch,
    history,
    maintenance,
    notifications,
    parking,
    recalls,
    reports,
    standby,
    storm,
    tomorrow,
    vehicle_settings,
    vehicles,
    wash,
    weather,
    zones,
)
from app.services.operations import was_sent
from app.services.telematics.base import (
    CarUnreachable,
    Command,
    CommandState,
    InvalidRequest,
    TelematicsError,
    TelematicsProvider,
)
from app.services.wording import clock_text

logger = logging.getLogger(__name__)

# Si l'ordinateur se réveille en retard, on ne préchauffe plus après ce délai.
PREHEAT_WINDOW = timedelta(minutes=10)
# Le rappel du soir attend jusque-là une voiture qui rentre plus tard.
REMINDER_WINDOW = timedelta(hours=2)
# Chaque soir, pour comparer le lendemain à ce qui avait été prévu
PREDICTION_AT = clock(20, 0)
MORNING = clock(8, 0)
LOW_BATTERY_COOLDOWN = timedelta(hours=6)
# Réveiller la voiture use sa batterie 12 V.
MAX_WAKES_PER_DAY = 8
# Une batterie 12 V déjà signalée ne l'est de nouveau que si elle baisse d'autant.
WORSE_12V = 10
# Si l'ordinateur était éteint le 1er, le rapport part dans les jours suivants.
REPORT_HOUR = 8
REPORT_LAST_DAY = 7
# Un rappel de sécurité ou un entretien n'est pas une urgence de nuit.
DAY_HOURS = range(8, 21)
# Écritures de l'horaire dans la voiture
MAX_SCHEDULES_PER_DAY = 10
SCHEDULE_RETRY = timedelta(hours=1)
REFUSED_RETRY = timedelta(hours=24)
# Une sortie de zone que personne n'a reçue est renvoyée jusque-là.
ZONE_RETRY = timedelta(hours=2)
# À partir de là, nos propres réveils sont une cause possible.
MANY_WAKES_PER_DAY = 3
PARKING_URL = "/#voiture/stationnement"
WASH_URL = "/#voiture/lave-auto"
# Un agenda mal choisi ne doit pas faire chauffer l'auto toute la journée.
MAX_AGENDA_PREHEATS = 4
AGENDA_SILENT = timedelta(hours=6)
CONFIRM_ATTEMPTS = 24
CONFIRM_DELAY_SECONDS = 5


class Automations:
    def __init__(
        self,
        db: Session,
        vehicle: Vehicle,
        provider: TelematicsProvider,
        now: datetime,
        sleep: Callable[[float], None] | None = None,
    ) -> None:
        self.db = db
        self.vehicle = vehicle
        self.provider = provider
        self.now = now
        self.sleep = sleep or time.sleep
        self.config: VehicleConfig = vehicle_settings.get_config(db, vehicle.id)
        self.state: dict[str, Any] = vehicle_settings.get_row(db, vehicle.id).state

    # ------------------------------------------------------------------
    # Entrées
    # ------------------------------------------------------------------
    def every_minute(self) -> None:
        """Règles liées à l'heure."""
        # D'abord : une contravention n'attend pas la fin d'une commande.
        self._parking()
        self._zones()
        self._wash_over()
        self._monthly_report()
        self._recalls()
        self._maintenance()
        self._predict_tomorrow()
        if not self._session_alive():
            return
        self._storm()
        self._preheat()
        self._agenda()
        self._departure()
        self._unlocked()
        self._off_peak_changed()
        self._not_charging()
        self._plug_reminder()

    def after_reading(self, latest: VehicleStatus) -> None:
        """Règles liées à un nouveau relevé."""
        # D'abord : les autres règles respectent la pause qu'elle décide.
        latest = self._watch_12v(latest)
        self._low_battery(latest)
        self._charge_stopped(latest)
        self._off_peak(latest)
        self._standby()

    # ------------------------------------------------------------------
    # Outils
    # ------------------------------------------------------------------
    def _remember(self, **changes: Any) -> None:
        vehicle_settings.update_state(self.db, self.vehicle.id, **changes)
        self.state = {**self.state, **changes}

    def _log(self, kind: str, message: str, *, push: bool = True, url: str = "/") -> None:
        self.db.add(Event(vehicle_id=self.vehicle.id, at=self.now, kind=kind, message=message))
        self.db.commit()
        if push:
            notifications.notify(self.db, self.vehicle.nickname or "Ma voiture", message, url)

    def _latest(self) -> VehicleStatus | None:
        return vehicles.get_latest_status(self.db, self.vehicle.id)

    def _active(self) -> bool:
        c = self.config
        return (
            c.preheat.enabled
            or c.agenda.enabled
            or (c.planner.preheat_for is not None and c.planner.preheat_for > self.now)
            or c.low_battery.enabled
            or c.off_peak.enabled
            or c.plug_reminder.enabled
            or c.alert_unlocked.enabled
            or c.alert_charge_stopped
            or c.alert_standby
            or c.alert_not_charging.enabled
            or c.watch_12v.enabled
            or c.zones.enabled
        )

    def _session_alive(self) -> bool:
        """Prévient une seule fois si Hyundai demande une reconnexion."""
        if self.provider.connection().connected:
            if self.state.get("session_lost"):
                self._remember(session_lost=False)
            return True
        if self._active() and not self.state.get("session_lost"):
            self._remember(session_lost=True)
            self._log(
                "error",
                "Session Hyundai fermée. Reconnecte-toi pour réactiver les automatisations.",
            )
        return False

    def _send(self, command: Command, options: dict[str, Any]) -> CommandState:
        """Envoie la commande, puis attend la confirmation de la voiture."""
        external_id = vehicles.external_id_of(self.vehicle)
        action_id = self.provider.send_command(external_id, command, options)
        state = CommandState.PENDING
        for _ in range(CONFIRM_ATTEMPTS):
            state = self.provider.command_state(external_id, action_id)
            if state is not CommandState.PENDING:
                break
            self.sleep(CONFIRM_DELAY_SECONDS)
        return state

    def _run(self, label: str, command: Command, options: dict[str, Any], reason: str) -> bool:
        """Vrai si la voiture a confirmé."""
        try:
            state = self._send(command, options)
        except TelematicsError as exc:
            self._log("error", f"{label} : échec ({reason}). {exc}")
            return False
        if state is CommandState.SUCCESS:
            self._log("action", f"{label} : c'est parti ({reason}).")
        else:
            self._log("error", f"{label} : la voiture n'a pas confirmé ({reason}).")
        return state is CommandState.SUCCESS

    def _reread(self) -> VehicleStatus | None:
        """Ce que Hyundai sait maintenant, sans réveiller la voiture."""
        try:
            return vehicles.refresh_status(self.db, self.vehicle, self.provider)
        except TelematicsError as exc:
            logger.warning("Relecture de l'état : %s", exc)
            return self._latest()

    # ------------------------------------------------------------------
    # Règles
    # ------------------------------------------------------------------
    def _preheat(self) -> None:
        rule = self.config.preheat
        local = self.now.astimezone(history.local_zone())
        start = local.replace(
            hour=rule.at.hour, minute=rule.at.minute, second=0, microsecond=0
        )
        today = local.date().isoformat()
        if (
            not rule.enabled
            or local.weekday() not in rule.days
            or not start <= local < start + PREHEAT_WINDOW
            or self.state.get("preheat_on") == today
        ):
            return
        self._remember(preheat_on=today)
        if self._just_preheated():
            self._log(
                "action",
                "Préchauffage à l'horaire sauté : l'auto vient d'être préchauffée.",
                push=False,
            )
            return
        self._start_preheat("Préchauffage", "horaire", self._latest())

    def _start_preheat(
        self, label: str, reason: str, latest: VehicleStatus | None, *, quiet: bool = False
    ) -> bool:
        """`quiet` : ne pas déranger pour dire qu'il fait trop doux."""
        rule = self.config.preheat
        if self._paused(label):
            return False
        if self._washing():
            self._log("action", f"{label} sauté : mode lave-auto en cours.")
            return False
        if rule.only_plugged and not (latest and latest.is_plugged):
            self._log("action", f"{label} sauté : la voiture n'est pas branchée.")
            return False
        if rule.below_c is not None:
            outside = self._outside_temperature(latest)
            if outside is None:
                self._log("error", f"{label} sauté : température extérieure inconnue.")
                return False
            if outside >= rule.below_c:
                self._log(
                    "action",
                    f"{label} sauté : il fait {_celsius(outside)} dehors.",
                    push=not quiet,
                )
                return False
            reason = f"{_celsius(outside)} dehors"
        return self._send_preheat(label, self._climate_options(), reason)

    def _send_preheat(self, label: str, options: dict[str, Any], reason: str) -> bool:
        confirmed = self._run(label, Command.CLIMATE_START, options, reason)
        if confirmed:
            until = self.now + timedelta(minutes=options["duration_minutes"])
            self._remember(preheat_until=until.isoformat())
        return confirmed

    def _just_preheated(self) -> bool:
        """Un autre préchauffage vient de partir, pour le même départ."""
        until = self.state.get("preheat_until")
        return bool(until) and self.now < datetime.fromisoformat(until) + agenda.GAP

    # ------------------------------------------------------------------
    # Agenda
    # ------------------------------------------------------------------
    def _agenda(self) -> None:
        rule = self.config.agenda
        if not rule.enabled or not agenda.reader.configured:
            return
        reading = agenda.reader.read(self.now)
        self._agenda_failing(reading)
        if self._agenda_due(reading) is None:
            return
        item = self._agenda_due(agenda.reader.read(self.now, agenda.JUST_BEFORE))
        if item is None:
            return
        # Les heures seulement, et pour un jour : rien d'autre de l'agenda n'est gardé.
        yesterday = self.now - timedelta(days=1)
        done = [
            at
            for at in self.state.get("agenda_done") or []
            if datetime.fromisoformat(at) > yesterday
        ]
        self._remember(agenda_done=[*done, item.appointment_at.isoformat()])
        if self._just_preheated():
            return

        label = "Préchauffage pour ton agenda"
        today = self.now.astimezone(history.local_zone()).date().isoformat()
        sent = self.state.get("agenda_sent") or {}
        count = sent.get("count", 0) if sent.get("day") == today else 0
        if count >= MAX_AGENDA_PREHEATS:
            self._log(
                "action",
                f"{label} sauté : déjà {MAX_AGENDA_PREHEATS} aujourd'hui.",
                push=False,
            )
            return
        latest = self._reread()
        if latest is not None and latest.climate_on:
            self._log(
                "action", f"{label} sauté : la climatisation est déjà en marche.", push=False
            )
            return
        if self._start_preheat(label, "avant ton départ", latest, quiet=True):
            self._remember(agenda_sent={"day": today, "count": count + 1})

    def _departure(self) -> None:
        """Une seule fois, pour le départ choisi dans le planificateur de voyage."""
        leaving = self.config.planner.preheat_for
        if leaving is None or self.state.get("departure_done") == leaving.isoformat():
            return
        start = leaving - timedelta(minutes=self.config.preheat.duration_minutes)
        if not start <= self.now < leaving - agenda.LATEST:
            return
        self._remember(departure_done=leaving.isoformat())
        if self._just_preheated():
            return
        label = "Préchauffage pour ton voyage"
        latest = self._reread()
        if latest is not None and latest.climate_on:
            self._log(
                "action", f"{label} sauté : la climatisation est déjà en marche.", push=False
            )
            return
        self._start_preheat(label, "avant ton départ", latest)

    def _agenda_due(self, reading: agenda.Reading) -> PlannedPreheat | None:
        planned = agenda.plan(
            reading.appointments, self.config.agenda, self.config.preheat, self.now
        )
        return agenda.due(planned, self.state.get("agenda_done") or [], self.now)

    def _agenda_failing(self, reading: agenda.Reading) -> None:
        """Une seule alerte par panne : sans agenda, rien ne préchauffe."""
        told = self.state.get("agenda_told", False)
        failing = reading.failing_since is not None
        if told and not failing:
            self._remember(agenda_told=False)
        elif failing and not told and self.now - reading.failing_since >= AGENDA_SILENT:
            self._remember(agenda_told=True)
            self._log(
                "error",
                "Ton agenda ne se lit plus depuis plusieurs heures : pas de préchauffage "
                f"avant tes rendez-vous. {reading.error}",
                url="/#automatisations",
            )

    def _climate_options(self, **changes: Any) -> dict[str, Any]:
        chosen = {"temperature", "duration_minutes", "defrost", "heated_wheel"}
        return {**self.config.preheat.model_dump(include=chosen), **changes}

    # ------------------------------------------------------------------
    # Mode tempête
    # ------------------------------------------------------------------
    def _storm(self) -> None:
        """
        La veille au soir, annonce ce qui s'en vient. À l'heure devancée, regarde une
        dernière fois la prévision et décide. Si rien ne se décide ici, le
        préchauffage garde simplement son heure.
        """
        self._storm_second()
        rule, mode = self.config.preheat, self.config.storm
        local = self.now.astimezone(history.local_zone())
        usual = storm.next_preheat(rule, local)
        if (
            not (rule.enabled and mode.enabled)
            or usual is None
            or mode.cancelled_on == usual.date()
        ):
            return
        key = usual.isoformat()
        told = self.state.get("storm") or {}
        if told.get("usual") != key:
            told = {}
        early = storm.early_start(mode, usual)
        if local >= early:
            if local < early + PREHEAT_WINDOW and self.state.get("storm_run") != key:
                self._remember(storm_run=key)
                self._start_early(usual, told)
            return

        retry = self.state.get("storm_retry")
        if (
            told
            or local < storm.evening_before(usual)
            or local.hour not in DAY_HOURS
            or (retry and self.now < datetime.fromisoformat(retry))
            or self._in_the_garage(self._latest())
        ):
            return
        night = self._night(usual, self._latest())
        if night is None:
            self._remember(storm_retry=(self.now + timedelta(hours=1)).isoformat())
            return
        expected = storm.is_storm(mode, night)
        self._remember(storm={"usual": key, "expected": expected, **asdict(night)})
        if expected:
            what = storm.describe(night.snow_cm, night.ice_mm)
            plugged = " si la voiture est branchée" if rule.only_plugged else ""
            self._log(
                "alert",
                f"D'ici {clock_text(rule.at)} : {what}, minimum de "
                f"{_celsius(night.lowest)}. Le préchauffage partira à "
                f"{clock_text(early.time())}{plugged}. Tu peux l'annuler dans l'application.",
                url="/#voiture",
            )

    def _night(self, usual: datetime, latest: VehicleStatus | None) -> weather.Night | None:
        place = history.last_place(latest, self.config)
        period = storm.night_of(self.config.preheat, usual)
        return weather.night(*place, *period) if place else None

    def _in_the_garage(self, latest: VehicleStatus | None) -> bool:
        return (
            self.config.storm.garage_at_home
            and latest is not None
            and history.is_home_reading(latest, self.config) is True
        )

    def _start_early(self, usual: datetime, told: dict[str, Any]) -> None:
        rule, mode = self.config.preheat, self.config.storm
        if self._washing() or self._just_preheated():
            return
        latest = self._reread()
        if self._in_the_garage(latest):
            return
        night = self._night(usual, latest)
        # Sans nouvelle prévision, celle de la veille tient.
        expected = storm.is_storm(mode, night) if night else told.get("expected", False)
        if not expected:
            if told.get("expected"):
                self._remember(storm={**told, "expected": False})
                self._log(
                    "action",
                    "Moins de neige que prévu : le préchauffage garde son heure.",
                    push=False,
                )
            return
        # Le préchauffage habituel dira lui-même pourquoi il est sauté.
        plugged = latest is not None and latest.is_plugged
        if (rule.only_plugged and not plugged) or self._is_paused():
            return
        first, second = storm.sessions(rule, mode)
        if not plugged and not self._enough_for_storm(latest, first + second, usual):
            return

        found = asdict(night) if night else told
        confirmed = self._send_preheat(
            "Préchauffage devancé",
            self._climate_options(duration_minutes=first, defrost=True),
            storm.describe(found["snow_cm"], found["ice_mm"]),
        )
        # Sinon, l'heure habituelle reste une seconde chance.
        if confirmed:
            then = None
            if second:
                then = {
                    "at": (self.now + timedelta(minutes=first + 1)).isoformat(),
                    "since": self.now.isoformat(),
                    "minutes": second,
                    "odometer": latest.odometer_km if latest else None,
                }
            self._remember(preheat_on=usual.date().isoformat(), storm_second=then)

    def _enough_for_storm(
        self, latest: VehicleStatus | None, minutes: int, usual: datetime
    ) -> bool:
        """Débranchée, la voiture ne doit pas passer sous le minimum choisi."""
        level = latest.battery_level if latest else None
        if level is None:
            return False
        rule, mode = self.config.preheat, self.config.storm
        if level - storm.percent_used(minutes, self.config.battery_kwh) >= mode.min_level:
            return True
        short = storm.percent_used(rule.duration_minutes, self.config.battery_kwh)
        if level - short >= mode.min_level:
            self._log(
                "action",
                f"Batterie à {level} % : le préchauffage n'est pas devancé, pour garder "
                f"{mode.min_level} %.",
                push=False,
            )
        else:
            self._remember(preheat_on=usual.date().isoformat())
            self._log(
                "alert",
                f"Préchauffage sauté : batterie à {level} %, et tu veux garder "
                f"{mode.min_level} %. Prévois du temps pour déneiger.",
            )
        return False

    def _storm_second(self) -> None:
        """La suite, quand une seule séance ne se rend pas jusqu'au départ."""
        then = self.state.get("storm_second")
        if not then or self.now < datetime.fromisoformat(then["at"]):
            return
        self._remember(storm_second=None)
        if self.now >= datetime.fromisoformat(then["at"]) + PREHEAT_WINDOW or self._washing():
            return
        stopped = was_sent(
            self.db,
            self.vehicle.id,
            Command.CLIMATE_STOP,
            datetime.fromisoformat(then["since"]),
        )
        latest = self._reread()
        if stopped or latest is None or self._is_paused():
            return
        if then["odometer"] is not None and (latest.odometer_km or 0) > then["odometer"]:
            # Déjà partie
            return
        if not latest.is_plugged:
            used = storm.percent_used(then["minutes"], self.config.battery_kwh)
            if (latest.battery_level or 0) - used < self.config.storm.min_level:
                self._log(
                    "action",
                    f"Préchauffage arrêté plus tôt : batterie à {latest.battery_level} %.",
                    push=False,
                )
                return
        self._send_preheat(
            "Suite du préchauffage",
            self._climate_options(duration_minutes=then["minutes"], defrost=True),
            "mode tempête",
        )

    def _monthly_report(self) -> None:
        local = self.now.astimezone(history.local_zone())
        month = reports.first_of_month(local.date(), 1).strftime("%Y-%m")
        if (
            not self.config.monthly_report
            or local.day > REPORT_LAST_DAY
            or local.hour < REPORT_HOUR
            or self.state.get("report_month") == month
        ):
            return
        self._remember(report_month=month)
        for report in reports.monthly_reports(
            self.db, self.vehicle.id, self.config, 2, local.date()
        ):
            if report.month == month:
                self._log("action", reports.summary(report))

    def _recalls(self) -> None:
        """Ne touche ni la voiture ni Hyundai : fonctionne même sans session."""
        rule = self.config.recalls
        target = recalls.target_of(self.vehicle, rule)
        if (
            not rule.enabled
            or target is None
            or self.now.astimezone(history.local_zone()).hour not in DAY_HOURS
        ):
            return
        car = self.vehicle.id
        if recalls.is_due(self.db, car, target, self.now):
            if recalls.check(self.db, car, target, self.now) is recalls.Outcome.FAILING:
                self._log(
                    "error",
                    "Les rappels de sécurité ne peuvent plus être vérifiés depuis un mois. "
                    "Regarde l'écran Rappels.",
                )
        for message in (
            recalls.announce(self.db, car, target, self.now),
            recalls.remind_repairs(self.db, car, target, self.now),
        ):
            if message:
                self._log("alert", message)

    def _maintenance(self) -> None:
        """Une alerte quand l'échéance approche, une autre quand elle est atteinte."""
        rule = self.config.maintenance
        local = self.now.astimezone(history.local_zone())
        if not rule.enabled or local.hour not in DAY_HOURS:
            return
        due = maintenance.reminders(self.db, self.vehicle, rule, local.date())
        told = self.state.get("maintenance_told") or {}
        signatures = {key: signature for key, (signature, _) in due.items()}
        if signatures == told:
            return
        self._remember(maintenance_told=signatures)
        new = [text for key, (signature, text) in due.items() if told.get(key) != signature]
        if new:
            self._log("alert", " ".join(new))

    def _outside_temperature(self, latest: VehicleStatus | None) -> float | None:
        place = history.last_place(latest, self.config)
        return weather.current_temperature(*place) if place else None

    def _low_battery(self, latest: VehicleStatus) -> None:
        rule = self.config.low_battery
        if (
            not rule.enabled
            or latest.battery_level is None
            or latest.battery_level >= rule.threshold
            or not latest.is_plugged
            or latest.is_charging is not False
        ):
            return
        last = self.state.get("low_battery_at")
        if last and self.now - datetime.fromisoformat(last) < LOW_BATTERY_COOLDOWN:
            return
        self._remember(low_battery_at=self.now.isoformat())
        self._run("Recharge", Command.CHARGE_START, {}, f"batterie à {latest.battery_level} %")

    def _charge_stopped(self, latest: VehicleStatus) -> None:
        if latest.is_charging is None:
            return
        # Mémorisé ici plutôt que lu dans l'historique : une lecture manuelle
        # entre-temps ferait manquer l'arrêt.
        was_charging = self.state.get("was_charging", False)
        if was_charging != latest.is_charging:
            self._remember(was_charging=latest.is_charging)
        stopped = was_charging and not latest.is_charging
        if (
            not self.config.alert_charge_stopped
            or not stopped
            or not latest.is_plugged
            or latest.battery_level is None
        ):
            return
        if self._waiting_for_the_night():
            return
        limits = [x for x in (latest.charge_limit_ac, latest.charge_limit_dc) if x]
        limit = min(limits, default=100)
        if latest.battery_level >= limit - 1:
            return
        self._log(
            "alert",
            f"La recharge s'est arrêtée à {latest.battery_level} %, "
            f"avant la limite de {limit} %.",
        )

    def _off_peak_changed(self) -> None:
        """
        Applique un changement de réglages sans attendre un relevé, une fois qu'il
        est stable depuis une minute : chaque écriture réveille la voiture.
        """
        rule = self.config.off_peak.model_dump(mode="json")
        applied = self.state.get("charge_rule")
        if applied == rule or (applied is None and not rule["enabled"]):
            return
        if self.state.get("charge_rule_seen") != rule:
            self._remember(charge_rule_seen=rule)
            return
        self._remember(charge_rule=rule, charge_retry_at=None)
        latest = self._latest()
        if latest:
            self._off_peak(latest)

    def _off_peak(self, latest: VehicleStatus) -> None:
        """
        Garde la plage de nuit dans la voiture elle-même : si ce serveur tombe en
        panne, elle recharge quand même chaque nuit.
        """
        rule = self.config.off_peak
        written = self._written_window()
        if not rule.enabled:
            if written:
                self._write_window(rule.start, rule.end, enabled=False)
            return

        local = self.now.astimezone(history.local_zone())
        limit = latest.charge_limit_ac or 100
        level = latest.battery_level
        # À 1 % près : la jauge est arrondie.
        if latest.is_plugged and level is not None and level < limit - 1:
            plan = charge_plan.make_plan(rule, local, level, limit, self.config.battery_kwh)
            if not plan.ready:
                self._warn_not_ready(limit, local)
            covered = written and charge_plan.covers(*written, plan, local)
            # Ne pas toucher à une recharge en cours si elle finira à temps.
            if covered and (plan.extended or latest.is_charging):
                return
            if plan.extended:
                self._write_window(plan.start.time(), plan.end.time(), extended=True)
                return
        # Rien de spécial à prévoir : la plage choisie par l'utilisateur.
        if written != (rule.start, rule.end):
            self._write_window(rule.start, rule.end)

    def _warn_not_ready(self, limit: int, local: datetime) -> None:
        departure = charge_plan.next_time(self.config.off_peak.departure, local)
        if self.state.get("charge_late_for") == departure.isoformat():
            return
        self._remember(charge_late_for=departure.isoformat())
        self._log(
            "alert",
            f"La batterie n'atteindra pas {limit} % avant {clock_text(departure.time())}, "
            "même en chargeant dès maintenant.",
        )

    def _written_window(self) -> tuple[clock, clock] | None:
        window = self.state.get("charge_window")
        return tuple(clock.fromisoformat(value) for value in window) if window else None

    def _waiting_for_the_night(self) -> bool:
        window = self._written_window()
        local = self.now.astimezone(history.local_zone())
        return window is not None and not charge_plan.contains(*window, local)

    def _write_window(
        self, start: clock, end: clock, *, enabled: bool = True, extended: bool = False
    ) -> None:
        today = self.now.astimezone(history.local_zone()).date().isoformat()
        writes = self.state.get("charge_writes") or {}
        count = writes.get("count", 0) if writes.get("day") == today else 0
        retry_at = self.state.get("charge_retry_at")
        if retry_at and self.now < datetime.fromisoformat(retry_at):
            return
        # La voiture garde la plage déjà écrite : elle recharge quand même la nuit.
        if self._paused("Changement de l'horaire de recharge"):
            return
        if count >= MAX_SCHEDULES_PER_DAY:
            if count == MAX_SCHEDULES_PER_DAY:
                self._remember(charge_writes={"day": today, "count": count + 1})
                self._log(
                    "error",
                    "Horaire de recharge changé trop souvent aujourd'hui. "
                    "Le dernier changement sera appliqué demain.",
                )
            return
        self._remember(
            charge_writes={"day": today, "count": count + 1},
            charge_retry_at=(self.now + SCHEDULE_RETRY).isoformat(),
        )
        options = {"enabled": enabled, "start": start, "end": end}
        try:
            confirmed = self._send(Command.CHARGE_SCHEDULE, options) is CommandState.SUCCESS
            problem = "la voiture n'a pas confirmé."
        except TelematicsError as exc:
            confirmed, problem = False, str(exc)
            if isinstance(exc, InvalidRequest):
                # NIP refusé : insister verrouillerait le compte.
                self._remember(charge_retry_at=(self.now + REFUSED_RETRY).isoformat())
        if not confirmed:
            self._log("error", f"Horaire de recharge non enregistré : {problem}")
            return

        window = [start.isoformat(), end.isoformat()] if enabled else None
        self._remember(charge_window=window, charge_retry_at=None)
        hours = f"de {clock_text(start)} à {clock_text(end)}"
        if not enabled:
            message = (
                "Horaire de recharge retiré : la voiture charge dès qu'elle est branchée."
            )
        elif extended:
            message = f"Recharge prévue {hours}, plus longue que la nuit pour finir à temps."
        else:
            message = f"Horaire de recharge enregistré dans la voiture : {hours}."
        self._log("action", message, push=False)

    def _parking(self) -> None:
        """Rappel avant la fin du stationnement. N'a pas besoin de Hyundai."""
        spot = parking.get(self.db, self.vehicle.id)
        if spot is None:
            return
        if parking.has_left(spot, self._latest()):
            self._parking_left(spot)
            return
        now = self._utc()
        if spot.is_waiting and now >= spot.alert_at:
            # Partie depuis le dernier relevé ? Sans réponse, l'alerte part quand même.
            if self.provider.connection().connected and parking.has_left(spot, self._reread()):
                self._parking_left(spot)
                return
            self._parking_alert(spot, now)
        parking.follow(self.db, spot, self._latest())

    def _parking_left(self, spot: ParkingSpot) -> None:
        parking.leave(self.db, spot)
        if spot.ends_at is not None:
            self._log(
                "action",
                "La voiture est repartie : le rappel de stationnement est annulé.",
                # Une annulation par erreur doit se voir.
                push=spot.is_waiting,
                url=PARKING_URL,
            )

    def _parking_alert(self, spot: ParkingSpot, now: datetime) -> None:
        token = parking.claim_alert(self.db, spot)
        if token is None:
            return
        if now >= spot.ends_at + parking.TOO_LATE:
            self._log(
                "error",
                f"Fin du stationnement à {parking.local_clock(spot.ends_at)} : l'alerte "
                "n'a pas pu partir à temps.",
                push=False,
            )
            return
        message = parking.alert_text(spot, self.now)
        sent = notifications.notify(
            self.db,
            "Stationnement",
            f"{message} {spot.note}." if spot.note else message,
            PARKING_URL,
            tag="stationnement",
            token=token,
            actions=[
                {"action": "extend", "title": f"Rappel +{parking.EXTEND_MINUTES} min"},
                {"action": "cancel", "title": "Annuler le rappel"},
            ],
        )
        if sent:
            self._log("alert", message, push=False)
        elif self._has_devices():
            # À réessayer : une alerte en double vaut mieux qu'une contravention.
            parking.release_alert(self.db, token)
        else:
            self._log("error", f"{message} Aucun appareil ne reçoit les alertes.", push=False)

    def _has_devices(self) -> bool:
        return self.db.scalars(select(PushSubscription.id).limit(1)).first() is not None

    def _zones(self) -> None:
        """
        Sortie d'une zone surveillée, selon les relevés déjà enregistrés. Ne réveille
        jamais la voiture. Aucune position n'est gardée ici, ni écrite au journal.
        """
        rule = self.config.zones
        known = self.state.get("zones_inside") or {}
        told = self.state.get("zone_exit")
        if not rule.enabled:
            if known or told:
                self._remember(zones_inside=None, zone_exit=None)
            return
        latest = self._latest()
        inside, left = zones.follow(rule.places, known, latest)
        if inside != known:
            self._remember(zones_inside=inside)
        if left and zones.is_watched(rule, latest.timestamp):
            self._zone_left([zone.name for zone in left], latest)
        elif told and (back := self._back_inside(told, inside)):
            self._remember(zone_exit=None)
            self._log("action", f"La voiture est de retour : {back}.", push=False)
        self._send_zone_exit()

    def _zone_left(self, names: list[str], latest: VehicleStatus) -> None:
        local = self.now.astimezone(history.local_zone())
        message = (
            f"La voiture est sortie {zones.names_text(names)}. "
            f"Relevé {_reading_time(latest, local)}."
        )
        self._remember(
            zone_exit={
                "names": names,
                "at": latest.timestamp.replace(tzinfo=UTC).isoformat(),
                "found": self.now.isoformat(),
                "message": message,
                "sent": False,
            }
        )
        self._log("alert", message, push=False)

    def _send_zone_exit(self) -> None:
        """Renvoyée chaque minute tant qu'aucun appareil n'est joint."""
        told = self.state.get("zone_exit")
        if (
            not told
            or told["sent"]
            or self.now - datetime.fromisoformat(told["found"]) >= ZONE_RETRY
        ):
            return
        sent = notifications.notify(
            self.db,
            self.vehicle.nickname or "Ma voiture",
            f"{told['message']} Touche pour voir où elle est.",
            "/#voiture",
            tag="zone",
        )
        if sent:
            self._remember(zone_exit={**told, "sent": True})

    def _back_inside(self, told: dict[str, Any], inside: dict[str, Any]) -> str | None:
        """Nom de la zone retrouvée, parmi celles que la voiture avait quittées."""
        for zone in self.config.zones.places:
            if zone.name in told["names"] and zones.zone_key(zone) in inside:
                return f"zone « {zone.name} »"
        return None

    def _utc(self) -> datetime:
        return self.now.astimezone(UTC).replace(tzinfo=None)

    def _washing(self) -> bool:
        return wash.is_running(self.db, self.vehicle.id, self._utc())

    def _wash_over(self) -> None:
        """Le délai est passé sans « Lavage fini » : les automatisations ont repris."""
        if wash.claim_reminder(self.db, self.vehicle.id, self._utc()):
            self._log(
                "alert",
                "Lavage fini ? Déplie les rétroviseurs et remets les essuie-glaces comme "
                "avant.",
                url=WASH_URL,
            )

    def _unlocked(self) -> None:
        """
        La voiture transmet souvent son état au moment où on la quitte, avant de
        la verrouiller. On la réveille donc une fois pour vérifier avant d'alerter.
        """
        rule = self.config.alert_unlocked
        latest = self._latest()
        if (
            not rule.enabled
            or latest is None
            or latest.doors_locked is not False
            or self._washing()
        ):
            return
        reading = latest.timestamp.isoformat()
        age = self.now - latest.timestamp.replace(tzinfo=UTC)
        if (
            age < timedelta(minutes=rule.minutes)
            or self.state.get("unlocked_checked") == reading
        ):
            return
        self._remember(unlocked_checked=reading)
        if self._is_paused():
            self._log(
                "alert",
                "Les portes étaient déverrouillées au dernier relevé. La voiture n'a pas "
                "été réveillée pour vérifier : sa batterie 12 V est basse.",
            )
            return
        if not self._may_wake():
            return
        try:
            checked = vehicles.refresh_status(
                self.db, self.vehicle, self.provider, wake_car=True
            )
        except TelematicsError as exc:
            logger.warning("Vérification des portes : %s", exc)
            return
        self._remember(unlocked_checked=checked.timestamp.isoformat())
        if checked.doors_locked is False:
            self._log(
                "alert",
                f"Les portes sont déverrouillées depuis plus de {rule.minutes} minutes.",
            )

    def _plug_reminder(self) -> None:
        """
        « Branche ton auto » : une décision par soir, sans jamais réveiller la
        voiture. On relit seulement ce que Hyundai sait déjà, juste avant.
        """
        rule = self.config.plug_reminder
        local = self.now.astimezone(history.local_zone())
        evening = charge_plan.last_time(rule.at, local)
        key = evening.date().isoformat()
        if (
            not rule.enabled
            or local - evening >= REMINDER_WINDOW
            or self.state.get("plug_reminder_on") == key
        ):
            return
        if rule.when == "tomorrow":
            self._tomorrow_reminder(key, local)
            return
        if not self._should_be_plugged(self._latest()):
            return
        self._remember(plug_reminder_on=key)
        latest = self._reread()
        if not self._should_be_plugged(latest):
            return

        cold = ""
        if rule.below_c is not None:
            lowest = self._lowest_tonight(latest, local)
            if lowest is None:
                cold = " La prévision de la nuit n'est pas disponible."
            elif lowest >= rule.below_c:
                return
            else:
                cold = f" {_celsius(lowest)} prévus cette nuit."
        self._log(
            "alert",
            f"Branche ton auto : la batterie est à {latest.battery_level} %.{cold} "
            f"Relevé {_reading_time(latest, local)}.",
            url="/#voiture",
        )

    def _tomorrow_reminder(self, key: str, local: datetime) -> None:
        """La même alerte du soir, selon ce qu'il faut demain. Une seule des deux part."""
        if not self._is_at_home(self._latest()):
            return
        self._remember(plug_reminder_on=key)
        latest = self._reread()
        if not self._is_at_home(latest):
            return
        found = tomorrow.predict(self.db, self.vehicle.id, self.config, latest, self.now)
        tomorrow.save(self.db, self.vehicle.id, found)
        reading = f"Relevé {_reading_time(latest, local)}."
        if found.verdict is None:
            if self._should_be_plugged(latest):
                self._log(
                    "alert",
                    f"Branche ton auto : la batterie est à {latest.battery_level} %. Pas "
                    f"encore assez de données pour prévoir demain. {reading}",
                    url="/#voiture",
                )
            return
        # Branchée, elle arrivera au niveau prévu sans que personne n'y touche.
        settled = found.verdict == "enough" or (found.verdict == "tight" and found.plugged)
        if settled and not self.config.plug_reminder.also_fine:
            return
        self._log(
            "action" if settled else "alert",
            f"{tomorrow.sentence(found)} {reading}",
            url="/#voiture/demain",
        )

    def _predict_tomorrow(self) -> None:
        """Gardée même sans alerte : la comparaison corrige les prédictions suivantes."""
        local = self.now.astimezone(history.local_zone())
        evening = charge_plan.last_time(PREDICTION_AT, local)
        key = evening.date().isoformat()
        if local - evening >= REMINDER_WINDOW or self.state.get("predicted_on") == key:
            return
        self._remember(predicted_on=key)
        found = tomorrow.predict(
            self.db, self.vehicle.id, self.config, self._latest(), self.now
        )
        tomorrow.save(self.db, self.vehicle.id, found)

    def _is_at_home(self, latest: VehicleStatus | None) -> bool:
        return (
            latest is not None
            and latest.battery_level is not None
            and history.is_home_reading(latest, self.config) is True
        )

    def _should_be_plugged(self, latest: VehicleStatus | None) -> bool:
        """Faux dans le doute : branchement, niveau ou lieu inconnu."""
        return (
            latest is not None
            and latest.is_plugged is False
            and latest.battery_level is not None
            and latest.battery_level < self.config.plug_reminder.threshold
            and history.is_home_reading(latest, self.config) is True
        )

    def _lowest_tonight(self, latest: VehicleStatus, local: datetime) -> float | None:
        place = history.last_place(latest, self.config)
        if place is None:
            return None
        return weather.lowest_until(*place, self.now, charge_plan.next_time(MORNING, local))

    # ------------------------------------------------------------------
    # Branchée, mais ne charge pas
    # ------------------------------------------------------------------
    def _not_charging(self) -> None:
        """
        Une seule alerte par branchement. Le relevé date souvent du moment où la
        voiture a été branchée : on la réveille une fois pour vérifier.
        """
        rule = self.config.alert_not_charging
        told = self.state.get("not_charging")
        latest = self._latest() if rule.enabled else None
        plug = charge_watch.plugged_at(self.db, latest) if latest else None
        if told and (plug is None or told["plug"] != plug.isoformat()):
            # Débranchée, ou alerte désactivée
            self._remember(not_charging=None)
            told = None
        if plug is None:
            return
        if told and told["alerted"]:
            if latest.is_charging:
                self._remember(not_charging={**told, "alerted": False})
                self._log("action", f"La recharge est partie, à {latest.battery_level} %.")
            return

        stuck = self._find_stuck(latest)
        if stuck is None or (told and told["expected"] == stuck.expected_at.isoformat()):
            return
        deadline = stuck.expected_at + timedelta(minutes=rule.minutes)
        if self.now < deadline:
            return
        checked = {
            "plug": plug.isoformat(),
            "expected": stuck.expected_at.isoformat(),
            "planned": stuck.planned,
            "alerted": False,
        }
        self._remember(not_charging=checked)
        if latest.timestamp.replace(tzinfo=UTC) < deadline:
            latest = self._wake_to_check(latest)
            if self._find_stuck(latest) is None:
                return
        confirmed = latest.timestamp.replace(tzinfo=UTC) >= deadline
        self._remember(not_charging={**checked, "alerted": True})
        self._log("alert", self._message_stuck(latest, stuck, confirmed), url="/#voiture")

    def _find_stuck(self, latest: VehicleStatus) -> charge_watch.Stuck | None:
        windows = charge_watch.car_windows(latest)
        if written := self._written_window():
            # Écrit dans la voiture depuis le dernier relevé, peut-être
            windows.append(written)
        return charge_watch.find(self.db, latest, windows, self.now)

    def _wake_to_check(self, latest: VehicleStatus) -> VehicleStatus:
        """Le relevé reçu, ou l'ancien si la voiture ne peut pas être réveillée."""
        if self._is_paused() or not self._may_wake():
            return latest
        try:
            return vehicles.refresh_status(self.db, self.vehicle, self.provider, wake_car=True)
        except TelematicsError as exc:
            logger.warning("Vérification de la recharge : %s", exc)
            return latest

    @staticmethod
    def _message_stuck(
        latest: VehicleStatus, stuck: charge_watch.Stuck, confirmed: bool
    ) -> str:
        level = latest.battery_level
        parts = [
            f"La voiture est branchée à {level} %, mais elle ne charge pas."
            if confirmed
            else f"Au dernier relevé, la voiture était branchée à {level} % sans charger. "
            "Elle n'a pas pu être réveillée pour vérifier."
        ]
        if stuck.planned:
            start = stuck.expected_at.astimezone(history.local_zone()).time()
            parts.append(f"La recharge devait commencer à {clock_text(start)}.")
        # Si l'horaire de la voiture est connu, il n'est pas en cause.
        known = latest.charge_schedule_on is not None
        schedule = "" if known else ", ou un horaire réglé dans l'auto"
        parts.append(f"Vérifie la borne, le disjoncteur et le câble{schedule}.")
        parts.append("Ouvre l'application pour essayer de démarrer la recharge.")
        return " ".join(parts)

    # ------------------------------------------------------------------
    # Décharge à l'arrêt
    # ------------------------------------------------------------------
    def _standby(self) -> None:
        """Une seule alerte par stationnement, reconnu par son odomètre."""
        if not self.config.alert_standby:
            return
        stays = standby.load(self.db, self.vehicle.id, self.now)
        if not stays:
            return
        stay = stays[-1]
        latest = self._latest()
        if (
            latest.odometer_km != stay.odometer_km
            or self.state.get("standby_told") == stay.odometer_km
        ):
            return
        normal = standby.normal_rate(stays, stay.temperature_c, but=stay)
        if not standby.is_unusual(stay, standby.ASSUMED if normal is None else normal):
            return
        self._remember(standby_told=stay.odometer_km)
        hours = round(stay.rest / timedelta(hours=1))
        length = f"{hours} heures" if hours < 48 else f"{round(hours / 24)} jours"
        parts = [f"La batterie a perdu {stay.loss} % en {length} sans rouler."]
        if normal is not None and normal < 0.1:
            parts.append("D'habitude, elle ne perd presque rien.")
        elif normal is not None:
            parts.append(f"D'habitude, c'est environ {_decimal(normal)} % par jour.")
        parts.append("Vérifie ce qui est resté branché ou allumé dans l'auto.")
        wakes = standby.count_wakes(self.db, self.vehicle.id, stay)
        if wakes >= MANY_WAKES_PER_DAY * max(1, stay.days):
            parts.append(f"L'application l'a aussi réveillée {wakes} fois.")
        self._log("alert", " ".join(parts), url="/#historique/batterie")

    # ------------------------------------------------------------------
    # Batterie 12 V
    # ------------------------------------------------------------------
    def _watch_12v(self, latest: VehicleStatus) -> VehicleStatus:
        """
        Alerte et met les réveils en pause. Retourne le dernier relevé, plus récent
        si la voiture a été réveillée pour confirmer.

        La recharge n'est jamais mise en pause : elle recharge aussi la 12 V.
        """
        rule = self.config.watch_12v
        if not rule.enabled:
            if self.state.get("low_12v") or self.state.get("alerted_12v"):
                self._remember(low_12v=None, alerted_12v=None, paused_12v=None)
            return latest
        found = battery_12v.analyse(self.db, self.vehicle.id, rule.threshold, self.now)
        silent = False
        if found.state == "check" and self._may_confirm_12v(found):
            try:
                latest = vehicles.refresh_status(
                    self.db, self.vehicle, self.provider, wake_car=True
                )
                found = battery_12v.analyse(self.db, self.vehicle.id, rule.threshold, self.now)
            except CarUnreachable:
                silent = True
            except TelematicsError as exc:
                logger.warning("Vérification de la batterie 12 V : %s", exc)

        if found.state == "low" or silent:
            self._remember(low_12v=found.level)
            self._alert_12v(found.level, self._message_12v(found, silent), low=True)
        elif found.state == "falling":
            self._alert_12v(
                found.level,
                f"La batterie 12 V baisse : {found.level} %, contre {found.usual} % "
                "d'habitude. À surveiller.",
            )

        higher = rule.threshold + battery_12v.RECOVERY_MARGIN
        if found.state in ("ok", "falling") and found.level >= higher:
            if self.state.get("low_12v"):
                self._resume_12v(found.level)
            if found.settled and self.state.get("alerted_12v"):
                self._remember(alerted_12v=None)
        return latest

    def _resume_12v(self, level: int) -> None:
        self._remember(low_12v=None, paused_12v=None)
        told = self.state.get("alerted_12v") or {}
        # Une seule fois par alerte, même si le niveau remonte et retombe chaque jour.
        self._log(
            "action",
            f"Batterie 12 V revenue à {level} %. Les automatisations reprennent.",
            push=not told.get("resumed"),
        )
        self._remember(
            alerted_12v={**told, "level": told.get("level", level), "resumed": True}
        )

    def _may_confirm_12v(self, found: Battery12V) -> bool:
        """Un seul réveil par relevé bas, et pas tout de suite après lui."""
        reading = found.read_at.isoformat()
        if (
            self.state.get("checked_12v") == reading
            or self.now - found.read_at < battery_12v.MIN_GAP
            or not self._may_wake()
        ):
            return False
        self._remember(checked_12v=reading)
        return True

    @staticmethod
    def _message_12v(found: Battery12V, silent: bool) -> str:
        level = f"{found.level} %"
        if found.usual is not None:
            level += f", contre {found.usual} % d'habitude"
        pause = "Réveils et préchauffage automatiques en pause."
        if silent:
            return (
                f"La batterie 12 V était basse ({level}) et la voiture ne répond plus. "
                f"C'est peut-être seulement le réseau. {pause}"
            )
        return f"La batterie 12 V est basse : {level}. Roule ou branche l'auto. {pause}"

    def _alert_12v(self, level: int, message: str, *, low: bool = False) -> None:
        """Une seule alerte par baisse, sauf si elle devient critique ou s'aggrave."""
        told = self.state.get("alerted_12v")
        if told and level > told["level"] - WORSE_12V and (told.get("low") or not low):
            return
        self._remember(alerted_12v={"level": level, "low": low})
        self._log("alert", message)

    def _is_paused(self) -> bool:
        return self.config.watch_12v.enabled and bool(self.state.get("low_12v"))

    def _paused(self, label: str) -> bool:
        """Vrai si la règle doit attendre. Le dit une seule fois par règle et par pause."""
        if not self._is_paused():
            return False
        told = self.state.get("paused_12v") or []
        if label not in told:
            self._remember(paused_12v=[*told, label])
            self._log(
                "action",
                f"{label} en pause : batterie 12 V à {self.state['low_12v']} %.",
                push=False,
            )
        return True

    def _may_wake(self) -> bool:
        today = self.now.astimezone(history.local_zone()).date().isoformat()
        wakes = self.state.get("wakes") or {}
        count = wakes.get("count", 0) if wakes.get("day") == today else 0
        if count >= MAX_WAKES_PER_DAY:
            return False
        self._remember(wakes={"day": today, "count": count + 1})
        return True


def _reading_time(reading: VehicleStatus, local: datetime) -> str:
    """« de 18 h 40 », ou « du 27 décembre à 18 h 40 » s'il n'est pas d'aujourd'hui."""
    at = reading.timestamp.replace(tzinfo=UTC).astimezone(history.local_zone())
    if at.date() == local.date():
        return f"de {clock_text(at.time())}"
    day = "1er" if at.day == 1 else at.day
    return f"du {day} {reports.MONTHS[at.month - 1]} à {clock_text(at.time())}"


def _decimal(value: float) -> str:
    return f"{value:.1f}".replace(".", ",")


def _celsius(value: float) -> str:
    return f"{round(value)} °C".replace("-", "−")
