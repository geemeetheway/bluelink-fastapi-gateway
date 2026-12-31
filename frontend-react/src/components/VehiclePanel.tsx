import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getLatestStatus, refreshStatus } from "../api/gateway";
import type { Vehicle, VehicleStatus } from "../types";
import { CommandsCard } from "./CommandsCard";
import { StatusCard } from "./StatusCard";

interface Props {
  vehicle: Vehicle;
  connected: boolean;
  onError: (error: unknown) => void;
}

/** À monter avec key={vehicle.id} : changer de véhicule repart à neuf. */
export function VehiclePanel({ vehicle, connected, onError }: Props) {
  const [status, setStatus] = useState<VehicleStatus | null>(null);
  const [reading, setReading] = useState<"server" | "car" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getLatestStatus(vehicle.id)
      .then((latest) => !cancelled && setStatus((current) => current ?? latest))
      .catch((cause) => !cancelled && setError(errorMessage(cause)));
    return () => {
      cancelled = true;
    };
  }, [vehicle.id]);

  async function refresh(wakeCar: boolean) {
    setReading(wakeCar ? "car" : "server");
    setError(null);
    try {
      setStatus(await refreshStatus(vehicle.id, wakeCar));
    } catch (cause) {
      setError(errorMessage(cause));
      onError(cause);
    } finally {
      setReading(null);
    }
  }

  return (
    <>
      {error && <p className="error card">{error}</p>}
      <StatusCard
        status={status}
        connected={connected}
        reading={reading}
        onRefresh={(wakeCar) => void refresh(wakeCar)}
      />
      {connected && vehicle.external_id && (
        <CommandsCard
          vehicleId={vehicle.id}
          status={status}
          onDone={() => void refresh(false)}
          onError={onError}
        />
      )}
    </>
  );
}
