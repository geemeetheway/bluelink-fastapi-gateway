export interface Vehicle {
  id: number;
  external_id: string | null;
  vin: string | null;
  nickname: string | null;
  is_active: boolean;
  created_at: string;
}

/** null = valeur non fournie par Hyundai */
export interface VehicleStatus {
  id: number;
  vehicle_id: number;
  timestamp: string;
  battery_level: number | null;
  battery_12v_level: number | null;
  odometer_km: number | null;
  doors_locked: boolean | null;
  climate_on: boolean | null;
  is_charging: boolean | null;
  is_plugged: boolean | null;
  total_range_km: number | null;
  remaining_charge_minutes: number | null;
  charge_limit_ac: number | null;
  charge_limit_dc: number | null;
  latitude: number | null;
  longitude: number | null;
}

export type CodeMethod = "email" | "sms";

export interface Connection {
  mode: "mock" | "python";
  connected: boolean;
  code_required: boolean;
  code_methods: CodeMethod[];
}

export type CommandState = "pending" | "success" | "failed" | "unknown";

export interface CommandResult {
  action_id: string;
  state: CommandState;
}

/** Réponse à une phrase dite au micro */
export interface Spoken {
  ok: boolean;
  intent: string | null;
  needs_confirmation: boolean;
  message: string;
  /** Message prêt à envoyer à quelqu'un */
  share: string | null;
}

export type CommandPath =
  | "lock"
  | "unlock"
  | "climate/start"
  | "climate/stop"
  | "charge/start"
  | "charge/stop"
  | "charge/limits";

export interface Parking {
  parked_at: string;
  note: string | null;
  latitude: number | null;
  longitude: number | null;
  accuracy_m: number | null;
  /** La voiture, à défaut du téléphone */
  position_source: "phone" | "car" | null;
  position_at: string | null;
  ends_at: string | null;
  alert_at: string | null;
  alerted: boolean;
  /** Appareils qui reçoivent les alertes */
  devices: number;
}

type Side = "front_left" | "front_right" | "back_left" | "back_right";

export interface WashPart {
  name: "doors" | "locks" | "windows" | "hood" | "trunk" | "sunroof";
  /** unknown = la voiture ne le dit pas */
  state: "closed" | "open" | "unknown";
  open: Side[];
}

export interface Wash {
  started_at: string;
  /** Passé = lavage fini */
  ends_at: string;
  verdict: "closed" | "open" | "partial" | "stale";
  read_at: string | null;
  /** Ensuite, le relevé est trop vieux. null = il l'est déjà */
  valid_until: string | null;
  parts: WashPart[];
}

