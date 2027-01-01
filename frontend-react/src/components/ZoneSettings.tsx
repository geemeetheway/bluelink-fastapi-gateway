import { Car, House, Map as MapIcon, Trash2 } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useState } from "react";
import { getZoneState } from "../api/insights";
import type { Settings } from "../hooks/useSettings";
import type { VehicleConfig, VehicleStatus, Zone } from "../types";
import { Switch } from "./Switch";
import { WeekDays } from "./WeekDays";

const ZoneMap = lazy(() => import("./ZoneMap"));

const MAX_ZONES = 10;
const RADIUS = 300;
const RADII = [200, 300, 500, 1000, 2000, 5000, 10_000, 25_000];

interface Props {
  vehicleId: number;
  config: VehicleConfig;
  status: VehicleStatus | null;
  update: Settings["update"];
}

export function ZoneSettings({ vehicleId, config, status, update }: Props) {
  const rule = config.zones;
  const [mapShown, setMapShown] = useState(false);
  const change = (changes: Partial<VehicleConfig["zones"]>) =>
    update({ zones: { ...rule, ...changes } });

  const home = useMemo(
    () =>
      config.home_latitude === null || config.home_longitude === null
        ? null
        : zoneAt("Maison", config.home_latitude, config.home_longitude),
    [config.home_latitude, config.home_longitude],
  );
  const latitude = status?.latitude ?? null;
  const longitude = status?.longitude ?? null;
  const car = useMemo<[number, number] | null>(
    () => (latitude === null || longitude === null ? null : [latitude, longitude]),
    [latitude, longitude],
  );
  const full = rule.places.length >= MAX_ZONES;
  const homeKnown = rule.places.some(({ name }) => sameName(name, "Maison"));

  const add = (latitude: number, longitude: number) =>
    change({
      places: [...rule.places, zoneAt(freeName(rule.places), latitude, longitude)],
    });

  return (
    <>
      <Switch
        label="Alerte de sortie de zone"
        checked={rule.enabled}
        onChange={(enabled) =>
          change({
            enabled,
            places: enabled && !rule.places.length && home ? [home] : rule.places,
          })
        }
      >
        Quand la voiture quitte une zone pendant les heures choisies. Ne la réveille pas.
      </Switch>
      {rule.enabled && (
        <>
          {rule.places.length === 0 && (
            <p className="flag-line">Ajoute au moins une zone : rien n'est surveillé.</p>
          )}
          <ul className="zones">
            {rule.places.map((zone, index) => (
              <ZoneRow
                key={`${zone.latitude},${zone.longitude}`}
                zone={zone}
                others={rule.places.filter((_, other) => other !== index)}
                onChange={(next) =>
                  change({
                    places: rule.places.map((known, other) =>
                      other === index ? next : known,
                    ),
                  })
                }
                onRemove={() =>
                  change({ places: rule.places.filter((_, other) => other !== index) })
                }
              />
            ))}
          </ul>

          {!full && (
            <div className="pair">
              {home && !homeKnown && (
                <button
                  type="button"
                  onClick={() => change({ places: [...rule.places, home] })}
                >
                  <House />
                  Ajouter la maison
                </button>
              )}
              <button type="button" disabled={!car} onClick={() => car && add(car[0], car[1])}>
                <Car />
                Là où est la voiture
              </button>
              {!mapShown && (
                <button type="button" onClick={() => setMapShown(true)}>
                  <MapIcon />
                  Sur la carte
                </button>
              )}
            </div>
          )}
          {mapShown && (
            <>
              <Suspense fallback={<p className="muted">Chargement de la carte</p>}>
                <ZoneMap zones={rule.places} car={car} onPick={full ? null : add} />
              </Suspense>
              <p className="note">
                {full
                  ? "Dix zones, c'est le maximum."
                  : "Touche la carte pour ajouter une zone."}{" "}
                Les images viennent d'OpenStreetMap, qui verra la région affichée.
              </p>
            </>
          )}

          <Switch
            label="Jour et nuit"
            checked={rule.all_day}
            onChange={(all_day) => change({ all_day })}
          />
          {!rule.all_day && (
            <>
              <TimeField
                label="Surveiller dès"
                value={rule.start}
                onChange={(start) => change({ start })}
              />
              <TimeField
                label="Jusqu'à"
                value={rule.end}
                onChange={(end) => change({ end })}
              />
            </>
          )}
          <WeekDays
            label="Jours surveillés"
            days={rule.days}
            onChange={(days) => change({ days })}
          />
          {!rule.all_day && rule.end < rule.start && (
            <p className="note">
              Le jour est celui où la nuit commence&nbsp;: V couvre de vendredi à samedi matin.
            </p>
          )}
          <Limits vehicleId={vehicleId} />
        </>
      )}
    </>
  );
}

