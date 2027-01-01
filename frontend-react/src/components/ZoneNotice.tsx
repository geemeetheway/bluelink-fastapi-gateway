import { CircleCheck, MapPin, MapPinOff, Pause, Play, Radio, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { getZoneState } from "../api/insights";
import { timeAgo, until, when } from "../format";
import { useNow } from "../hooks/useNow";
import type { Settings } from "../hooks/useSettings";
import type { VehicleStatus, ZoneState } from "../types";

interface Props {
  vehicleId: number;
  status: VehicleStatus | null;
  settings: Settings;
  /** Nul quand la voiture ne peut pas être interrogée */
  onWake: (() => void) | null;
  /** Le relevé de la sortie est plus récent que celui affiché. */
  onStale: () => void;
}

const SOON_MS = 12 * 3_600_000;

/** Sortie à signaler, ou surveillance de la nuit à mettre en pause. */
export function ZoneNotice({ vehicleId, status, settings, onWake, onStale }: Props) {
  const [state, setState] = useState<ZoneState | null>(null);
  const now = useNow(60_000);
  const rule = settings.config?.zones;
  const enabled = rule?.enabled ?? false;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    getZoneState(vehicleId).then(
      (loaded) => !cancelled && setState(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, enabled, status, now]);

  const exit = state?.exit ?? null;
  const late =
    exit !== null && status !== null && Date.parse(status.timestamp) < Date.parse(exit.at);
  useEffect(() => {
    if (late) onStale();
    // onStale change à chaque affichage; seul le retard compte.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [late]);

  if (!rule || !enabled || !state) return null;
  const change = (changes: Partial<typeof rule>) =>
    settings.update({ zones: { ...rule, ...changes } });

  if (exit && rule.acknowledged !== exit.at) {
    return (
      <section className="heads-up" aria-labelledby="zone-exit">
        <h2 id="zone-exit">
          <MapPinOff />
          Sortie&nbsp;: {exit.names.join(" et ")}
        </h2>
        <p>
          La voiture était dehors au relevé fait {when(exit.at, now)}, {timeAgo(exit.at, now)}.
        </p>
        <p>Ce n'est pas toi&nbsp;? Appelle la police avec sa position. N'y va pas toi-même.</p>
        <div className="pair">
          {!late && status?.latitude != null && (
            <a
              className="button primary"
              href={`https://www.google.com/maps?q=${status.latitude},${status.longitude}`}
              target="_blank"
              rel="noreferrer"
            >
              <MapPin />
              Dernière position
            </a>
          )}
          {onWake && (
            <button type="button" onClick={onWake}>
              <Radio />
              Interroger la voiture
            </button>
          )}
          <button type="button" onClick={() => change({ acknowledged: exit.at })}>
            <CircleCheck />
            C'est prévu
          </button>
        </div>
      </section>
    );
  }

  const { window_start: start, window_end: end } = state;
  const pausedUntil = rule.paused_until;
  if (pausedUntil && Date.parse(pausedUntil) > now) {
    return (
      <p className="watch">
        <Pause />
        <span>Surveillance en pause {until(pausedUntil, now)}</span>
        <button type="button" onClick={() => change({ paused_until: null })}>
          <Play />
          Reprendre
        </button>
      </p>
    );
  }
  // Seulement quand la pause peut servir : la voiture est là, et c'est pour bientôt.
  if (!start || !end || !state.inside.length || Date.parse(start) - now > SOON_MS) return null;
  return (
    <p className="watch">
      <ShieldCheck />
      <span>
        {state.inside.join(" et ")}&nbsp;: sortie surveillée{" "}
        {rule.all_day
          ? "jour et nuit"
          : `${Date.parse(start) > now ? `dès ${when(start, now, "")}, ` : ""}${until(end, now)}`}
      </span>
      <button type="button" onClick={() => change({ paused_until: end })}>
        <Pause />
        Pause
      </button>
    </p>
  );
}
