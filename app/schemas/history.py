# app/schemas/history.py
from datetime import date, time
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.schemas.public_charge import PublicChargeRead
from app.schemas.vehicle import UtcDatetime

# Tarif D d'Hydro-Québec au 1er avril 2026, 2e tranche (11,142 ¢), taxes comprises.
# L'auto s'ajoute au reste de la maison : c'est le prix le plus prudent.
DEFAULT_PRICE_CENTS = 12.81

Weekday = Annotated[int, Field(ge=0, le=6, description="0 = lundi")]


class Preheat(BaseModel):
    enabled: bool = False
    at: time = time(7, 0)
    days: list[Weekday] = [0, 1, 2, 3, 4]
    below_c: float | None = Field(
        0, ge=-40, le=30, description="Seulement s'il fait plus froid. Nul : toujours."
    )
    only_plugged: bool = False
    temperature: float = Field(21, ge=17, le=27, multiple_of=0.5)
    duration_minutes: int = Field(20, ge=1, le=30)
    defrost: bool = True
    heated_wheel: bool = True

    def climate(self) -> dict[str, Any]:
        """Options de la commande de climatisation."""
        return self.model_dump(
            include={"temperature", "duration_minutes", "defrost", "heated_wheel"}
        )

    @field_validator("days")
    @classmethod
    def _unique_days(cls, value: list[int]) -> list[int]:
        return sorted(set(value))


class StormMode(BaseModel):
    """Devance le préchauffage programmé. Sans lui, sans effet."""

    enabled: bool = False
    snow_cm: float = Field(
        2, ge=0.5, le=50, description="Neige prévue. Le verglas compte toujours."
    )
    advance_minutes: int = Field(30, ge=10, le=30)
    min_level: int = Field(30, ge=10, le=80, description="En %, si elle est débranchée.")
    garage_at_home: bool = Field(
        False, description="Rien ne change quand la voiture est à la maison."
    )
    cancelled_on: date | None = Field(
        None, description="Jour du préchauffage à laisser à son heure habituelle."
    )


class AgendaPreheat(BaseModel):
    """
    Préchauffe avant un rendez-vous, avec les réglages de `preheat`. Écrire « #auto »
    dans un rendez-vous le fait toujours compter; « #auto 45 » règle son trajet.
    """

    enabled: bool = False
    which: Literal["place", "keyword", "all"] = Field(
        "place", description="Ceux qui ont un lieu, ceux marqués #auto, ou tous."
    )
    travel_minutes: int = Field(
        30, ge=5, le=180, description="Trajet, s'il n'est pas précisé."
    )
    cancelled: list[AwareDatetime] = Field(
        [], max_length=100, description="Heures des rendez-vous sans préchauffage."
    )


class LowBattery(BaseModel):
    enabled: bool = False
    threshold: int = Field(20, ge=10, le=50, description="En %.")


class OffPeak(BaseModel):
    """
    Recharge de nuit. Au départ, les heures de nuit proposées par Hydro-Québec pour
    son tarif D différencié dans le temps (dossier R-4270-2024).
    """

    enabled: bool = False
    start: time = time(23, 0)
    end: time = time(6, 0)
    departure: time = time(7, 0)
    charger_kw: float = Field(7.2, ge=1, le=20, description="Puissance de la borne.")

    @model_validator(mode="after")
    def _check(self) -> "OffPeak":
        if self.start == self.end:
            raise ValueError("Le début et la fin de la nuit doivent être différents.")
        return self


class PlugReminder(BaseModel):
    """Le soir, si la voiture est à la maison, débranchée et basse."""

    enabled: bool = False
    at: time = time(20, 0)
    threshold: int = Field(50, ge=10, le=100, description="Sous ce niveau, en %.")
    below_c: float | None = Field(
        -15, ge=-40, le=15, description="Si la nuit descend plus bas. Nul : tous les soirs."
    )
    when: Literal["level", "tomorrow"] = Field(
        "level",
        description="Sous un niveau, ou s'il en manque pour demain. Alors, `threshold` sert "
        "tant que demain est impossible à prévoir, et `below_c` ne sert pas.",
    )
    also_fine: bool = Field(False, description="Dire aussi quand ça suffit pour demain.")


