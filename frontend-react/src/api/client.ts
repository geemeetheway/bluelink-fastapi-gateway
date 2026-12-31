import axios from "axios";

const STORAGE_KEY = "bluelink-api-key";

/** La clé reste dans l'onglet : elle disparaît quand on le ferme. */
export function loadApiKey(): string {
  try {
    return sessionStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export function saveApiKey(key: string): void {
  client.defaults.headers.common["X-API-Key"] = key;
  try {
    sessionStorage.setItem(STORAGE_KEY, key);
  } catch {
    // Stockage indisponible : la clé vaut jusqu'au rechargement de la page.
  }
}

// Le réveil de la voiture peut prendre plus d'une minute.
export const client = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1",
  timeout: 120_000,
});
client.defaults.headers.common["X-API-Key"] = loadApiKey();

export function httpStatus(error: unknown): number | undefined {
  return axios.isAxiosError(error) ? error.response?.status : undefined;
}

export function errorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detail: unknown = error.response?.data?.detail;
    if (typeof detail === "string") return detail;
    if (error.response?.status === 422) return "Valeur refusée par l'API.";
    if (!error.response) return "L'API ne répond pas. Est-elle démarrée ?";
    return `Erreur ${error.response.status} de l'API.`;
  }
  return error instanceof Error ? error.message : "Erreur inconnue.";
}