export interface VehicleConfig {
  battery_kwh: number;
  price_cents: number;
  home_latitude: number | null;
  home_longitude: number | null;
  weather_enabled: boolean;
  preheat: {
    enabled: boolean;
    /** HH:MM:SS */
    at: string;
    /** 0 = lundi */
    days: number[];
    /** null = quelle que soit la température */
    below_c: number | null;
    only_plugged: boolean;
    temperature: number;
    duration_minutes: number;
    defrost: boolean;
    heated_wheel: boolean;
  };
  low_battery: { enabled: boolean; threshold: number };
  /** Heures en HH:MM:SS */
  off_peak: {
    enabled: boolean;
    start: string;
    end: string;
    departure: string;
    charger_kw: number;
  };
  alert_unlocked: { enabled: boolean; minutes: number };
  /** Sans effet si le préchauffage est désactivé */
  storm: {
    enabled: boolean;
    snow_cm: number;
    advance_minutes: number;
    min_level: number;
    garage_at_home: boolean;
    /** Jour où le préchauffage garde son heure */
    cancelled_on: string | null;
  };
  /** Préchauffe avant un rendez-vous, avec les réglages de preheat */
  agenda: {
    enabled: boolean;
    which: "place" | "keyword" | "all";
    travel_minutes: number;
    /** Heures des rendez-vous sans préchauffage */
    cancelled: string[];
  };
  /** below_c null = tous les soirs, sans météo */
  plug_reminder: {
    enabled: boolean;
    at: string;
    threshold: number;
    below_c: number | null;
    /** Sous un niveau, ou s'il en manque pour demain */
    when: "level" | "tomorrow";
    /** Dire aussi quand ça suffit pour demain */
    also_fine: boolean;
  };
  alert_charge_stopped: boolean;
  /** Batterie qui se vide à l'arrêt */
  alert_standby: boolean;
  alert_not_charging: { enabled: boolean; minutes: number };
  /** Batterie 12 V, seuil en % */
  watch_12v: { enabled: boolean; threshold: number };
  /** Rappels de sécurité. null = modèle ou année fournis par Hyundai */
  recalls: { enabled: boolean; model: string | null; year: number | null };
  /** Dates du rappel des pneus, MM-JJ */
  maintenance: { enabled: boolean; winter_on: string; summer_on: string };
  zones: {
    enabled: boolean;
    places: Zone[];
    /** Sans tenir compte des heures */
    all_day: boolean;
    /** HH:MM:SS */
    start: string;
    end: string;
    /** 0 = lundi; jour où la surveillance commence */
    days: number[];
    paused_until: string | null;
    /** Heure de la sortie déjà vue */
    acknowledged: string | null;
  };
  /** Lectures plus fréquentes chez Hyundai */
  pace: {
    minutes: number;
    awake: boolean;
    /** HH:MM:SS */
    wake_at: string;
    sleep_at: string;
    /** Quand la voiture n'est pas à la maison */
    away: boolean;
    /** Faut-il les deux conditions, ou une seule ? */
    both: boolean;
  };
  /** Délai proposé pour le rappel de stationnement */
  parking_lead_minutes: number;
  destinations: Destination[];
  /** Destination choisie pour une journée précise */
  tomorrow: { day: string; destination: string } | null;
  planner: {
    tesla: boolean;
    top_level: number;
    caution_percent: number;
    /** Départ à préchauffer une fois */
    preheat_for: string | null;
  };
  home_assistant: { allow_unlock: boolean };
  reserve_percent: number;
  /** Voiture à essence comparée; null = non précisé */
  gas_l_per_100_km: number | null;
  gas_price: number | null;
  monthly_report: boolean;
  /** null = positions gardées sans limite */
  position_days: number | null;
}

export interface Zone {
  name: string;
  latitude: number;
  longitude: number;
  radius_m: number;
}

export interface ZoneState {
  /** Zones où se trouve la voiture */
  inside: string[];
  /** Surveillance en cours ou à venir */
  window_start: string | null;
  window_end: string | null;
  exit: { names: string[]; at: string } | null;
  /** 0 = aucune lecture automatique */
  sync_minutes: number;
}

export interface HomeAssistantLink {
  /** Faux : MQTT_HOST est vide dans .env */
  configured: boolean;
  connected: boolean;
  problem: string | null;
}

export interface ReadingPace {
  state: "off" | "usual" | "fast" | "slowed";
  /** Entre deux lectures, en ce moment */
  minutes: number;
  usual_minutes: number;
  /** Retour au rythme habituel après un échec */
  slowed_until: string | null;
}

export interface Destination {
  name: string;
  /** Aller simple */
  distance_km: number;
  /** Aller simple; null = pas encore précisée */
  duration_minutes: number | null;
}

export interface Tomorrow {
  day: string;
  /** null = il manque quelque chose, voir missing */
  verdict: "enough" | "tight" | "plug" | "raise" | "short" | null;
  missing: "level" | "distance" | "consumption" | null;
  level: number | null;
  plugged: boolean;
  morning_level: number | null;
  /** Peut être négatif */
  return_level: number | null;
  reserve_percent: number;
  /** Niveau qu'il faudrait au départ, quand la limite est trop basse */
  charge_to: number | null;
  distance_km: number | null;
  distance_basis: "weekday" | "workdays" | "weekend" | "destination" | null;
  days_known: number | null;
  destination: string | null;
  temperature_c: number | null;
  per_100_km: number | null;
  basis: "temperature" | "recent" | "average" | null;
  /** Apprise des dernières prédictions; 1 = aucune */
  correction: number;
  night_loss: number | null;
  past: {
    day: string;
    distance_km: number;
    energy_kwh: number;
    actual_distance_km: number;
    actual_energy_kwh: number;
  }[];
}

