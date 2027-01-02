import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getLatestStatus, refreshStatus } from "../api/gateway";
import { useCommand } from "../hooks/useCommand";
import { usePullDown } from "../hooks/usePullDown";
import { useSettings } from "../hooks/useSettings";
import { canListen } from "../hooks/useSpeech";
import { useRoute } from "../hooks/useTab";
import type { Vehicle, VehicleStatus } from "../types";
import { AgendaNotice } from "./AgendaNotice";
import { AutomationScreen } from "./AutomationScreen";
import { ChargeAlert } from "./ChargeAlert";
import { ChargePanel } from "./ChargePanel";
import { ClimatePanel } from "./ClimatePanel";
import { CommandStatus } from "./CommandStatus";
import { DoorsPanel } from "./DoorsPanel";
import { ErrorMessage } from "./ErrorMessage";
import { HistoryScreen } from "./HistoryScreen";
import { Notices } from "./Notices";
import { ParkingPanel } from "./ParkingPanel";
import { StormNotice } from "./StormNotice";
import { TabBar } from "./TabBar";
import { TomorrowPanel } from "./TomorrowPanel";
import { TripPanel } from "./TripPanel";
import { TripScreen } from "./trip/TripScreen";
import { VehicleFacts } from "./VehicleFacts";
import { VehicleHero } from "./VehicleHero";
import { VoicePanel } from "./VoicePanel";
import { WakeIndicator } from "./WakeIndicator";
import { WashPanel } from "./WashPanel";
import { ZoneNotice } from "./ZoneNotice";

interface Props {
  vehicle: Vehicle;
  connected: boolean;
  onError: (error: unknown) => void;
}

/** À monter avec key={vehicle.id} : changer de véhicule repart à neuf. */
export function VehiclePanel({ vehicle, connected, onError }: Props) {
  const [status, setStatus] = useState<VehicleStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [reading, setReading] = useState<"server" | "car" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { tab, section } = useRoute();
  const settings = useSettings(vehicle.id);
  const command = useCommand(vehicle.id, () => void refresh(false), onError);

  useEffect(() => {
    let cancelled = false;
    getLatestStatus(vehicle.id)
      .then((latest) => !cancelled && setStatus((current) => current ?? latest))
      .catch((cause) => !cancelled && setError(errorMessage(cause)))
      .finally(() => !cancelled && setLoading(false));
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

  /** Dernier relevé enregistré, sans rien demander à Hyundai */
  function showLatest() {
    getLatestStatus(vehicle.id).then(setStatus, () => undefined);
  }

  // Une alerte ramène souvent à une page ouverte depuis des heures.
  useEffect(() => {
    const onVisible = () => {
      if (document.visibilityState !== "visible") return;
      getLatestStatus(vehicle.id).then(setStatus, () => undefined);
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [vehicle.id]);

  /** Un relevé frais aide à reconnaître un départ. S'il manque, rien de grave. */
  function readQuietly() {
    refreshStatus(vehicle.id).then(setStatus, () => undefined);
  }

  const canRead = connected && vehicle.external_id !== null;
  const pullable = canRead && reading === null && tab === "voiture";
  const distance = usePullDown(pullable, () => void refresh(true));

  return (
    <>
      <TabBar current={tab} />
      <WakeIndicator distance={distance} waking={reading === "car"} />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {tab === "voiture" && (
        <>
          <ZoneNotice
            vehicleId={vehicle.id}
            status={status}
            settings={settings}
            onWake={canRead && reading === null ? () => void refresh(true) : null}
            onStale={showLatest}
          />
          {canRead && <ChargeAlert vehicleId={vehicle.id} status={status} command={command} />}
          <StormNotice vehicleId={vehicle.id} settings={settings} />
          <AgendaNotice vehicleId={vehicle.id} settings={settings} />
          <Notices vehicleId={vehicle.id} />
          <VehicleHero
            status={status}
            loading={loading}
            canRead={canRead}
            reading={reading}
            onRefresh={(wakeCar) => void refresh(wakeCar)}
          />
          {canRead && (
            <div className="controls">
              <DoorsPanel locked={status?.doors_locked ?? null} command={command} />
              <ParkingPanel
                vehicleId={vehicle.id}
                status={status}
                settings={settings}
                focused={section === "stationnement"}
                onNoted={readQuietly}
              />
              {canListen && (
                <VoicePanel
                  vehicleId={vehicle.id}
                  command={command}
                  onDone={() => void refresh(false)}
                />
              )}
              <ClimatePanel on={status?.climate_on ?? null} command={command} />
              <ChargePanel status={status} command={command} />
              <TripPanel
                vehicleId={vehicle.id}
                level={status?.battery_level ?? null}
                settings={settings}
                command={command}
              />
              <TomorrowPanel
                vehicleId={vehicle.id}
                status={status}
                settings={settings}
                focused={section === "demain"}
              />
              <WashPanel
                vehicleId={vehicle.id}
                status={status}
                settings={settings}
                waking={reading === "car"}
                onWake={() => void refresh(true)}
                focused={section === "lave-auto"}
              />
            </div>
          )}
          {status && <VehicleFacts status={status} />}
        </>
      )}
      {tab === "historique" && (
        <HistoryScreen vehicle={vehicle} settings={settings} section={section} />
      )}
      {tab === "automatisations" && (
        <AutomationScreen vehicleId={vehicle.id} status={status} settings={settings} />
      )}
      {tab === "voyage" && (
        <TripScreen
          vehicleId={vehicle.id}
          status={status}
          settings={settings}
          command={canRead ? command : null}
        />
      )}
      <CommandStatus notice={command.notice} onDismiss={command.dismiss} />
    </>
  );
}
