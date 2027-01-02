import {
  BatteryWarning,
  Bell,
  BellRing,
  CircleAlert,
  CircleCheck,
  Fan,
  House,
  MapPinned,
  Moon,
  SlidersHorizontal,
} from "lucide-react";
import { useEffect, useState } from "react";
import { errorMessage } from "../api/client";
import { getEvents, sendTestAlert, setHomeHere } from "../api/insights";
import { fullDate } from "../format";
import { usePush } from "../hooks/usePush";
import type { Settings } from "../hooks/useSettings";
import type { JournalEvent, VehicleConfig, VehicleStatus } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { HomeAssistantPanel } from "./HomeAssistantPanel";
import { NightChargeSettings } from "./NightChargeSettings";
import { PacePanel } from "./PacePanel";
import { PlugReminderSettings } from "./PlugReminderSettings";
import { PreheatSettings } from "./PreheatSettings";
import { Panel } from "./Panel";
import { Stepper } from "./Stepper";
import { Switch } from "./Switch";
import { ZoneSettings } from "./ZoneSettings";

interface Props {
  vehicleId: number;
  status: VehicleStatus | null;
  settings: Settings;
}

export function AutomationScreen({ vehicleId, status, settings }: Props) {
  const { config, update } = settings;
  if (!config) {
    return settings.error ? <ErrorMessage>{settings.error}</ErrorMessage> : null;
  }

  const preheats = config.preheat.enabled || config.agenda.enabled;
  return (
    <div className="screen">
      <p className="save-status" role="status">
        {settings.status === "saving" && "Enregistrement"}
        {settings.status === "saved" && "Réglages enregistrés"}
        {settings.status === "idle" && "Rien n'agit sur ta voiture sans que tu l'actives."}
      </p>
      {settings.error && <ErrorMessage>{settings.error}</ErrorMessage>}

      <div className="columns">
        <Panel
          icon={Fan}
          title="Préchauffage"
          state={preheats ? "Activé" : "Désactivé"}
          tone={preheats ? "active" : "neutral"}
        >
          <PreheatSettings vehicleId={vehicleId} config={config} update={update} />
        </Panel>

        <Panel
          icon={BatteryWarning}
          title="Recharge automatique"
          state={config.low_battery.enabled ? "Activée" : "Désactivée"}
          tone={config.low_battery.enabled ? "active" : "neutral"}
        >
          <Switch
            label="Démarrer si la batterie est basse"
            checked={config.low_battery.enabled}
            onChange={(enabled) => update({ low_battery: { ...config.low_battery, enabled } })}
          >
            Seulement si la voiture est branchée.
          </Switch>
          {config.low_battery.enabled && (
            <Stepper
              label="Sous"
              value={config.low_battery.threshold}
              min={10}
              max={50}
              step={5}
              format={(value) => `${value} %`}
              onChange={(threshold) =>
                update({ low_battery: { ...config.low_battery, threshold } })
              }
            />
          )}
        </Panel>

        <Panel
          icon={Moon}
          title="Recharge de nuit"
          state={config.off_peak.enabled ? "Activée" : "Désactivée"}
          tone={config.off_peak.enabled ? "active" : "neutral"}
        >
          <NightChargeSettings config={config} update={update} />
        </Panel>

        <AlertsPanel config={config} update={update} />

        <Panel
          icon={MapPinned}
          title="Zones surveillées"
          state={config.zones.enabled ? "Activées" : "Désactivées"}
          tone={config.zones.enabled ? "active" : "neutral"}
        >
          <ZoneSettings
            vehicleId={vehicleId}
            config={config}
            status={status}
            update={update}
          />
        </Panel>

        <PacePanel vehicleId={vehicleId} config={config} settings={settings} />
        <HomeAssistantPanel config={config} update={update} />
        <DataPanel vehicleId={vehicleId} config={config} settings={settings} />
      </div>
      <Journal vehicleId={vehicleId} />
    </div>
  );
}

