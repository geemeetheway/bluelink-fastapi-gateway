import { createClient, downloadFrom } from "../api/client";
import type {
  Activity,
  AdminVehicle,
  CarDay,
  Device,
  FamilyAccess,
  Health,
  JournalFilters,
  JournalPage,
  Retention,
} from "./types";

const STORAGE_KEY = "bluelink-admin-key";

/** Client séparé : la clé d'administration ne sert jamais aux écrans de tous les jours. */
const client = createClient();

export function loadAdminKey(): string {
  try {
    return sessionStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

/** Jamais conservée après la fermeture de l'onglet. Vide : oubliée. */
export function saveAdminKey(key: string): void {
  client.defaults.headers.common["X-API-Key"] = key;
  try {
    if (key) sessionStorage.setItem(STORAGE_KEY, key);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Stockage indisponible : la clé vaut jusqu'au rechargement de la page.
  }
}

client.defaults.headers.common["X-API-Key"] = loadAdminKey();

export const getHealth = async () => (await client.get<Health>("/admin/health")).data;

export const getActivity = async (days: number) =>
  (await client.get<Activity>("/admin/activity", { params: { days } })).data;

export const getCarDays = async (id: number, days: number) =>
  (await client.get<CarDay[]>(`/admin/vehicles/${id}/days`, { params: { days } })).data;

export async function getJournal(
  filters: JournalFilters,
  before?: string | null,
): Promise<JournalPage> {
  const params = new URLSearchParams();
  filters.kinds.forEach((kind) => params.append("kind", kind));
  if (filters.failed) params.set("failed", "true");
  if (filters.since) params.set("since", filters.since);
  if (filters.until) params.set("until", filters.until);
  if (before) params.set("before", before);
  return (await client.get<JournalPage>("/admin/journal", { params })).data;
}

export const getVehicles = async () =>
  (await client.get<AdminVehicle[]>("/admin/vehicles")).data;

export const updateVehicle = async (
  id: number,
  changes: { nickname?: string; is_active?: boolean },
) => (await client.patch<AdminVehicle[]>(`/admin/vehicles/${id}`, changes)).data;

export const deleteVehicle = (id: number) => client.delete(`/admin/vehicles/${id}`);

export const getDevices = async () => (await client.get<Device[]>("/admin/devices")).data;

export const deleteDevice = (id: number) => client.delete(`/admin/devices/${id}`);

export const getFamilyAccess = async () =>
  (await client.get<FamilyAccess[]>("/admin/family")).data;

/** La clé n'est donnée que par cette réponse. */
export const addFamilyAccess = async (name: string) =>
  (await client.post<FamilyAccess & { key: string }>("/admin/family", { name })).data;

export const sharePosition = (id: number, show_position: boolean) =>
  client.patch(`/admin/family/${id}`, { show_position });

export const deleteFamilyAccess = (id: number) => client.delete(`/admin/family/${id}`);

export const getRetention = async () => (await client.get<Retention>("/admin/retention")).data;

export const saveRetention = async (retention: Retention) =>
  (await client.put<Retention>("/admin/retention", retention)).data;

export const exportAll = () => downloadFrom(client, "/admin/export", "bluelink-donnees.zip");
