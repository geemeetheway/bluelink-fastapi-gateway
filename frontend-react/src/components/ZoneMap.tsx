import L from "leaflet";
import { useEffect, useRef } from "react";
import { createMap, fit } from "../map";
import type { Zone } from "../types";

interface Props {
  zones: Zone[];
  car: [number, number] | null;
  /** Nul quand on ne peut plus ajouter de zone */
  onPick: ((latitude: number, longitude: number) => void) | null;
}

export default function ZoneMap({ zones, car, onPick }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);

  useEffect(() => {
    const created = createMap(container.current!);
    // Le sud du Québec, tant qu'il n'y a rien à montrer
    created.setView([47, -72], 6);
    map.current = created;
    return () => {
      created.remove();
      map.current = null;
    };
  }, []);

  useEffect(() => {
    if (!map.current) return;
    const layer = L.featureGroup();
    const bounds = L.latLngBounds([]);
    for (const { name, latitude, longitude, radius_m } of zones) {
      const center = L.latLng(latitude, longitude);
      bounds.extend(center.toBounds(radius_m * 2));
      L.circle(center, {
        className: "zone",
        radius: radius_m,
        interactive: false,
      })
        // Le nom vient de l'utilisateur : du texte, pas du HTML.
        .bindTooltip(Object.assign(document.createElement("span"), { textContent: name }), {
          permanent: true,
          direction: "center",
        })
        .addTo(layer);
    }
    if (car) {
      bounds.extend(car);
      L.circleMarker(car, { className: "stop", radius: 8 })
        .bindPopup("La voiture")
        .addTo(layer);
    }
    layer.addTo(map.current);
    fit(map.current, bounds);
    return () => {
      layer.remove();
    };
  }, [zones, car]);

  useEffect(() => {
    const current = map.current;
    if (!current || !onPick) return;
    const pick = ({ latlng }: L.LeafletMouseEvent) => onPick(latlng.lat, latlng.lng);
    current.on("click", pick);
    return () => {
      current.off("click", pick);
    };
  }, [onPick]);

  return <div ref={container} className="map" role="region" aria-label="Carte des zones" />;
}
