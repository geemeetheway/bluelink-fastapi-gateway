export const KINDS = {
  read: "Lecture",
  wake: "Réveil de la voiture",
  command: "Commande",
  login: "Connexion",
  action: "Automatisation",
  alert: "Alerte",
  error: "Erreur",
} as const;

export type EntryKind = keyof typeof KINDS;

export interface JournalEntry {
  id: string;
  at: string;
  kind: EntryKind;
  vehicle_id: number | null;
  name: string | null;
  message: string | null;
  source: "manual" | "auto" | "home" | null;
  result: "success" | "failed" | "pending" | "unknown" | null;
  duration_ms: number | null;
}

export interface JournalPage {
  entries: JournalEntry[];
  next_before: string | null;
}

export interface JournalFilters {
  /** Vide : tout */
  kinds: EntryKind[];
  failed: boolean;
  /** AAAA-MM-JJ, ou vide */
  since: string;
  until: string;
}

export interface Health {
  verdict: "ok" | "warn" | "down";
  problems: string[];
  mode: "mock" | "python";
  connected: boolean;
  last_success_at: string | null;
  car_reported_at: string | null;
  next_read_at: string | null;
  sync_minutes: number;
  started_at: string;
  errors_24h: number;
  recent_errors: JournalEntry[];
}

type Counter = "reads" | "wakes" | "commands";

export type ActivityDay = { day: string } & Record<Counter | `${Counter}_failed`, number>;

export interface Activity {
  days: ActivityDay[];
  average_wake_ms: number | null;
  average_command_ms: number | null;
}

export interface CarDay {
  day: string;
  battery_12v: number | null;
  charged_kwh: number;
  cost: number;
  distance_km: number;
  per_100_km: number | null;
}

export interface AdminVehicle {
  id: number;
  nickname: string | null;
  vin_end: string | null;
  linked: boolean;
  is_active: boolean;
  readings: number;
  first_reading_at: string | null;
}

export interface Device {
  id: number;
  label: string;
  service: string;
  created_at: string | null;
  last_sent_at: string | null;
}

export interface FamilyAccess {
  id: number;
  name: string;
  show_position: boolean;
  created_at: string;
  last_used_at: string | null;
}

/** En jours; null = sans limite */
export interface Retention {
  operations_days: number | null;
  events_days: number | null;
  readings_days: number | null;
}
