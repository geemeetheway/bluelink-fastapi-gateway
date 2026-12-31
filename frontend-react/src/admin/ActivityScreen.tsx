import { useCallback, useState } from "react";
import { ErrorMessage } from "../components/ErrorMessage";
import { oneDecimal, whole } from "../format";
import { getActivity } from "./api";
import { DailyChart } from "../components/DailyChart";
import { PeriodPicker } from "./PeriodPicker";
import type { ActivityDay } from "./types";
import { useLoaded } from "./useLoaded";

const PERIODS = [
  { days: 7, label: "7 jours" },
  { days: 30, label: "30 jours" },
  { days: 90, label: "90 jours" },
];

const CHARTS = [
  { counter: "reads", title: "Lectures" },
  { counter: "wakes", title: "Réveils de la voiture" },
  { counter: "commands", title: "Commandes" },
] as const;

export function ActivityScreen({ onRefused }: { onRefused: () => void }) {
  const [days, setDays] = useState(30);
  const load = useCallback(() => getActivity(days), [days]);
  const { data, error, stale } = useLoaded(load, onRefused);
  const sum = (field: Exclude<keyof ActivityDay, "day">) =>
    data?.days.reduce((total, day) => total + day[field], 0) ?? 0;

  const total = sum("reads") + sum("wakes") + sum("commands");
  const failed = sum("reads_failed") + sum("wakes_failed") + sum("commands_failed");
  const averages = {
    reads: null,
    wakes: data?.average_wake_ms,
    commands: data?.average_command_ms,
  };

  return (
    <>
      <PeriodPicker periods={PERIODS} days={days} onChange={setDays} />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {data && (
        <div className="dashboard" data-stale={stale}>
          <p className="headline">
            <strong>
              {total ? `${oneDecimal.format(((total - failed) / total) * 100)} %` : "—"}
            </strong>
            <span>
              de réussite, {whole.format(total)} demandes à Hyundai dont {failed} en échec
            </span>
          </p>
          <div className="charts">
            {CHARTS.map(({ counter, title }) => {
              const average = averages[counter];
              return (
                <DailyChart
                  key={counter}
                  title={title}
                  total={
                    whole.format(sum(counter)) +
                    (average ? ` (${whole.format(average / 1000)} s en moyenne)` : "")
                  }
                  kind="bar"
                  points={data.days.map((day) => ({
                    day: day.day,
                    value: day[counter],
                    failed: day[`${counter}_failed`],
                  }))}
                  format={(value) => whole.format(value)}
                />
              );
            })}
          </div>
          <p className="note">
            Une lecture demande le dernier état aux serveurs de Hyundai. Un réveil interroge la
            voiture elle-même et utilise un peu sa batterie 12 V.
          </p>
        </div>
      )}
    </>
  );
}
