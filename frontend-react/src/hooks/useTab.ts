import { useSyncExternalStore } from "react";

export const TABS = ["voiture", "historique", "automatisations", "voyage"] as const;
export type Tab = (typeof TABS)[number];

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

/**
 * Écran et section affichés, gardés dans l'adresse (#historique/batterie) : le
 * bouton Retour du téléphone fonctionne.
 */
export function useRoute(): { tab: Tab; section: string } {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  const [name, section = ""] = hash.slice(1).split("/");
  return { tab: TABS.find((tab) => tab === name) ?? "voiture", section };
}
