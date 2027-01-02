import { useEffect, useRef, useState } from "react";
import type { Settings } from "../hooks/useSettings";
import type { Vehicle } from "../types";
import { Battery12VSection } from "./history/Battery12VSection";
import { BatterySection } from "./history/BatterySection";
import { ChargesSection } from "./history/ChargesSection";
import { ConsumptionSection } from "./history/ConsumptionSection";
import { EcoSection } from "./history/EcoSection";
import { MaintenanceSection } from "./history/MaintenanceSection";
import { RecallsSection } from "./history/RecallsSection";
import { ReportSection } from "./history/ReportSection";
import { ResaleSection } from "./history/ResaleSection";
import { StandbySection } from "./history/StandbySection";
import { TripsSection } from "./history/TripsSection";

interface Props {
  vehicle: Vehicle;
  settings: Settings;
  section: string;
}

const SECTIONS = [
  { id: "recharge", label: "Recharge", periods: true },
  { id: "trajets", label: "Trajets", periods: true },
  { id: "consommation", label: "Consommation", periods: true },
  { id: "ecoconduite", label: "Écoconduite", periods: false },
  { id: "batterie", label: "Batterie", periods: false },
  { id: "batterie-12v", label: "Batterie 12 V", periods: false },
  { id: "entretien", label: "Entretien", periods: false },
  { id: "rappels", label: "Rappels", periods: false },
  { id: "rapport", label: "Rapport", periods: false },
];

const PERIODS = [
  { days: 30, label: "30 jours" },
  { days: 90, label: "90 jours" },
  { days: 365, label: "1 an" },
];

export function HistoryScreen({ vehicle, settings, section }: Props) {
  const vehicleId = vehicle.id;
  const { config } = settings;
  const [days, setDays] = useState(90);
  const current = SECTIONS.find(({ id }) => id === section) ?? SECTIONS[0];
  const nav = useRef<HTMLElement>(null);

  // Sur un petit écran, la section ouverte peut être hors de vue.
  useEffect(() => {
    const link = nav.current?.querySelector("[aria-current]");
    link?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [current.id]);

  return (
    <div className="screen">
      <nav ref={nav} className="subtabs" aria-label="Sections de l'historique">
        {SECTIONS.map(({ id, label }) => (
          <a
            key={id}
            href={`#historique/${id}`}
            aria-current={id === current.id ? "page" : undefined}
          >
            {label}
          </a>
        ))}
      </nav>

      {current.periods && (
        <div className="choices" role="radiogroup" aria-label="Période">
          {PERIODS.map((period) => (
            <label key={period.days}>
              <input
                type="radio"
                name="period"
                checked={days === period.days}
                onChange={() => setDays(period.days)}
              />
              <span>{period.label}</span>
            </label>
          ))}
        </div>
      )}

      {current.id === "recharge" && (
        <ChargesSection
          vehicleId={vehicleId}
          days={days}
          homeKnown={config?.home_latitude != null}
        />
      )}
      {current.id === "trajets" && (
        <TripsSection vehicleId={vehicleId} days={days} settings={settings} />
      )}
      {current.id === "consommation" && (
        <ConsumptionSection
          vehicleId={vehicleId}
          days={days}
          weatherEnabled={config?.weather_enabled === true}
        />
      )}
      {current.id === "ecoconduite" && (
        <EcoSection vehicleId={vehicleId} settings={settings} />
      )}
      {current.id === "batterie" && (
        <>
          <BatterySection vehicleId={vehicleId} />
          <StandbySection vehicleId={vehicleId} alert={config?.alert_standby === true} />
        </>
      )}
      {current.id === "batterie-12v" && config && (
        <Battery12VSection vehicleId={vehicleId} rule={config.watch_12v} />
      )}
      {current.id === "entretien" && (
        <MaintenanceSection vehicleId={vehicleId} settings={settings} />
      )}
      {current.id === "rappels" && <RecallsSection vehicle={vehicle} settings={settings} />}
      {current.id === "rapport" && (
        <>
          <ReportSection vehicleId={vehicleId} settings={settings} />
          <ResaleSection vehicle={vehicle} />
        </>
      )}
    </div>
  );
}
