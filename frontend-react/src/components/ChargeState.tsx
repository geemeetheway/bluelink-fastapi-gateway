import { BatteryCharging, Plug, Unplug } from "lucide-react";
import { duration } from "../format";
import type { VehicleStatus } from "../types";

type Charge = Pick<VehicleStatus, "is_charging" | "is_plugged" | "remaining_charge_minutes">;

export function ChargeState({ status }: { status: Charge | null }) {
  if (!status) return null;
  if (status.is_charging) {
    const left = status.remaining_charge_minutes;
    return (
      <p className="charge-state charging">
        <BatteryCharging />
        En recharge{left ? `, encore ${duration(left)}` : ""}
      </p>
    );
  }
  if (status.is_plugged == null) return null;
  return (
    <p className="charge-state">
      {status.is_plugged ? <Plug /> : <Unplug />}
      {status.is_plugged ? "Branchée, en attente" : "Débranchée"}
    </p>
  );
}