class UnlockedAlert(BaseModel):
    enabled: bool = False
    minutes: int = Field(10, ge=5, le=120)


class NotChargingAlert(BaseModel):
    """Le délai laisse à la voiture et à la borne le temps de s'entendre."""

    enabled: bool = False
    minutes: int = Field(30, ge=15, le=180)


class Watch12V(BaseModel):
    """Le bon seuil dépend de la voiture : l'écran affiche son niveau habituel."""

    enabled: bool = False
    threshold: int = Field(50, ge=20, le=80, description="En %.")


class RecallWatch(BaseModel):
    """
    Activée au départ, contrairement au reste : elle ne touche pas la voiture et
    n'envoie que la marque et l'année à Transports Canada.
    """

    enabled: bool = True
    model: str | None = Field(
        None, min_length=1, max_length=60, description="Nul : celui fourni par Hyundai."
    )
    year: int | None = Field(None, ge=1990, le=2100, description="Année-modèle.")


MonthDay = Annotated[str, Field(pattern=r"^\d\d-\d\d$", description="Mois et jour.")]


class MaintenanceWatch(BaseModel):
    """
    Activée au départ : elle ne dit rien tant qu'aucun entretien ni jeu de pneus
    n'est ajouté. Les dates restent compatibles avec l'obligation du Québec, du
    1er décembre au 15 mars.
    """

    enabled: bool = True
    winter_on: MonthDay = "11-01"
    summer_on: MonthDay = "04-15"

    @model_validator(mode="after")
    def _check(self) -> "MaintenanceWatch":
        for value in (self.winter_on, self.summer_on):
            date.fromisoformat(f"2026-{value}")
        if not "09-01" <= self.winter_on <= "12-01":
            raise ValueError("Le rappel d'hiver va du 1er septembre au 1er décembre.")
        if not "03-16" <= self.summer_on <= "06-30":
            raise ValueError("Le rappel du printemps va du 16 mars au 30 juin.")
        return self


