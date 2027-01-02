import { CircleAlert, CircleCheck, CircleDashed } from "lucide-react";
import { dayName, hour, oneDecimal, shortDay } from "../format";
import { type JournalEntry, KINDS } from "./types";

const NAMES: Record<string, string> = {
  lock: "Verrouiller",
  unlock: "Déverrouiller",
  climate_start: "Démarrer la climatisation",
  climate_stop: "Arrêter la climatisation",
  charge_start: "Démarrer la recharge",
  charge_stop: "Arrêter la recharge",
  charge_limits: "Limites de recharge",
  charge_schedule: "Horaire de recharge",
  code_sent: "Envoi du code",
  code_verified: "Code vérifié",
};

function outcome(entry: JournalEntry) {
  if (entry.result === "failed" || entry.kind === "error") return "failed";
  if (entry.result === "pending" || entry.result === "unknown") return "unknown";
  return entry.kind === "alert" ? "alert" : "success";
}

const ICONS = {
  failed: CircleAlert,
  alert: CircleAlert,
  unknown: CircleDashed,
  success: CircleCheck,
};

export function EntryList({ entries, byDay }: { entries: JournalEntry[]; byDay?: boolean }) {
  if (!byDay) return <Entries entries={entries} withDay />;
  const days = new Map<string, JournalEntry[]>();
  for (const entry of entries) {
    const day = dayName(entry.at);
    days.set(day, [...(days.get(day) ?? []), entry]);
  }
  return [...days].map(([day, items]) => (
    <div key={day}>
      <h3>{day}</h3>
      <Entries entries={items} />
    </div>
  ));
}

function Entries({ entries, withDay }: { entries: JournalEntry[]; withDay?: boolean }) {
  return (
    <ul className="entries">
      {entries.map((entry) => {
        const state = outcome(entry);
        const Icon = ICONS[state];
        const at = new Date(entry.at);
        return (
          <li key={entry.id} data-state={state}>
            <time dateTime={entry.at} className={withDay ? "long" : undefined}>
              {withDay && `${shortDay.format(at)}, `}
              {hour.format(at)}
            </time>
            <Icon />
            <div>
              <p>
                {entry.name ? (NAMES[entry.name] ?? entry.name) : KINDS[entry.kind]}
                {state === "failed" && entry.result && " : échec"}
                {state === "unknown" && " : sans confirmation"}
              </p>
              {entry.message && <p className="muted">{entry.message}</p>}
            </div>
            <span className="muted">
              {entry.duration_ms != null && `${oneDecimal.format(entry.duration_ms / 1000)} s`}
              {entry.source === "manual" && <small>à la main</small>}
              {entry.source === "home" && <small>Home Assistant</small>}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
