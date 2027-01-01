import type {
  Battery12V,
  BatteryHealth,
  ChargeHistory,
  ConsumptionHistory,
  JournalEvent,
  MonthlyReport,
  Recall,
  RecallOverview,
  Trip,
  TripEstimate,
  VehicleConfig,
} from "../types";
import { client, downloadFrom } from "./client";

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

export const getBattery12V = async (id: number) =>
  (await client.get<Battery12V>(`${vehicle(id)}/history/battery-12v`)).data;

export const getRecalls = async (id: number) =>
  (await client.get<RecallOverview>(`${vehicle(id)}/recalls`)).data;

export const checkRecalls = async (id: number) =>
  (
    await client.post<RecallOverview>(`${vehicle(id)}/recalls/check`, null, {
      timeout: 90_000,
    })
  ).data;

export const confirmVinCheck = async (id: number) =>
  (await client.post<RecallOverview>(`${vehicle(id)}/recalls/vin-check`)).data;

export const answerRecall = async (
  id: number,
  number: string,
  answer: Recall["answer"],
  repairedOn?: string,
) =>
  (
    await client.put<RecallOverview>(`${vehicle(id)}/recalls/${number}`, {
      answer,
      repaired_on: repairedOn ?? null,
    })
  ).data;

export const getReports = async (id: number) =>
  (await client.get<MonthlyReport[]>(`${vehicle(id)}/reports`)).data;

export const getTrips = async (id: number, days: number) =>
  (await client.get<Trip[]>(`${vehicle(id)}/trips`, { params: { days } })).data;

export const deleteTrip = (id: number, tripId: number) =>
  client.delete(`${vehicle(id)}/trips/${tripId}`);

export const deleteAllTrips = (id: number) => client.delete(`${vehicle(id)}/trips`);

export const exportTrips = (id: number) =>
  downloadFrom(client, `${vehicle(id)}/trips/export`, "trajets.csv");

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