class Zone(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radius_m: int = Field(300, ge=200, le=50_000)


class ZoneWatch(BaseModel):
    """
    Alerte quand la voiture quitte une zone. Le jour est celui où la surveillance
    commence : la nuit de vendredi à samedi compte pour vendredi.
    """

    enabled: bool = False
    places: list[Zone] = Field([], max_length=10)
    all_day: bool = False
    start: time = time(23, 0)
    end: time = time(6, 0)
    days: list[Weekday] = [0, 1, 2, 3, 4, 5, 6]
    paused_until: AwareDatetime | None = None
    acknowledged: AwareDatetime | None = Field(
        None, description="Sortie déjà vue : son `at`, pour ne plus l'afficher."
    )

    @field_validator("days")
    @classmethod
    def _unique_days(cls, value: list[int]) -> list[int]:
        return sorted(set(value))

    @model_validator(mode="after")
    def _check(self) -> "ZoneWatch":
        names = [zone.name.casefold() for zone in self.places]
        if len(set(names)) < len(names):
            raise ValueError("Deux zones portent le même nom.")
        if self.start == self.end and not self.all_day:
            raise ValueError("Le début et la fin doivent être différents.")
        return self


class ReadingPace(BaseModel):
    """
    Lectures plus fréquentes, chez Hyundai seulement : la voiture n'est pas réveillée.
    Le reste du temps, l'intervalle de BLUELINK_SYNC_MINUTES s'applique.
    """

    minutes: int = Field(10, ge=5, le=60)
    awake: bool = Field(False, description="Entre le lever et le coucher.")
    wake_at: time = time(6, 30)
    sleep_at: time = time(22, 30)
    away: bool = Field(False, description="Quand la voiture n'est pas à la maison.")
    both: bool = Field(True, description="Si les deux sont choisies, faut-il les deux ?")

    @model_validator(mode="after")
    def _check(self) -> "ReadingPace":
        if self.wake_at == self.sleep_at:
            raise ValueError("Le lever et le coucher doivent être différents.")
        return self


class Destination(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    distance_km: float = Field(gt=0, le=2000, description="Aller simple.")
    duration_minutes: int | None = Field(
        None, ge=1, le=1440, description="Aller simple, pour l'heure d'arrivée."
    )


class Planner(BaseModel):
    """Voyage avec recharges. Le trajet lui-même n'est jamais enregistré."""

    tesla: bool = Field(True, description="Superchargeurs, avec l'adaptateur de Hyundai.")
    top_level: int = Field(80, ge=50, le=100, description="Niveau de recharge habituel.")
    caution_percent: int = Field(
        10, ge=0, le=50, description="Ajouté à la consommation prévue : vent, neige, détour."
    )
    preheat_for: AwareDatetime | None = Field(
        None, description="Départ à préchauffer une fois, avec les réglages de `preheat`."
    )


class TomorrowChoice(BaseModel):
    """Une destination pour une journée précise. Ensuite, retour à l'habitude."""

    day: date
    destination: str = Field(max_length=40)


class HomeAssistant(BaseModel):
    """La connexion est réglée dans .env. Le reste des commandes est toujours permis."""

    allow_unlock: bool = Field(False, description="Accepter de déverrouiller la voiture.")


class VehicleConfig(BaseModel):
    """
    Tout ce qui agit ou alerte tout seul est désactivé au départ, sauf les rappels
    de sécurité et l'entretien, qui ne touchent pas la voiture.
    """

    battery_kwh: float = Field(77.4, ge=20, le=150, description="Capacité utile.")
    price_cents: float = Field(DEFAULT_PRICE_CENTS, ge=0, le=200, description="Par kWh.")
    home_latitude: float | None = Field(None, ge=-90, le=90)
    home_longitude: float | None = Field(None, ge=-180, le=180)
    # Envoie la position, arrondie à environ 10 km, à Open-Meteo.
    weather_enabled: bool = False
    preheat: Preheat = Preheat()
    storm: StormMode = StormMode()
    agenda: AgendaPreheat = AgendaPreheat()
    low_battery: LowBattery = LowBattery()
    off_peak: OffPeak = OffPeak()
    plug_reminder: PlugReminder = PlugReminder()
    alert_unlocked: UnlockedAlert = UnlockedAlert()
    alert_charge_stopped: bool = False
    alert_standby: bool = Field(False, description="Batterie qui se vide à l'arrêt.")
    alert_not_charging: NotChargingAlert = NotChargingAlert()
    watch_12v: Watch12V = Watch12V()
    recalls: RecallWatch = RecallWatch()
    maintenance: MaintenanceWatch = MaintenanceWatch()
    zones: ZoneWatch = ZoneWatch()
    pace: ReadingPace = ReadingPace()
    parking_lead_minutes: int = Field(15, ge=5, le=60, description="Choix proposé.")
    destinations: list[Destination] = Field([], max_length=20)
    tomorrow: TomorrowChoice | None = None
    planner: Planner = Planner()
    home_assistant: HomeAssistant = HomeAssistant()
    # Niveau sous lequel on ne veut pas arriver.
    reserve_percent: int = Field(10, ge=0, le=50)
    # Voiture à essence qui sert de comparaison
    gas_l_per_100_km: float | None = Field(None, gt=0, le=50)
    gas_price: float | None = Field(None, gt=0, le=10, description="En dollars par litre.")
    monthly_report: bool = Field(False, description="Envoyer le rapport le 1er du mois.")
    position_days: int | None = Field(
        None, ge=1, le=3650, description="Conservation des positions. Nul : sans limite."
    )

    @model_validator(mode="after")
    def _check(self) -> "VehicleConfig":
        if (self.home_latitude is None) != (self.home_longitude is None):
            raise ValueError("La maison demande une latitude et une longitude.")
        cold = [
            (self.preheat.enabled or self.agenda.enabled, self.preheat.below_c),
            (
                self.plug_reminder.enabled and self.plug_reminder.when == "level",
                self.plug_reminder.below_c,
            ),
        ]
        if not self.weather_enabled and any(on and limit is not None for on, limit in cold):
            raise ValueError("La condition de température demande d'activer la météo.")
        if self.storm.enabled and not self.weather_enabled:
            raise ValueError("Le mode tempête demande d'activer la météo.")
        return self


class ChargeSession(BaseModel):
    started_at: UtcDatetime = Field(description="Dernier relevé avant la hausse.")
    ended_at: UtcDatetime
    from_level: int | None = Field(description="Nul : paiement sans recharge détectée.")
    to_level: int | None
    energy_kwh: float = Field(
        description="Facturée par la borne si elle est connue. Sinon estimée, à la prise, "
        "pertes comprises."
    )
    at_home: bool | None = Field(description="Nul si la maison ou la position est inconnue.")
    cost: float | None = Field(description="En dollars. Nul : borne publique, coût inconnu.")
    charges: list[PublicChargeRead] = Field([], description="Paiements inscrits.")


class ChargeShare(BaseModel):
    sessions: int = 0
    energy_kwh: float = 0
    cost: float = 0
    cents_per_kwh: float | None = Field(
        None, description="Recharges dont le coût et l'énergie sont connus."
    )


class ChargeTotals(BaseModel):
    """`home` comprend les recharges de lieu inconnu, au prix de la maison."""

    home: ChargeShare = ChargeShare()
    public: ChargeShare = ChargeShare()
    unknown_sessions: int = Field(0, description="Bornes publiques sans coût inscrit.")
    unknown_energy_kwh: float = 0


class ChargeMonth(ChargeTotals):
    month: str
    sessions: int
    energy_kwh: float
    cost: float = Field(description="Sans les recharges publiques à coût inconnu.")


class ChargeHistory(BaseModel):
    months: list[ChargeMonth]
    sessions: list[ChargeSession]


class ConsumptionDay(BaseModel):
    day: date
    distance_km: float
    energy_kwh: float
    per_100_km: float
    temperature_c: float | None


class ConsumptionBand(BaseModel):
    label: str
    days: int
    distance_km: float
    per_100_km: float


class ConsumptionHistory(BaseModel):
    distance_km: float
    energy_kwh: float
    per_100_km: float | None
    days: list[ConsumptionDay]
    bands: list[ConsumptionBand]


Cause = Literal["temperature", "distance", "heating", "driving"]


class EcoEffects(BaseModel):
    """
    Écart avec la consommation habituelle, en kWh aux 100 km, divisé en quatre causes.
    Positif : plus d'énergie. Seules `heating` et `driving` comptent dans le score.
    """

    temperature: float = Field(description="Ce que coûte d'habitude cette température.")
    distance: float = Field(description="Ce que coûtent d'habitude des journées si courtes.")
    heating: float = Field(description="Climatisation, comparée à des journées semblables.")
    driving: float = Field(description="Le reste : conduite, vitesse, vent, neige, pneus.")


class EcoDay(BaseModel):
    """`score` est nul sans température, ou s'il manque de journées semblables."""

    day: date
    distance_km: float
    per_100_km: float
    temperature_c: float | None
    expected_per_100_km: float | None = Field(None, description="Journées semblables.")
    score: int | None = Field(None, description="100 : comme d'habitude. Plus haut : mieux.")
    effects: EcoEffects | None = None
    main: Cause | None = Field(None, description="Cause qui a coûté le plus.")


class EcoPeriod(BaseModel):
    start: date
    days: int
    scored_days: int
    score: int | None = Field(None, description="Nul s'il y a trop peu de journées.")
    per_100_km: float | None = None
    temperature_c: float | None = None
    effects: EcoEffects | None = None
    main: Cause | None = None
    advice: Cause | None = Field(None, description="Sujet du conseil à donner.")


class EnergySplit(BaseModel):
    days: int
    drivetrain_kwh: float
    climate_kwh: float
    accessories_kwh: float
    battery_care_kwh: float
    regen_kwh: float | None = Field(description="Récupérée au freinage.")


class EcoHistory(BaseModel):
    usual_per_100_km: float | None
    days_with_temperature: int
    recent: EcoPeriod = Field(description="Les 30 derniers jours.")
    weeks: list[EcoPeriod] = Field(description="De la plus ancienne à la plus récente.")
    months: list[EcoPeriod] = Field(description="Du plus récent au plus ancien.")
    days: list[EcoDay] = Field(description="Les dernières journées, la plus récente d'abord.")
    split: EnergySplit | None


class MonthlyReport(ChargeTotals):
    month: str
    complete: bool = Field(description="Faux pour le mois en cours.")
    distance_km: float
    per_100_km: float | None
    charged_kwh: float
    cost: float = Field(description="Sans les recharges publiques à coût inconnu.")
    gas_cost: float | None = Field(description="Ce qu'aurait coûté l'essence.")
    savings: float | None


class BatteryMonth(BaseModel):
    month: str
    windows: int = Field(description="Périodes entre deux recharges utilisées.")
    capacity_kwh: float
    margin_kwh: float = Field(description="Écart type des périodes du mois.")
    percent: int = Field(description="Par rapport à la capacité d'origine.")


class BatteryHealth(BaseModel):
    reference_kwh: float
    months: list[BatteryMonth]


class StandbyBand(BaseModel):
    label: str
    percent_per_day: float


class StandbyPeriod(BaseModel):
    """Un stationnement. Le temps branché, en recharge ou climatisé ne compte pas."""

    started_at: UtcDatetime
    ended_at: UtcDatetime
    rest_hours: float = Field(description="Temps qui compte dans la perte.")
    from_level: int
    to_level: int
    loss_percent: int
    loss_kwh: float
    percent_per_day: float | None = Field(description="Nul sous 24 heures de repos.")
    temperature_c: float | None
    wakes: int = Field(description="Réveils demandés par l'application.")
    climate: bool = Field(description="Climatisée à distance. Ce moment est exclu.")
    unusual: bool


class StandbyHistory(BaseModel):
    percent_per_day: float | None = Field(description="Habituel. Nul : trop peu de données.")
    kwh_per_day: float | None
    parked_days: float
    needed_days: int
    bands: list[StandbyBand]
    periods: list[StandbyPeriod] = Field(description="Les derniers de 8 heures ou plus.")


class Battery12VDay(BaseModel):
    day: date
    lowest: int | None


class Battery12V(BaseModel):
    """
    `low` : sous le seuil, confirmé par deux relevés; `check` : un seul relevé bas;
    `falling` : plusieurs jours sous la normale; `unknown` : aucun relevé.
    """

    state: Literal["ok", "falling", "check", "low", "unknown"]
    level: int | None
    read_at: UtcDatetime | None
    usual: int | None = Field(description="Nul tant qu'il manque des journées.")
    reference_days: int = Field(description="Journées qui servent de référence.")
    needed_days: int
    paused: bool = Field(False, description="Réveils et préchauffage suspendus.")
    # Interne : la prochaine baisse méritera une nouvelle alerte
    settled: bool = Field(False, exclude=True)
    days: list[Battery12VDay]


Point = Annotated[tuple[float, float] | None, Field(description="Latitude et longitude.")]


class TripRead(BaseModel):
    id: int
    left_after: UtcDatetime = Field(description="Dernier relevé avant le départ.")
    arrived_at: UtcDatetime
    distance_km: float
    from_level: int | None
    to_level: int | None
    energy_kwh: float | None = Field(description="Estimée par la baisse du niveau.")
    origin: Point
    arrival: Point
    at_home: bool | None


class TripEstimate(BaseModel):
    """`verdict` est nul quand les données ne permettent pas d'estimer."""

    verdict: Literal["enough", "tight", "short"] | None
    distance_km: float
    level: int | None
    arrival_level: int | None = Field(None, description="Peut être négatif.")
    per_100_km: float | None = None
    temperature_c: float | None = None
    basis: Literal["temperature", "average"] | None = Field(
        None, description="Trajets faits à cette température, ou moyenne générale."
    )


class PastPrediction(BaseModel):
    day: date
    distance_km: int
    energy_kwh: float
    actual_distance_km: int
    actual_energy_kwh: float


class Tomorrow(BaseModel):
    """
    `verdict` : `enough`, ça suffit; `tight`, c'est juste; `plug`, brancher ce soir;
    `raise`, il faut aussi monter la limite de recharge à `charge_to`; `short`, même la
    charge de la nuit ne suffit pas. Nul s'il manque quelque chose : voir `missing`.
    """

    day: date
    verdict: Literal["enough", "tight", "plug", "raise", "short"] | None = None
    missing: Literal["level", "distance", "consumption"] | None = None
    level: int | None = None
    read_at: UtcDatetime | None = None
    plugged: bool = False
    morning_level: int | None = Field(None, description="Si rien ne change ce soir.")
    return_level: int | None = Field(None, description="Peut être négatif.")
    reserve_percent: int
    charge_to: int | None = None
    distance_km: float | None = None
    distance_basis: Literal["weekday", "workdays", "weekend", "destination"] | None = None
    days_known: int | None = Field(None, description="Journées qui donnent la distance.")
    destination: str | None = None
    temperature_c: float | None = Field(None, description="Moyenne prévue.")
    per_100_km: float | None = Field(None, description="Avant la correction.")
    basis: Literal["temperature", "recent", "average"] | None = None
    correction: float = Field(1, description="Apprise des dernières prédictions.")
    energy_kwh: float | None = None
    night_loss: float | None = Field(None, description="En %, d'ici demain matin.")
    past: list[PastPrediction] = []


class Arrival(BaseModel):
    arrives_at: UtcDatetime = Field(description="Arrondie aux cinq minutes suivantes.")
    arrival_level: int | None = Field(
        description="En %. Négatif : il faudra recharger en route. Nul : trop peu de données."
    )
    message: str = Field(description="À envoyer. Ne contient jamais de position.")


class StormPlan(BaseModel):
    """Le prochain préchauffage part plus tôt. Vérifié de nouveau juste avant."""

    day: date = Field(description="À mettre dans `storm.cancelled_on` pour annuler.")
    starts_at: UtcDatetime
    usual_at: UtcDatetime
    snow_cm: float
    ice: bool
    lowest: float


class PlannedPreheat(BaseModel):
    title: str = Field(description="Lu à l'instant, jamais enregistré.")
    appointment_at: UtcDatetime = Field(
        description="À ajouter à `agenda.cancelled` pour annuler."
    )
    departs_at: UtcDatetime
    preheat_at: UtcDatetime
    state: Literal["planned", "covered", "cancelled"] = Field(
        "planned", description="`covered` : un autre préchauffage sert au même départ."
    )


class AgendaRead(BaseModel):
    configured: bool = Field(description="CALENDAR_URL est rempli dans .env.")
    read_at: UtcDatetime | None
    error: str | None
    appointments: int = Field(description="À heure fixe, dans les sept prochains jours.")
    planned: list[PlannedPreheat]


class ZoneExit(BaseModel):
    names: list[str]
    at: UtcDatetime = Field(description="Heure du relevé où la voiture était dehors.")


class ZoneState(BaseModel):
    inside: list[str] = Field(description="Zones où se trouve la voiture.")
    window_start: UtcDatetime | None = Field(description="Surveillance en cours ou à venir.")
    window_end: UtcDatetime | None
    exit: ZoneExit | None = Field(description="Sortie signalée, pas encore vue.")
    sync_minutes: int = Field(description="Entre deux lectures. 0 : aucune lecture.")


class PaceRead(BaseModel):
    """`slowed` : revenu au rythme habituel après un échec, jusqu'à `slowed_until`."""

    state: Literal["off", "usual", "fast", "slowed"]
    minutes: int = Field(description="Entre deux lectures, en ce moment.")
    usual_minutes: int
    slowed_until: UtcDatetime | None


class ChargeAlert(BaseModel):
    """La voiture est branchée, mais la recharge n'a jamais commencé."""

    level: int
    expected_at: UtcDatetime = Field(description="Moment où elle aurait dû commencer.")
    planned: bool = Field(description="Vrai si un horaire devait la faire partir.")
    schedule_known: bool = Field(description="L'horaire de la voiture a pu être lu.")


class EventRead(BaseModel):
    id: int
    at: UtcDatetime
    kind: Literal["action", "alert", "error"]
    message: str

    model_config = ConfigDict(from_attributes=True)


# Services d'alertes des navigateurs. Notre serveur écrit à cette adresse : on
# n'accepte pas n'importe laquelle.
PUSH_HOSTS = (
    "fcm.googleapis.com",
    "push.services.mozilla.com",
    "push.apple.com",
    "notify.windows.com",
)


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscriptionCreate(BaseModel):
    endpoint: str = Field(max_length=2000)
    keys: PushKeys

    @field_validator("endpoint")
    @classmethod
    def _known_service(cls, value: str) -> str:
        parts = urlsplit(value)
        host = parts.hostname or ""
        known = any(host == known or host.endswith(f".{known}") for known in PUSH_HOSTS)
        if parts.scheme != "https" or parts.port not in (None, 443) or not known:
            raise ValueError("Service d'alertes inconnu.")
        return value


class PushEndpoint(BaseModel):
    endpoint: str