function AlertsPanel(props: { config: VehicleConfig; update: Settings["update"] }) {
  const { config, update } = props;
  const push = usePush();
  const [test, setTest] = useState<string | null>(null);

  async function sendTest() {
    try {
      const sent = await sendTestAlert();
      setTest(sent > 0 ? "Essai envoyé." : "Aucun appareil n'a pu être joint.");
    } catch (cause) {
      setTest(errorMessage(cause));
    }
  }

  return (
    <Panel
      icon={push.state === "on" ? BellRing : Bell}
      title="Alertes"
      state={push.state === "on" ? "Actives ici" : "Inactives ici"}
      tone={push.state === "on" ? "active" : "neutral"}
    >
      {push.state === "unsupported" && (
        <p className="note">
          Ouvre la page par son adresse Tailscale (https) dans Chrome pour recevoir des
          alertes.
        </p>
      )}
      {push.state === "blocked" && (
        <p className="note">
          Ton navigateur bloque les alertes. Autorise-les dans les réglages du site, puis
          recharge la page.
        </p>
      )}
      {push.state === "off" && (
        <button type="button" className="primary" onClick={() => void push.enable()}>
          <Bell />
          Activer sur cet appareil
        </button>
      )}
      {push.state === "on" && (
        <div className="pair">
          <button type="button" onClick={() => void sendTest()}>
            Envoyer un essai
          </button>
          <button type="button" onClick={() => void push.disable()}>
            Désactiver ici
          </button>
        </div>
      )}
      {test && push.state === "on" && (
        <p className="note" role="status">
          {test}
        </p>
      )}
      {push.error && <ErrorMessage>{push.error}</ErrorMessage>}

      <Switch
        label="Portes laissées déverrouillées"
        checked={config.alert_unlocked.enabled}
        onChange={(enabled) =>
          update({ alert_unlocked: { ...config.alert_unlocked, enabled } })
        }
      >
        Réveille la voiture une fois pour vérifier, au plus huit fois par jour.
      </Switch>
      {config.alert_unlocked.enabled && (
        <Stepper
          label="Après"
          value={config.alert_unlocked.minutes}
          min={5}
          max={120}
          step={5}
          format={(value) => `${value} min`}
          onChange={(minutes) =>
            update({ alert_unlocked: { ...config.alert_unlocked, minutes } })
          }
        />
      )}
      <Switch
        label="Recharge arrêtée avant la limite"
        checked={config.alert_charge_stopped}
        onChange={(alert_charge_stopped) => update({ alert_charge_stopped })}
      />
      <PlugReminderSettings config={config} update={update} />
      <Switch
        label="Branchée, mais ne charge pas"
        checked={config.alert_not_charging.enabled}
        onChange={(enabled) =>
          update({ alert_not_charging: { ...config.alert_not_charging, enabled } })
        }
      >
        Attend l'heure prévue si un horaire est réglé, puis réveille la voiture une fois pour
        vérifier.
      </Switch>
      {config.alert_not_charging.enabled && (
        <Stepper
          label="Après"
          value={config.alert_not_charging.minutes}
          min={15}
          max={180}
          step={15}
          format={(value) => `${value} min`}
          onChange={(minutes) =>
            update({ alert_not_charging: { ...config.alert_not_charging, minutes } })
          }
        />
      )}
      <Switch
        label="Rappels de sécurité"
        checked={config.recalls.enabled}
        onChange={(enabled) => update({ recalls: { ...config.recalls, enabled } })}
      >
        Chaque semaine, auprès de Transports Canada. N'envoie que la marque et l'année.
      </Switch>
      <Switch
        label="Entretien et pneus"
        checked={config.maintenance.enabled}
        onChange={(enabled) => update({ maintenance: { ...config.maintenance, enabled } })}
      >
        Quand une échéance approche, puis quand elle est atteinte. Rien tant que{" "}
        <a href="#historique/entretien">tu n'as rien ajouté</a>.
      </Switch>
      <Switch
        label="Batterie qui se vide à l'arrêt"
        checked={config.alert_standby}
        onChange={(alert_standby) => update({ alert_standby })}
      >
        Une fois par stationnement, si la perte dépasse{" "}
        <a href="#historique/batterie">celle de ta voiture d'habitude</a>.
      </Switch>
      <Switch
        label="Batterie 12 V basse"
        checked={config.watch_12v.enabled}
        onChange={(enabled) => update({ watch_12v: { ...config.watch_12v, enabled } })}
      >
        Met aussi les réveils et le préchauffage en pause. Un relevé bas réveille la voiture
        une fois, pour confirmer.
      </Switch>
      {config.watch_12v.enabled && (
        <>
          <Stepper
            label="Sous"
            value={config.watch_12v.threshold}
            min={20}
            max={80}
            step={5}
            format={(value) => `${value} %`}
            onChange={(threshold) => update({ watch_12v: { ...config.watch_12v, threshold } })}
          />
          <p className="note">
            Le <a href="#historique/batterie-12v">niveau habituel de ta voiture</a> t'aide à
            choisir. Une baisse inhabituelle de plusieurs jours est signalée aussi.
          </p>
        </>
      )}
    </Panel>
  );
}

