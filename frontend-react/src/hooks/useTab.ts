import { useSyncExternalStore } from "react";

export const TABS = ["voiture", "historique", "automatisations"] as const;
export type Tab = (typeof TABS)[number];

function subscribe(onChange: () => void) {
  window.addEventListener("hashchange", onChange);
  return () => window.removeEventListener("hashchange", onChange);
}

function current(): Tab {
  const name = window.location.hash.slice(1);
  return TABS.find((tab) => tab === name) ?? "voiture";
}

/** Écran affiché, gardé dans l'adresse : le bouton Retour du téléphone fonctionne. */
export const useTab = () => useSyncExternalStore(subscribe, current);
