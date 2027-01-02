import { CalendarClock } from "lucide-react";
import { useEffect, useState } from "react";
import { isCancelled } from "../agenda";
import { getAgenda } from "../api/insights";
import { when } from "../format";
import { useNow } from "../hooks/useNow";
import type { Settings } from "../hooks/useSettings";
import type { Agenda } from "../types";
import { CancelButton } from "./AgendaSettings";

const SOON_MS = 12 * 3_600_000;

/** Le prochain préchauffage selon l'agenda, s'il part bientôt, et de quoi l'annuler. */
export function AgendaNotice({
  vehicleId,
  settings,
}: {
  vehicleId: number;
  settings: Settings;
}) {
  const [agenda, setAgenda] = useState<Agenda | null>(null);
  const now = useNow(60_000);
  const rule = settings.config?.agenda;
  const enabled = rule?.enabled ?? false;

  useEffect(() => {
    if (!enabled) return;
    let cancelled = false;
    getAgenda(vehicleId).then(
      (loaded) => !cancelled && setAgenda(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [vehicleId, enabled, now]);

  const next = agenda?.planned.find(
    (item) => item.state !== "covered" && Date.parse(item.preheat_at) > now,
  );
  if (!rule || !enabled || !next || Date.parse(next.preheat_at) - now > SOON_MS) return null;
  return (
    <p className="watch">
      <CalendarClock />
      <span>
        {isCancelled(next, rule)
          ? `Préchauffage annulé pour ton départ ${when(next.departs_at, now)}`
          : `Préchauffage ${when(next.preheat_at, now)}, pour partir ${when(next.departs_at, now)}`}
      </span>
      <CancelButton
        item={next}
        rule={rule}
        onChange={(changes) => settings.update({ agenda: { ...rule, ...changes } })}
      />
    </p>
  );
}
