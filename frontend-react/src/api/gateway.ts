import type {
  CodeMethod,
  CommandPath,
  CommandResult,
  Connection,
  Vehicle,
  VehicleStatus,
  Spoken,
} from "../types";
import { client, httpStatus } from "./client";

export const getConnection = async () => (await client.get<Connection>("/bluelink")).data;

export const login = async () => (await client.post<Connection>("/bluelink/login")).data;

export const sendCode = (method: CodeMethod) => client.post("/bluelink/code/send", { method });

export const verifyCode = async (code: string) =>
  (await client.post<Connection>("/bluelink/code/verify", { code })).data;

export const listVehicles = async () => (await client.get<Vehicle[]>("/vehicles")).data;

export const importVehicles = async () =>
  (await client.post<Vehicle[]>("/bluelink/vehicles/import")).data;

export async function getLatestStatus(vehicleId: number): Promise<VehicleStatus | null> {
  try {
    return (await client.get<VehicleStatus>(`/vehicles/${vehicleId}/status/latest`)).data;
  } catch (error) {
    if (httpStatus(error) === 404) return null; // jamais lu
    throw error;
  }
}

export const refreshStatus = async (vehicleId: number, wakeCar = false) =>
  (
    await client.post<VehicleStatus>(`/vehicles/${vehicleId}/status/refresh`, null, {
      params: { wake_car: wakeCar },
    })
  ).data;

export const sendCommand = async (vehicleId: number, path: CommandPath, options?: object) =>
  (await client.post<CommandResult>(`/vehicles/${vehicleId}/commands/${path}`, options)).data;

const POLL_INTERVAL_MS = 3_000;
const POLL_ATTEMPTS = 40;

/** Suit la commande jusqu'à la réponse de la voiture, pendant environ deux minutes. */
export async function waitForCommand(vehicleId: number, actionId: string) {
  for (let attempt = 0; attempt < POLL_ATTEMPTS; attempt++) {
    const url = `/vehicles/${vehicleId}/commands/${encodeURIComponent(actionId)}`;
    const { state } = (await client.get<CommandResult>(url)).data;
    if (state !== "pending") return state;
    await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS));
  }
  return "unknown" as const;
}

/** La réponse arrive une fois la commande confirmée par la voiture. */
export const say = async (text: string, vehicleId: number) =>
  (await client.post<Spoken>("/assistant/say", { text, vehicle_id: vehicleId })).data;
