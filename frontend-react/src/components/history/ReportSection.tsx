import { ChevronLeft, ChevronRight, Fuel, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { getReports } from "../../api/insights";
import { money, monthName, oneDecimal, whole } from "../../format";
import type { Settings } from "../../hooks/useSettings";
import type { ChargeShare, MonthlyReport, VehicleConfig } from "../../types";
import { Switch } from "../Switch";
import { Loaded } from "./Loaded";

interface Props {
  vehicleId: number;
  settings: Settings;
}

export function ReportSection({ vehicleId, settings }: Props) {
  const { config, update, status } = settings;
  // Le serveur recalcule l'économie : on attend que les réglages soient enregistrés.
  const [reloaded, setReloaded] = useState({ status, version: 0 });
  if (reloaded.status !== status) {
    setReloaded({ status, version: reloaded.version + (status === "saved" ? 1 : 0) });
  }

  return (
    <>
      <Loaded load={getReports} vehicleId={vehicleId} version={reloaded.version}>
        {(reports) => <Reports reports={reports} />}
      </Loaded>
      {config && <ReportSettings config={config} update={update} />}
    </>
  );
}

function Reports({ reports }: { reports: MonthlyReport[] }) {
  // Au départ, le dernier mois terminé : c'est lui que l'alerte annonce.
  const [month, setMonth] = useState(() => {
    const finished = reports.find((report) => report.complete);
    return (finished ?? reports[0])?.month;
  });
  const index = reports.findIndex((report) => report.month === month);
  const report = reports[index];

  if (!report) {
    return (
      <section>
        <h2>Rapport du mois</h2>
        <p className="muted">
          Aucune donnée pour l'instant. Le premier rapport apparaîtra avec tes premiers
          kilomètres.
        </p>
      </section>
    );
  }

  const older = reports[index + 1];
  const newer = reports[index - 1];
  const saved = report.savings;

  return (
    <section>
      <div className="month-nav">
        <button
          type="button"
          aria-label="Mois précédent"
          disabled={!older}
          onClick={() => setMonth(older.month)}
        >
          <ChevronLeft />
        </button>
        <h2 aria-live="polite">
          {monthName(report.month)}
          {!report.complete && <span className="muted"> en cours</span>}
        </h2>
        <button
          type="button"
          aria-label="Mois suivant"
          disabled={!newer}
          onClick={() => setMonth(newer.month)}
        >
          <ChevronRight />
        </button>
      </div>

      <p className="headline">
        {saved != null ? (
          <>
            <strong>{whole.format(Math.abs(saved))} $</strong>
            <span>{saved >= 0 ? "économisés sur l'essence" : "de plus qu'à l'essence"}</span>
          </>
        ) : (
          <>
            <strong>{money.format(report.cost)}</strong>
            <span>pour {whole.format(report.distance_km)} km</span>
          </>
        )}
      </p>

      <Comparison report={report} previous={older} />

      {report.public.sessions > 0 && <HomeAndPublic report={report} />}

      {report.unknown_sessions > 0 && (
        <p className="flag">
          <TriangleAlert />
          <span>
            {report.unknown_sessions} recharge{report.unknown_sessions > 1 && "s"} publique
            {report.unknown_sessions > 1 && "s"} ({whole.format(report.unknown_energy_kwh)}{" "}
            kWh) sans coût connu. {saved != null && "L'économie réelle est donc plus petite. "}
            <a href="#historique/recharge">Inscrire ce que ça a coûté</a>
          </span>
        </p>
      )}
    </section>
  );
}

interface ComparisonProps {
  report: MonthlyReport;
  previous: MonthlyReport | undefined;
}

function Comparison({ report, previous }: ComparisonProps) {
  const rows: [string, (r: MonthlyReport) => string][] = [
    ["Distance", (r) => `${whole.format(r.distance_km)} km`],
    [
      "Aux 100 km",
      (r) => (r.per_100_km == null ? "—" : `${oneDecimal.format(r.per_100_km)} kWh`),
    ],
    ["Rechargé", (r) => `${whole.format(r.charged_kwh)} kWh`],
    ["Électricité", (r) => money.format(r.cost)],
  ];
  if (report.gas_cost != null) {
    rows.push(["À l'essence", (r) => (r.gas_cost == null ? "—" : money.format(r.gas_cost))]);
  }

  return (
    <table>
      <caption className="sr-only">Comparaison avec le mois d'avant</caption>
      <thead>
        <tr>
          <td />
          <th scope="col">{monthName(report.month).split(" ")[0]}</th>
          {previous && <th scope="col">{monthName(previous.month).split(" ")[0]}</th>}
        </tr>
      </thead>
      <tbody>
        {rows.map(([label, value]) => (
          <tr key={label}>
            <th scope="row">{label}</th>
            <td>{value(report)}</td>
            {previous && <td className="muted">{value(previous)}</td>}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Part, coût et prix du kWh, à la maison et aux bornes */
function HomeAndPublic({ report }: { report: MonthlyReport }) {
  const total = report.home.energy_kwh + report.public.energy_kwh;
  const rows: [string, ChargeShare][] = [
    ["Maison", report.home],
    ["Bornes", report.public],
  ];
  return (
    <table>
      <caption className="sr-only">Maison et bornes publiques</caption>
      <thead>
        <tr>
          <td />
          <th scope="col">Part</th>
          <th scope="col">Coût</th>
          <th scope="col">Le kWh</th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([label, share]) => (
          <tr key={label}>
            <th scope="row">{label}</th>
            <td>{total > 0 ? `${whole.format((share.energy_kwh / total) * 100)} %` : "—"}</td>
            <td>{money.format(share.cost)}</td>
            <td>
              {share.cents_per_kwh === null
                ? "—"
                : `${oneDecimal.format(share.cents_per_kwh)} ¢`}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

interface ReportSettingsProps {
  config: VehicleConfig;
  update: Settings["update"];
}

function ReportSettings({ config, update }: ReportSettingsProps) {
  return (
    <section className="report-settings">
      <h3>
        <Fuel />
        Voiture à essence comparée
      </h3>
      <NumberField
        label="Consommation"
        hint="En litres aux 100 km"
        value={config.gas_l_per_100_km}
        max={50}
        onChange={(gas_l_per_100_km) => update({ gas_l_per_100_km })}
      />
      <NumberField
        label="Prix de l'essence"
        hint="En dollars par litre"
        value={config.gas_price}
        max={10}
        onChange={(gas_price) => update({ gas_price })}
      />
      <Switch
        label="Recevoir le rapport le 1er du mois"
        checked={config.monthly_report}
        onChange={(monthly_report) => update({ monthly_report })}
      >
        À 8 h, sur les appareils où les alertes sont actives.
      </Switch>
    </section>
  );
}

interface NumberFieldProps {
  label: string;
  hint: string;
  value: number | null;
  max: number;
  onChange: (value: number | null) => void;
}

function NumberField({ label, hint, value, max, onChange }: NumberFieldProps) {
  return (
    <label className="field">
      <span>
        {label}
        <small>{hint}</small>
      </span>
      <input
        type="number"
        inputMode="decimal"
        min={0}
        max={max}
        step="any"
        defaultValue={value ?? ""}
        onChange={({ target }) => {
          if (target.value === "" && !target.validity.badInput) onChange(null);
          else if (target.valueAsNumber > 0 && target.valueAsNumber <= max) {
            onChange(target.valueAsNumber);
          }
        }}
      />
    </label>
  );
}
