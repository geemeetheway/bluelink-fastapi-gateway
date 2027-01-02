import type { TripStop } from "./types";

/** Application d'un réseau qui montre les bornes libres en ce moment */
export interface StationApp {
  name: string;
  link: string;
}

interface Known {
  name: string;
  /** Nom connu du widget Android : voir Apps.java */
  id: string;
  android: string;
  ios: string;
  site: string;
}

const CIRCUIT: Known = {
  name: "Circuit électrique",
  id: "circuit-electrique",
  android: "com.addenergie.circuitelectrique",
  ios: "https://apps.apple.com/ca/app/id872684629",
  site: "https://www.lecircuitelectrique.com/trouver-une-borne",
};
const TESLA: Known = {
  name: "Tesla",
  id: "tesla",
  android: "com.teslamotors.tesla",
  ios: "https://apps.apple.com/ca/app/id582007913",
  site: "https://www.tesla.com/findus",
};

export function stationApp(stop: TripStop): StationApp | null {
  const network = (stop.network ?? "").normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
  const known = network.startsWith("tesla")
    ? TESLA
    : network.includes("circuit electrique")
      ? CIRCUIT
      : null;
  return known && { name: known.name, link: link(known) };
}

/**
 * Une page ne peut ni savoir si une application est installée, ni en ouvrir une qui n'a
 * rien prévu pour ça. Sur Android, notre widget le fait pour elle; sans lui, le Play Store
 * s'ouvre, avec son bouton « Ouvrir ».
 */
function link({ id, android, ios, site }: Known): string {
  const agent = navigator.userAgent;
  if (/Android/i.test(agent)) {
    const store = `https://play.google.com/store/apps/details?id=${android}`;
    return (
      `intent://ouvrir/${id}#Intent;scheme=widgetauto;` +
      "package=com.geemeetheway.bluelinkwidget;" +
      `S.browser_fallback_url=${encodeURIComponent(store)};end`
    );
  }
  return /iPhone|iPad|iPod/i.test(agent) ? ios : site;
}

/** Google Maps montre les bornes de Tesla libres en ce moment. */
export const onGoogleMaps = (stop: TripStop) =>
  `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(
    `Tesla Supercharger, ${stop.address || `${stop.latitude},${stop.longitude}`}`,
  )}`;