export interface Arrival {
  arrives_at: string;
  /** Négatif = il faudra recharger en route; null = trop peu de données */
  arrival_level: number | null;
  /** À envoyer */
  message: string;
}

export interface TripEstimate {
  /** null = pas assez de données */
  verdict: "enough" | "tight" | "short" | null;
  distance_km: number;
  level: number | null;
  arrival_level: number | null;
  per_100_km: number | null;
  temperature_c: number | null;
  basis: "temperature" | "average" | null;
}

/** Ce qui a été payé à une borne */
export interface PublicChargeWrite {
  at: string;
  cost: number;
  energy_kwh: number | null;
  network: string | null;
  note: string | null;
}

export interface PublicCharge extends PublicChargeWrite {
  id: number;
  /** Type du reçu joint */
  receipt: string | null;
}

/** Numéros des colonnes, à partir de 0. Vide : le serveur les reconnaît. */
export interface ImportChoice {
  start?: number;
  time?: number;
  cost?: number;
  energy?: number;
  place?: number;
  day_first?: boolean;
  utc?: boolean;
  network?: string;
  save?: boolean;
}

export interface ImportLine {
  line: number;
  /** Seules les « new » sont ajoutées */
  state: "new" | "known" | "home" | "conflict" | "skipped";
  reason: string | null;
  at: string | null;
  has_time: boolean;
  cost: number | null;
  energy_kwh: number | null;
  place: string | null;
  /** Correspond à une recharge vue par la voiture */
  detected: boolean;
  by_hand: number | null;
}

export interface ImportReport {
  header: string[];
  example: string[];
  start: number | null;
  time: number | null;
  cost: number | null;
  energy: number | null;
  place: number | null;
  utc: boolean;
  day_first: boolean | null;
  /** Une date qui se lit de deux façons */
  unsure_date: string | null;
  lines: ImportLine[];
  batch: number | null;
}

export interface ChargeSession {
  started_at: string;
  ended_at: string;
  /** null = paiement sans recharge détectée */
  from_level: number | null;
  to_level: number | null;
  energy_kwh: number;
  /** null = maison ou position inconnue */
  at_home: boolean | null;
  /** null = borne publique, coût inconnu */
  cost: number | null;
  charges: PublicCharge[];
}

export interface ChargeShare {
  sessions: number;
  energy_kwh: number;
  cost: number;
  cents_per_kwh: number | null;
}

interface ChargeTotals {
  home: ChargeShare;
  public: ChargeShare;
  /** Bornes publiques sans coût inscrit */
  unknown_sessions: number;
  unknown_energy_kwh: number;
}

export interface ChargeMonth extends ChargeTotals {
  month: string;
  sessions: number;
  energy_kwh: number;
  cost: number;
}

export interface ChargeHistory {
  months: ChargeMonth[];
  sessions: ChargeSession[];
}

export interface ConsumptionHistory {
  distance_km: number;
  energy_kwh: number;
  per_100_km: number | null;
  days: { day: string; temperature_c: number | null }[];
  bands: { label: string; days: number; distance_km: number; per_100_km: number }[];
}

export type EcoCause = "temperature" | "distance" | "heating" | "driving";

/** Écart avec la consommation habituelle, en kWh aux 100 km */
type EcoEffects = Record<EcoCause, number>;

export interface EcoDay {
  day: string;
  distance_km: number;
  per_100_km: number;
  temperature_c: number | null;
  /** 100 = comme d'habitude; null = rien de semblable à comparer */
  score: number | null;
  effects: EcoEffects | null;
  main: EcoCause | null;
}

export interface EcoPeriod {
  start: string;
  days: number;
  scored_days: number;
  /** null = trop peu de journées */
  score: number | null;
  per_100_km: number | null;
  temperature_c: number | null;
  effects: EcoEffects | null;
  main: EcoCause | null;
  advice: EcoCause | null;
}

export interface EnergySplit {
  days: number;
  drivetrain_kwh: number;
  climate_kwh: number;
  accessories_kwh: number;
  battery_care_kwh: number;
  /** Récupérée au freinage */
  regen_kwh: number | null;
}