interface ZoneRowProps {
  zone: Zone;
  others: Zone[];
  onChange: (zone: Zone) => void;
  onRemove: () => void;
}

function ZoneRow({ zone, others, onChange, onRemove }: ZoneRowProps) {
  const [name, setName] = useState(zone.name);

  function saveName() {
    const next = name.trim();
    // Vide ou déjà pris : on revient au nom d'avant.
    if (!next || others.some((other) => sameName(other.name, next))) setName(zone.name);
    else if (next !== zone.name) onChange({ ...zone, name: next });
  }

  return (
    <li>
      <input
        type="text"
        aria-label="Nom de la zone"
        autoComplete="off"
        maxLength={40}
        value={name}
        onChange={(event) => setName(event.target.value)}
        onBlur={saveName}
        onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()}
      />
      <select
        aria-label={`Rayon de la zone ${zone.name}`}
        value={zone.radius_m}
        onChange={(event) => onChange({ ...zone, radius_m: Number(event.target.value) })}
      >
        {[...new Set([...RADII, zone.radius_m])]
          .sort((a, b) => a - b)
          .map((radius) => (
            <option key={radius} value={radius}>
              {radius < 1000 ? `${radius} m` : `${radius / 1000} km`}
            </option>
          ))}
      </select>
      <button
        type="button"
        className="icon-only"
        aria-label={`Retirer la zone ${zone.name}`}
        onClick={onRemove}
      >
        <Trash2 />
      </button>
    </li>
  );
}

function TimeField(props: { label: string; value: string; onChange: (at: string) => void }) {
  return (
    <label className="field">
      <span>{props.label}</span>
      <input
        type="time"
        value={props.value.slice(0, 5)}
        onChange={(event) => event.target.value && props.onChange(event.target.value)}
        required
      />
    </label>
  );
}

/** Ce que la surveillance ne voit pas, dit au moment de l'activer. */
function Limits({ vehicleId }: { vehicleId: number }) {
  const [minutes, setMinutes] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    getZoneState(vehicleId).then(
      (state) => !cancelled && setMinutes(state.sync_minutes),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId]);

  return (
    <>
      {minutes === 0 && (
        <p className="flag-line">
          La lecture automatique est arrêtée&nbsp;: aucune sortie ne sera vue.
        </p>
      )}
      <p className="note">
        Ce n'est pas un antivol.
        {minutes
          ? ` La voiture est lue toutes les ${minutes} minutes`
          : " Les relevés sont espacés"}{" "}
        et l'alerte peut arriver en retard. Une voiture remorquée n'est pas vue&nbsp;: sa
        position n'est relue que si l'odomètre avance.
      </p>
      <p className="note">
        La nuit, le mode Ne pas déranger de ton téléphone peut rendre l'alerte muette.
      </p>
    </>
  );
}

const zoneAt = (name: string, latitude: number, longitude: number): Zone => ({
  name,
  latitude,
  longitude,
  radius_m: RADIUS,
});

const sameName = (a: string, b: string) =>
  a.trim().toLocaleLowerCase("fr") === b.trim().toLocaleLowerCase("fr");

function freeName(zones: Zone[]): string {
  let number = zones.length + 1;
  while (zones.some(({ name }) => sameName(name, `Zone ${number}`))) number += 1;
  return `Zone ${number}`;
}
