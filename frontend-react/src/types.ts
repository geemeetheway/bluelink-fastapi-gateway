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

export type CommandPath =
  | "lock"
  | "unlock"
  | "climate/start"
  | "climate/stop"
  | "charge/start"
  | "charge/stop"
  | "charge/limits";