export interface EcoHistory {
  usual_per_100_km: number | null;
  days_with_temperature: number;
  /** 30 derniers jours */
  recent: EcoPeriod;
  weeks: EcoPeriod[];
  months: EcoPeriod[];
  days: EcoDay[];
  split: EnergySplit | null;
}

export interface MonthlyReport extends ChargeTotals {
  /** AAAA-MM */
  month: string;
  complete: boolean;
  distance_km: number;
  per_100_km: number | null;
  charged_kwh: number;
  /** Sans les recharges publiques à coût inconnu */
  cost: number;
  gas_cost: number | null;
  savings: number | null;
}

/** Latitude, longitude */
type Point = [number, number];

export interface Trip {
  id: number;
  left_after: string;
  arrived_at: string;
  distance_km: number;
  from_level: number | null;
  to_level: number | null;
  energy_kwh: number | null;
  origin: Point | null;
  /** null = position inconnue ou effacée */
  arrival: Point | null;
  at_home: boolean | null;
}

/** Un stationnement : seul le temps débranché, sans climatisation, compte */
export interface StandbyPeriod {
  started_at: string;
  ended_at: string;
  rest_hours: number;
  loss_percent: number;
  loss_kwh: number;
  /** null = moins de 24 heures, trop imprécis */
  percent_per_day: number | null;
  temperature_c: number | null;
  /** Demandés par l'application */
  wakes: number;
  climate: boolean;
  unusual: boolean;
}

export interface StandbyHistory {
  /** Habituel; null = trop peu de données */
  percent_per_day: number | null;
  kwh_per_day: number | null;
  needed_days: number;
  bands: { label: string; percent_per_day: number }[];
  periods: StandbyPeriod[];
}

export interface Battery12V {
  /** low = confirmé par deux relevés; check = un seul; falling = sous la normale */
  state: "ok" | "falling" | "check" | "low" | "unknown";
  level: number | null;
  read_at: string | null;
  /** null = pas encore assez de journées */
  usual: number | null;
  reference_days: number;
  needed_days: number;
  paused: boolean;
  days: { day: string; lowest: number | null }[];
}

export interface PlannedPreheat {
  title: string;
  appointment_at: string;
  departs_at: string;
  preheat_at: string;
  /** covered = un autre préchauffage sert au même départ */
  state: "planned" | "covered" | "cancelled";
}

export interface Agenda {
  /** L'adresse est dans .env */
  configured: boolean;
  read_at: string | null;
  error: string | null;
  /** À heure fixe, dans les sept prochains jours */
  appointments: number;
  planned: PlannedPreheat[];
}

export interface StormPlan {
  /** Jour du préchauffage, pour l'annuler */
  day: string;
  starts_at: string;
  usual_at: string;
  snow_cm: number;
  ice: boolean;
  lowest: number;
}

export interface ChargeAlert {
  level: number;
  /** Moment où la recharge aurait dû commencer */
  expected_at: string;
  /** Un horaire devait la faire partir */
  planned: boolean;
  /** L'horaire réglé dans la voiture a pu être lu */
  schedule_known: boolean;
}

export interface MaintenanceItemWrite {
  name: string;
  every_km: number | null;
  every_months: number | null;
  /** Point de départ, tant que le carnet n'a rien */
  since_on: string;
  since_km: number;
  note: string | null;
}

export interface MaintenanceItem extends MaintenanceItemWrite {
  id: number;
  last_on: string;
  last_km: number;
  due_on: string | null;
  due_km: number | null;
  /** null = odomètre inconnu */
  remaining_km: number | null;
  state: "ok" | "soon" | "late";
  /** Part de l'intervalle écoulée, de 0 à 1 */
  used: number;
}

export type Season = "winter" | "summer" | "all_year";

export interface TireSetWrite {
  name: string;
  season: Season;
  start_km: number;
  retired: boolean;
}

export interface TireSet extends TireSetWrite {
  id: number;
  km: number;
  mounted: boolean;
  /** Dernière pose */
  mounted_on: string | null;
}

export interface EntryWrite {
  item_id: number | null;
  tire_set_id: number | null;
  title: string | null;
  done_on: string;
  odometer_km: number;
  cost: number | null;
  note: string | null;
}

