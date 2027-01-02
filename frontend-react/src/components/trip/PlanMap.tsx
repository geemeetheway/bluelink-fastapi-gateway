import L from "leaflet";
import { useEffect, useRef } from "react";
import { createMap, fit } from "../../map";
import type { TripRoute } from "../../types";

/** Chargé seulement à la demande : les images de la carte viennent d'OpenStreetMap. */
export default function PlanMap({ route }: { route: TripRoute }) {
  const container = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const map = createMap(container.current!);
    const layer = L.featureGroup().addTo(map);
    const line = L.polyline(route.shape, { className: "leg route", interactive: false });
    line.addTo(layer);
    route.stops.forEach(({ latitude, longitude, name }, index) => {
      L.circleMarker([latitude, longitude], { className: "stop", radius: 10 })
        .bindPopup(
          Object.assign(document.createElement("span"), {
            textContent: `${index + 1}. ${name}`,
          }),
        )
        .addTo(layer);
    });
    for (const end of [route.shape[0], route.shape.at(-1)!]) {
      L.circleMarker(end, { className: "stop origin", radius: 7, interactive: false }).addTo(
        layer,
      );
    }
    fit(map, layer.getBounds());
    return () => {
      map.remove();
    };
  }, [route]);

  return <div ref={container} className="map" role="region" aria-label="Carte du trajet" />;
}
