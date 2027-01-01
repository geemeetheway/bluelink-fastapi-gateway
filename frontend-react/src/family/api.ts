import { createClient } from "../api/client";

export interface FamilyCar {
  name: string;
  battery_level: number | null;
  range_km: number | null;
  charge_limit: number | null;
  is_charging: boolean | null;
  is_plugged: boolean | null;
  remaining_charge_minutes: number | null;
  doors_locked: boolean | null;
  read_at: string;
  latitude: number | null;
  longitude: number | null;
}

export interface FamilyView {
  person: string;
  cars: FamilyCar[];
}

const STORAGE_KEY = "bluelink-family-key";

/** Client séparé : cette clé n'ouvre que la page de la famille. */
const client = createClient();

/** Gardée sur l'appareil : elle ne permet que de lire, et se retire à distance. */
export function loadFamilyKey(): string {
  try {
    return localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

/** Vide : oubliée. */
export function saveFamilyKey(key: string): void {
  try {
    if (key) localStorage.setItem(STORAGE_KEY, key);
    else localStorage.removeItem(STORAGE_KEY);
  } catch {
    // Stockage indisponible : la clé vaut jusqu'au rechargement de la page.
  }
}

/**
 * La clé arrive dans le lien d'invitation, après le # : cette partie de l'adresse
 * n'est jamais envoyée au serveur. On la range, puis on l'enlève de la barre d'adresse.
 */
export function takeInvitation(): string {
  const [, key] = /^#famille\/([\w-]+)$/.exec(window.location.hash) ?? [];
  if (!key) return "";
  saveFamilyKey(key);
  window.history.replaceState(null, "", "#famille");
  return key;
}

export const getFamily = async (key: string) =>
  (await client.get<FamilyView>("/family", { headers: { "X-API-Key": key } })).data;
