import type { Place, PlannerState, TripPlan, TripRequest } from "../types";
import { client } from "./client";

export const getPlanner = async () => (await client.get<PlannerState>("/planner")).data;

export const prepareMap = async () => (await client.post<PlannerState>("/planner/map")).data;

/** Arrête la préparation en cours; sinon, efface la carte. */
export const removeMap = async () => (await client.delete<PlannerState>("/planner/map")).data;

export const searchPlaces = async (text: string) =>
  (await client.post<Place[]>("/planner/places", { text })).data;

export const planTrip = async (vehicleId: number, request: TripRequest) =>
  (
    await client.post<TripPlan>(`/vehicles/${vehicleId}/trip-plan`, request, {
      // La première fois, la liste des bornes se télécharge aussi.
      timeout: 120_000,
    })
  ).data;
