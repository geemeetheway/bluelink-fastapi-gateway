import axios, { type AxiosInstance, type AxiosRequestConfig } from "axios";

const STORAGE_KEY = "bluelink-api-key";

export function loadApiKey(): string {
  try {
    return sessionStorage.getItem(STORAGE_KEY) ?? localStorage.getItem(STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

/**
 * Par défaut, la clé disparaît quand on ferme l'onglet. Avec `remember`, elle
 * reste sur l'appareil.
 */
export function saveApiKey(key: string, remember = false): void {
  client.defaults.headers.common["X-API-Key"] = key;
  try {
    forgetStoredKey();
    (remember ? localStorage : sessionStorage).setItem(STORAGE_KEY, key);
  } catch {
    // Stockage indisponible : la clé vaut jusqu'au rechargement de la page.
  }
}

export function clearApiKey(): void {
  client.defaults.headers.common["X-API-Key"] = "";
  try {
    forgetStoredKey();
  } catch {
    // Rien n'était enregistré.
  }
}

function forgetStoredKey() {
  sessionStorage.removeItem(STORAGE_KEY);
  localStorage.removeItem(STORAGE_KEY);
}

// En développement, Vite sert la page et l'API est ailleurs. Une fois compilée,
// la page est servie par l'API elle-même : même adresse.
const DEFAULT_BASE_URL = import.meta.env.DEV ? "http://localhost:8000/api/v1" : "/api/v1";

// Le réveil de la voiture peut prendre plus d'une minute.
export function createClient(): AxiosInstance {
  return axios.create({
    baseURL: import.meta.env.VITE_API_BASE_URL ?? DEFAULT_BASE_URL,
    timeout: 120_000,
  });
}

export const client = createClient();
client.defaults.headers.common["X-API-Key"] = loadApiKey();

/** La clé d'accès voyage dans un en-tête : un simple lien ne suffirait pas. */
export async function downloadFrom(
  source: AxiosInstance,
  url: string,
  filename: string,
  options?: AxiosRequestConfig,
): Promise<void> {
  const { data } = await source.get<Blob>(url, { ...options, responseType: "blob" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = filename;
  link.click();
  // Laisse au navigateur le temps de lire le fichier.
  window.setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
}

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
