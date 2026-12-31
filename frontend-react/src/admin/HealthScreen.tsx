import {
  CalendarClock,
  Car,
  CircleAlert,
  CircleCheck,
  CloudDownload,
  Link,
  Power,
  TriangleAlert,
} from "lucide-react";
import { useEffect } from "react";
import { ErrorMessage } from "../components/ErrorMessage";
import { hour, timeAgo } from "../format";
import { useNow } from "../hooks/useNow";
import { getHealth } from "./api";
import { EntryList } from "./EntryList";
import type { Health } from "./types";
import { useLoaded } from "./useLoaded";

const REFRESH_MS = 30_000;

const VERDICTS = {
  ok: { Icon: CircleCheck, title: "Tout fonctionne" },
  warn: { Icon: TriangleAlert, title: "À surveiller" },
  down: { Icon: CircleAlert, title: "Ça ne fonctionne pas" },
};

export function HealthScreen({ onRefused }: { onRefused: () => void }) {
  const { data, error, reload } = useLoaded(getHealth, onRefused);

  useEffect(() => {
    const timer = window.setInterval(reload, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [reload]);

  if (error) {
    return (
      <>
        <Verdict verdict="down" problems={[error]} />
        <ErrorMessage>
          Aucune nouvelle du serveur. Nouvel essai toutes les 30 secondes.
        </ErrorMessage>
      </>
    );
  }
  if (!data) return <p className="muted">Vérification</p>;

  return (
    <>
      <Verdict verdict={data.verdict} problems={data.problems} />
      <Facts health={data} />
      <section>
        <h2>Dernières erreurs</h2>
        {data.recent_errors.length > 0 ? (
          <EntryList entries={data.recent_errors} />
        ) : (
          <p className="muted">Aucune erreur enregistrée.</p>
        )}
      </section>
    </>
  );
}

function Verdict({ verdict, problems }: Pick<Health, "verdict" | "problems">) {
  const { Icon, title } = VERDICTS[verdict];
  return (
    <section className="health" data-verdict={verdict} role="status">
      <Icon />
      <div>
        <h2>{title}</h2>
        {problems.map((problem) => (
          <p key={problem}>{problem}</p>
        ))}
      </div>
    </section>
  );
}

function Facts({ health }: { health: Health }) {
  const now = useNow(REFRESH_MS);
  const ago = (at: string | null) => (at ? timeAgo(at, now) : "jamais");
  const facts = [
    {
      Icon: Link,
      label: "Hyundai",
      value: `${health.connected ? "Connecté" : "Déconnecté"}${health.mode === "mock" ? " (simulé)" : ""}`,
    },
    { Icon: CloudDownload, label: "Dernière lecture", value: ago(health.last_success_at) },
    {
      Icon: CalendarClock,
      label: "Prochaine lecture",
      value: health.next_read_at ? hour.format(new Date(health.next_read_at)) : "aucune",
    },
    { Icon: Car, label: "Relevé de la voiture", value: ago(health.car_reported_at) },
    { Icon: CircleAlert, label: "Erreurs en 24 h", value: String(health.errors_24h) },
    { Icon: Power, label: "Serveur démarré", value: ago(health.started_at) },
  ];
  return (
    <dl className="facts">
      {facts.map(({ Icon, label, value }) => (
        <div key={label}>
          <dt>
            <Icon />
            {label}
          </dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  );
}
