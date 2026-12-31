import "leaflet/dist/leaflet.css";
import L from "leaflet";
import { useEffect, useRef } from "react";
import { fullDate } from "../../format";
import type { Trip } from "../../types";

interface Props {
  trips: Trip[];
  /** Trajet à montrer; sinon, tous les arrêts */
  selected: Trip | null;
}

const TILES = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const CREDIT =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap</a>';

/** Regroupe les arrivées à moins d'une centaine de mètres. */
function findStops(trips: Trip[]): Trip[][] {
  const stops = new Map<string, Trip[]>();
  for (const trip of trips) {
    if (!trip.arrival) continue;
    const key = trip.arrival.map((degrees) => degrees.toFixed(3)).join();
    stops.set(key, [...(stops.get(key) ?? []), trip]);
  }
  return [...stops.values()];
}

function describe([latest, ...others]: Trip[]): string {
  const count = others.length + 1;
  return count === 1
    ? `Arrivée le ${fullDate(latest.arrived_at)}`
    : `${count} arrivées, la dernière le ${fullDate(latest.arrived_at)}`;
}

/** Chargé seulement à la demande : les images de la carte viennent d'OpenStreetMap. */
export default function TripMap({ trips, selected }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);

  useEffect(() => {
    const created = L.map(container.current!, { zoomControl: false });
    created.attributionControl.setPrefix(false);
    L.control.zoom({ zoomInTitle: "Agrandir", zoomOutTitle: "Réduire" }).addTo(created);
    L.tileLayer(TILES, { maxZoom: 19, attribution: CREDIT }).addTo(created);
    map.current = created;
    return () => {
      created.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    if (!map.current) return;
    const layer = L.featureGroup();
    const shown = selected ? [selected] : trips;
    if (selected?.origin && selected.arrival) {
      // D'abord la ligne : les points restent au-dessus et réagissent au toucher.
      L.polyline([selected.origin, selected.arrival], {
        className: "leg",
        interactive: false,
      }).addTo(layer);
      L.circleMarker(selected.origin, { className: "stop origin", radius: 7 })
        .bindPopup("Départ")
        .addTo(layer);
    }
    for (const stop of findStops(shown)) {
      L.circleMarker(stop[0].arrival!, {
        className: "stop",
        radius: Math.min(8 + Math.sqrt(stop.length), 16),
      })
        .bindPopup(describe(stop))
        .addTo(layer);
    }
    layer.addTo(map.current);
    const bounds = layer.getBounds();
    if (bounds.isValid()) {
      map.current.fitBounds(bounds, { padding: [32, 32], maxZoom: 15, animate: false });
    }
    // Le trajet choisi peut être bien plus bas dans la liste.
    if (selected) container.current?.scrollIntoView({ block: "nearest" });
    return () => {
      layer.remove();
    };
  }, [trips, selected]);

  return <div ref={container} className="map" role="region" aria-label="Carte des arrêts" />;
}
