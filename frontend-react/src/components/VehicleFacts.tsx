import { BatteryMedium, Gauge, MapPin } from "lucide-react";
import { withUnit } from "../format";
import type { VehicleStatus } from "../types";

export function VehicleFacts({ status }: { status: VehicleStatus }) {
  const located = status.latitude != null && status.longitude != null;

  return (
    <dl className="facts">
      <div>
        <dt>
          <Gauge />
          Odomètre
        </dt>
        <dd>{withUnit(status.odometer_km, "km")}</dd>
      </div>
      <div>
        <dt>
          <BatteryMedium />
          Batterie 12 V
        </dt>
        <dd>
          {status.battery_12v_level == null ? (
            withUnit(null, "%")
          ) : (
            <a href="#historique/batterie-12v">{withUnit(status.battery_12v_level, "%")}</a>
          )}
        </dd>
      </div>
      {located && (
        <div>
          <dt>
            <MapPin />
            Position
          </dt>
          <dd>
            <a
              href={`https://www.google.com/maps?q=${status.latitude},${status.longitude}`}
              target="_blank"
              rel="noreferrer"
            >
              Voir sur la carte
            </a>
          </dd>
        </div>
      )}
    </dl>
  );
}
