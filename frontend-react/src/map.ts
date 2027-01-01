import "leaflet/dist/leaflet.css";
import L from "leaflet";

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const CREDIT =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>';

/** À importer seulement dans un écran chargé à la demande. */
export function createMap(container: HTMLElement): L.Map {
  const map = L.map(container, { zoomControl: false });
  map.attributionControl.setPrefix(false);
  L.control.zoom({ zoomInTitle: "Agrandir", zoomOutTitle: "Réduire" }).addTo(map);
  L.tileLayer(TILES, { maxZoom: 19, attribution: CREDIT }).addTo(map);
  return map;
}

export function fit(map: L.Map, bounds: L.LatLngBounds): void {
  if (bounds.isValid()) {
    map.fitBounds(bounds, { padding: [32, 32], maxZoom: 15, animate: false });
  }
}
