import type {
  BatteryHealth,
  ChargeHistory,
  ConsumptionHistory,
  JournalEvent,
  MonthlyReport,
  Trip,
  TripEstimate,
  VehicleConfig,
} from "../types";
import { client } from "./client";

const vehicle = (id: number) => `/vehicles/${id}`;

export const getCharges = async (id: number, days: number) =>
  (await client.get<ChargeHistory>(`${vehicle(id)}/history/charges`, { params: { days } }))
    .data;

export const getConsumption = async (id: number, days: number) =>
  (
    await client.get<ConsumptionHistory>(`${vehicle(id)}/history/consumption`, {
      params: { days },
    })
  ).data;

export const getBattery = async (id: number) =>
  (await client.get<BatteryHealth>(`${vehicle(id)}/history/battery`)).data;

export const getReports = async (id: number) =>
  (await client.get<MonthlyReport[]>(`${vehicle(id)}/reports`)).data;

export const getTrips = async (id: number, days: number) =>
  (await client.get<Trip[]>(`${vehicle(id)}/trips`, { params: { days } })).data;

export const deleteTrip = (id: number, tripId: number) =>
  client.delete(`${vehicle(id)}/trips/${tripId}`);

export const deleteAllTrips = (id: number) => client.delete(`${vehicle(id)}/trips`);

export const exportTrips = (id: number) =>
  download(`${vehicle(id)}/trips/export`, "trajets.csv");

/** La clé d'accès voyage dans un en-tête : un simple lien ne suffirait pas. */
async function download(url: string, filename: string): Promise<void> {
  const { data } = await client.get<Blob>(url, { responseType: "blob" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = filename;
  link.click();
  // Laisse au navigateur le temps de lire le fichier.
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

export const getTripEstimate = async (id: number, distanceKm: number) =>
  (
    await client.get<TripEstimate>(`${vehicle(id)}/trip-estimate`, {
      params: { distance_km: distanceKm },
    })
  ).data;

export const getEvents = async (id: number) =>
  (await client.get<JournalEvent[]>(`${vehicle(id)}/events`)).data;

export const getSettings = async (id: number) =>
  (await client.get<VehicleConfig>(`${vehicle(id)}/settings`)).data;

export const saveSettings = async (id: number, config: VehicleConfig) =>
  (await client.put<VehicleConfig>(`${vehicle(id)}/settings`, config)).data;

export const setHomeHere = async (id: number) =>
  (await client.post<VehicleConfig>(`${vehicle(id)}/settings/home`)).data;

export const getPushKey = async () =>
  (await client.get<{ key: string }>("/push/key")).data.key;

export const addPushSubscription = (subscription: PushSubscriptionJSON) =>
  client.post("/push/subscriptions", {
    endpoint: subscription.endpoint,
    keys: subscription.keys,
  });

export const removePushSubscription = (endpoint: string) =>
  client.post("/push/subscriptions/remove", { endpoint });

export const sendTestAlert = async () =>
  (await client.post<{ sent: number }>("/push/test")).data.sent;