export interface MaintenanceEntry extends EntryWrite {
  id: number;
  title: string;
  /** Type du document joint */
  receipt: string | null;
}

// --- Planificateur de voyage ---
export interface Place {
  name: string;
  latitude: number;
  longitude: number;
}

export interface PlannerState {
  map: {
    name: string;
    /** null = aucune carte */
    built_at: string | null;
    stage: "download" | "build" | "pack" | null;
    percent: number | null;
    error: string | null;
  };
  stations: { configured: boolean; fetched_at: string | null; count: number };
  search: boolean;
}

export interface TripRequest {
  origin: "car" | "home" | { latitude: number; longitude: number };
  destination: { latitude: number; longitude: number };
  start_level: number;
  arrival_level: number;
  /** null = maintenant */
  departs_at: string | null;
}

export interface TripStop {
  name: string;
  address: string;
  latitude: number;
  longitude: number;
  network: string | null;
  plug: "ccs" | "tesla";
  /** null = inconnue, calculée comme 50 kW */
  power_kw: number | null;
  ports: number;
  hours: string | null;
  confirmed_on: string | null;
  km: number;
  after_minutes: number;
  arrival_level: number;
  departure_level: number;
  minutes: number;
  kwh: number;
  /** null = prix inconnu */
  cost: number | null;
  pricing: string | null;
  backup: {
    name: string;
    network: string | null;
    latitude: number;
    longitude: number;
    km: number;
  } | null;
}

export interface TripRoute {
  distance_km: number;
  minutes: number;
  charging_minutes: number;
  cost: number;
  unknown_costs: number;
  arrival_level: number;
  stops: TripStop[];
  shape: [number, number][];
}

export interface TripPlan {
  verdict: "ok" | "impossible" | "no_history";
  distance_km: number;
  minutes: number;
  ferry: boolean;
  start_level: number;
  reserve: number;
  wanted_arrival: number;
  temperature_c: number | null;
  basis: "long_trips" | "temperature" | "average" | null;
  per_100_km: number | null;
  caution_percent: number;
  level_without_stop: number | null;
  level_needed: number | null;
  stuck_after_km: number | null;
  cheapest: TripRoute | null;
  balanced: TripRoute | null;
  stations_at: string;
  map_at: string;
  prices_on: string;
}

/** Parties du dossier de revente */
export type ResaleSection = "kilometres" | "battery" | "charging" | "maintenance" | "recalls";

export interface ResaleChoice {
  section: ResaleSection[];
  vin: boolean;
  receipts: boolean;
}

export interface MaintenanceSuggestion {
  name: string;
  every_km: number;
  every_months: number;
  note: string | null;
}

export interface MaintenanceOverview {
  odometer_km: number | null;
  items: MaintenanceItem[];
  tires: TireSet[];
  tire_change: { to: "winter" | "summer"; state: "soon" | "late" } | null;
  log: MaintenanceEntry[];
  suggestions: MaintenanceSuggestion[];
}

export interface Recall {
  /** AAAA-NNN */
  number: string;
  model: string;
  model_year: number;
  day: string | null;
  system: string | null;
  /** null = détails pas encore reçus */
  issue: string | null;
  note: string | null;
  risk: string | null;
  remedy: string | null;
  url: string;
  replaces: string[];
  replaced_by: string | null;
  /** Cette voiture, selon Hyundai. null = pas encore vérifié */
  answer: "clear" | "to_repair" | "repaired" | null;
  repaired_on: string | null;
}

export interface RecallOverview {
  model: string | null;
  model_year: number | null;
  /** Dernière vérification réussie */
  checked_at: string | null;
  failed: boolean;
  /** Noms en usage, si rien ne correspond à celui de la voiture */
  other_models: string[];
  /** open = un rappel sans réponse; due = plus de six mois */
  vin_check: "open" | "never" | "due" | "ok";
  vin_checked_at: string | null;
  recalls: Recall[];
}

export interface BatteryHealth {
  reference_kwh: number;
  months: {
    month: string;
    windows: number;
    capacity_kwh: number;
    margin_kwh: number;
    percent: number;
  }[];
}

export interface JournalEvent {
  id: number;
  at: string;
  kind: "action" | "alert" | "error";
  message: string;
}