const CAPACITIES = [
  { value: 58, label: "58 kWh" },
  { value: 77.4, label: "77,4 kWh" },
];

interface DataPanelProps {
  vehicleId: number;
  config: VehicleConfig;
  settings: Settings;
}

function DataPanel({ vehicleId, config, settings }: DataPanelProps) {
  const [homeError, setHomeError] = useState<string | null>(null);
  const homeKnown = config.home_latitude != null;

  async function markHome() {
    setHomeError(null);
    try {
      await settings.apply(() => setHomeHere(vehicleId));
    } catch (cause) {
      setHomeError(errorMessage(cause));
    }
  }

  return (
    <Panel icon={SlidersHorizontal} title="Calculs" state="">
      <div className="choices two" role="radiogroup" aria-label="Batterie">
        <span className="stepper-label">Capacité de la batterie</span>
        {CAPACITIES.map(({ value, label }) => (
          <label key={value}>
            <input
              type="radio"
              name="capacity"
              checked={config.battery_kwh === value}
              onChange={() => settings.update({ battery_kwh: value })}
            />
            <span>{label}</span>
          </label>
        ))}
      </div>
      <label className="field">
        <span>
          Prix du kWh, en cents
          <small>Au départ : 2e tranche du tarif D, taxes comprises.</small>
        </span>
        <input
          type="number"
          inputMode="decimal"
          min={0}
          max={200}
          step={0.01}
          value={config.price_cents}
          onChange={(event) => {
            const price = event.target.valueAsNumber;
            if (price >= 0 && price <= 200) settings.update({ price_cents: price });
          }}
        />
      </label>
      <button type="button" onClick={() => void markHome()}>
        <House />
        {homeKnown ? "Redéfinir la maison ici" : "La voiture est à la maison"}
      </button>
      <p className="note">
        {homeKnown
          ? "Maison définie. Les recharges faites ailleurs sont comptées à part."
          : "Appuie quand l'auto est stationnée chez toi. La position reste sur ton serveur."}
      </p>
      {homeError && <ErrorMessage>{homeError}</ErrorMessage>}
      <Switch
        label="Utiliser la météo"
        checked={config.weather_enabled}
        onChange={(weather_enabled) =>
          settings.update({
            weather_enabled,
            // Sans météo, la condition de température ne peut pas être vérifiée.
            ...(!weather_enabled && {
              preheat: { ...config.preheat, below_c: null },
              plug_reminder: { ...config.plug_reminder, below_c: null },
              storm: { ...config.storm, enabled: false },
            }),
          })
        }
      >
        Envoie la position, arrondie à environ 10 km, au service gratuit Open-Meteo.
      </Switch>
    </Panel>
  );
}

function Journal({ vehicleId }: { vehicleId: number }) {
  const [events, setEvents] = useState<JournalEvent[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    getEvents(vehicleId).then(
      (loaded) => !cancelled && setEvents(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId]);

  if (!events) return null;
  return (
    <section className="journal">
      <h2>Journal</h2>
      {events.length === 0 ? (
        <p className="muted">
          Rien pour l'instant. Chaque action automatique laissera une ligne ici.
        </p>
      ) : (
        <ul>
          {events.map((event) => (
            <li key={event.id} data-kind={event.kind}>
              {event.kind === "action" ? <CircleCheck /> : <CircleAlert />}
              <div>
                <p>{event.message}</p>
                <time dateTime={event.at}>{fullDate(event.at)}</time>
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
