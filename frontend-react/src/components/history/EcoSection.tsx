import { Lightbulb } from "lucide-react";
import { getEco } from "../../api/insights";
import { monthName, oneDecimal, shortDay, whole } from "../../format";
import type { EcoCause, EcoDay, EcoHistory, EcoPeriod, EnergySplit } from "../../types";
import type { Settings } from "../../hooks/useSettings";
import { DailyChart } from "../DailyChart";
import { Loaded } from "./Loaded";

interface Props {
  vehicleId: number;
  settings: Settings;
}

export function EcoSection({ vehicleId, settings }: Props) {
  return (
    <Loaded load={getEco} vehicleId={vehicleId}>
      {(eco) => <Eco eco={eco} settings={settings} />}
    </Loaded>
  );
}

/** En dessous, l'écart peut être un hasard. */
const ORDINARY = 3;
/** Au-dessus, on parle de chaleur plutôt que de froid. */
const MILD = 15;

function Eco({ eco, settings }: { eco: EcoHistory; settings: Settings }) {
  const { recent, usual_per_100_km: usual } = eco;
  const weather = settings.config?.weather_enabled === true;
  const scored = eco.days.filter((day) => day.score !== null);

  return (
    <section>
      <h2>Écoconduite</h2>
      {recent.score === null || !recent.effects || usual === null ? (
        <Missing eco={eco} weather={weather} />
      ) : (
        <>
          <p className="headline">
            <strong>{recent.score}</strong>
            <span>{verdict(recent.score)}, sur 30&nbsp;jours</span>
          </p>
          <p className="note">
            100, c'est ta consommation habituelle. Plus haut, c'est mieux.
          </p>

          <h3>Pourquoi</h3>
          <p>
            {oneDecimal.format(recent.per_100_km!)} kWh aux 100 km, contre{" "}
            {oneDecimal.format(usual)} d'habitude. L'écart vient de&nbsp;:
          </p>
          <Effects period={recent} />
          <Advice period={recent} preheat={settings.config?.preheat.enabled === true} />
        </>
      )}

      {eco.weeks.some((week) => week.score !== null) && (
        <DailyChart
          title="Score par semaine"
          total="100 : comme d'habitude"
          kind="line"
          weekly
          domain={scale(eco.weeks)}
          limit={100}
          points={eco.weeks.map(({ start, score }) => ({ day: start, value: score }))}
          format={(value) => whole.format(value)}
        />
      )}
      {eco.months.some((month) => month.score !== null) && <Months months={eco.months} />}
      {scored.length > 0 && <Days days={eco.days} />}
      {eco.split && <Split split={eco.split} />}
      <Method />
    </section>
  );
}

function Missing({ eco, weather }: { eco: EcoHistory; weather: boolean }) {
  if (!weather) {
    return (
      <p>
        Le score demande la température de chaque journée&nbsp;: sans elle, le froid te ferait
        perdre des points. <a href="#automatisations">Active la météo dans Automatisations</a>.
      </p>
    );
  }
  return (
    <p>
      Pas encore assez de journées semblables à comparer. Ta voiture en a{" "}
      {eco.days_with_temperature} avec une température; compte quelques semaines, et plus si
      tes distances changent souvent.
    </p>
  );
}

function verdict(score: number): string {
  if (Math.abs(score - 100) < ORDINARY) return "comme d'habitude pour ces conditions";
  const percent = Math.round(Math.abs(10_000 / score - 100));
  return `environ ${percent} % d'énergie de ${score > 100 ? "moins" : "plus"} que d'habitude pour ces conditions`;
}

/** Toujours au moins de 80 à 120, pour qu'un petit écart paraisse petit. */
function scale(weeks: EcoPeriod[]): [number, number] {
  const scores = weeks.flatMap(({ score }) => score ?? []);
  return [
    Math.min(80, Math.floor(Math.min(...scores) / 10) * 10),
    Math.max(120, Math.ceil(Math.max(...scores) / 10) * 10),
  ];
}

// ----------------------------------------------------------------------
// Causes
// ----------------------------------------------------------------------
const CAUSES: Record<EcoCause, { cold: string; warm: string }> = {
  temperature: { cold: "Froid", warm: "Chaleur" },
  distance: { cold: "Petites distances", warm: "Petites distances" },
  heating: { cold: "Chauffage", warm: "Climatisation" },
  driving: { cold: "Conduite ou route", warm: "Conduite ou route" },
};

const causeName = ({ main, temperature_c }: EcoDay | EcoPeriod) =>
  main && CAUSES[main][isWarm(temperature_c) ? "warm" : "cold"];

const isWarm = (temperature: number | null) => temperature !== null && temperature >= MILD;

function signed(value: number): string {
  const size = oneDecimal.format(Math.abs(value));
  return Math.abs(value) < 0.05 ? size : `${value < 0 ? "−" : "+"}${size}`;
}

function Effects({ period }: { period: EcoPeriod }) {
  const effects = period.effects!;
  const groups = [
    {
      title: "Hors du score",
      rows: [
        ["Température dehors", effects.temperature],
        ["Distance de la journée", effects.distance],
      ],
    },
    {
      title: "Dans le score",
      rows: [
        ["Chauffage et climatisation", effects.heating],
        ["Conduite et route", effects.driving],
      ],
    },
  ] as const;
  return (
    <table className="effects">
      <caption className="sr-only">Écart en kWh aux 100 km, par cause</caption>
      {groups.map(({ title, rows }) => (
        <tbody key={title}>
          <tr>
            <th scope="colgroup" colSpan={2}>
              {title}
            </th>
          </tr>
          {rows.map(([label, value]) => (
            <tr key={label}>
              <th scope="row">{label}</th>
              <td>{signed(value)} kWh</td>
            </tr>
          ))}
        </tbody>
      ))}
    </table>
  );
}

function Advice({ period, preheat }: { period: EcoPeriod; preheat: boolean }) {
  const { advice, effects } = period;
  const warm = isWarm(period.temperature_c);
  const extra = advice && `${oneDecimal.format(effects![advice])} kWh aux 100 km`;
  // Le préchauffage aide contre le froid, et il n'est pas encore réglé.
  const offer = !preheat && !warm && (advice === "heating" || advice === "temperature");
  return (
    <div className="advice-card">
      <Lightbulb />
      <div>
        <h3>Un conseil</h3>
        <p>
          {advice === null && "Rien ne sort de l'ordinaire. Continue comme ça."}
          {advice === "heating" &&
            (warm
              ? `La climatisation a pris ${extra} de plus que d'habitude par la même chaleur. Stationne à l'ombre, et rafraîchis l'auto pendant qu'elle est branchée.`
              : `Le chauffage a pris ${extra} de plus que d'habitude par le même froid. Préchauffe l'auto pendant qu'elle est branchée, puis baisse d'un degré ou deux en gardant le siège et le volant chauffants.`)}
          {advice === "driving" &&
            `À température et distance semblables, tu as pris ${extra} de plus. Vérifie d'abord la pression des pneus, qui baisse avec le froid, puis ta vitesse sur l'autoroute. Le vent et la neige comptent aussi, mais l'application ne les voit pas.`}
          {advice === "distance" &&
            `Les petites distances ont coûté ${extra} de plus, sans toucher à ton score : l'auto se réchauffe pour peu de kilomètres. Regroupe tes courses quand tu peux.`}
          {advice === "temperature" &&
            (warm
              ? `La chaleur a coûté ${extra} de plus, sans toucher à ton score. Rafraîchis l'auto pendant qu'elle est branchée.`
              : `Le froid a coûté ${extra} de plus, sans toucher à ton score. Préchauffe l'auto pendant qu'elle est branchée : cette énergie vient de la prise, pas de la batterie.`)}
        </p>
        {offer && <a href="#automatisations">Régler le préchauffage</a>}
      </div>
    </div>
  );
}

// ----------------------------------------------------------------------
// Détails
// ----------------------------------------------------------------------
function Months({ months }: { months: EcoPeriod[] }) {
  return (
    <>
      <h3>Par mois</h3>
      <table>
        <thead>
          <tr>
            <th scope="col">Mois</th>
            <th scope="col">Score</th>
            <th scope="col">Ce qui a coûté le plus</th>
          </tr>
        </thead>
        <tbody>
          {months.map((month) => (
            <tr key={month.start}>
              <th scope="row">{monthName(month.start.slice(0, 7))}</th>
              <td>{month.score ?? "—"}</td>
              <td>{month.score === null ? "Trop peu de jours" : (causeName(month) ?? "—")}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}

function Days({ days }: { days: EcoDay[] }) {
  return (
    <>
      <h3>Dernières journées</h3>
      <table>
        <thead>
          <tr>
            <th scope="col">Jour</th>
            <th scope="col">Score</th>
            <th scope="col">Ce qui a coûté le plus</th>
          </tr>
        </thead>
        <tbody>
          {days.map((day) => (
            <tr key={day.day}>
              <th scope="row">
                {shortDay.format(new Date(`${day.day}T12:00`))}
                <small>
                  {whole.format(day.distance_km)} km
                  {day.temperature_c !== null &&
                    `, ${whole.format(day.temperature_c).replace("-", "−")} °C`}
                </small>
              </th>
              <td>{day.score ?? "—"}</td>
              <td>{day.score === null ? "Rien de semblable" : (causeName(day) ?? "—")}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="note">
        Une seule journée peut varier de plusieurs points par hasard&nbsp;: fie-toi plutôt aux
        semaines et aux mois.
      </p>
    </>
  );
}

function Split({ split }: { split: EnergySplit }) {
  const posts = [
    { label: "Faire avancer l'auto", value: split.drivetrain_kwh },
    { label: "Chauffage et climatisation", value: split.climate_kwh },
    { label: "Écrans, phares, accessoires", value: split.accessories_kwh },
    { label: "Entretien de la batterie", value: split.battery_care_kwh },
  ];
  const total = posts.reduce((sum, post) => sum + post.value, 0);
  const longest = Math.max(...posts.map((post) => post.value));
  return (
    <>
      <h3>Où va l'énergie</h3>
      <ul className="bars" aria-label="Énergie des 30 derniers jours, par usage">
        {posts.map(({ label, value }) => (
          <li key={label}>
            <span>{label}</span>
            <span className="track">
              <span className="bar" style={{ width: `${(value / longest) * 100}%` }} />
            </span>
            <strong>{whole.format((value / total) * 100)} %</strong>
            <small>{oneDecimal.format(value)} kWh</small>
          </li>
        ))}
      </ul>
      <p className="note">
        Sur 30 jours, selon Hyundai.
        {split.regen_kwh !== null &&
          ` Le freinage a aussi récupéré ${oneDecimal.format(split.regen_kwh)} kWh.`}
      </p>
    </>
  );
}

function Method() {
  return (
    <details className="suggestions">
      <summary>Comment c'est calculé</summary>
      <ul className="advice">
        <li>
          Chaque journée de 5 km ou plus est comparée à 6 à 10 journées de ta propre année, de
          distance semblable et à 5 °C près&nbsp;: la moitié un peu plus froides, l'autre un
          peu plus douces.
        </li>
        <li>
          Le score est leur consommation divisée par la tienne, sur 100. À 105, tu as fait
          mieux d'environ 5 %.
        </li>
        <li>
          Une journée plus froide que toutes les autres n'a pas de score&nbsp;: elle paraîtrait
          mauvaise sans raison.
        </li>
        <li>
          Le score parle d'énergie, pas de sécurité ni de style de conduite. Hyundai ne donne
          ni la vitesse, ni les freinages. Le vent, la neige, l'autoroute et les pneus sont
          tous dans «&nbsp;Conduite et route&nbsp;»&nbsp;: c'est une cause probable, pas une
          certitude.
        </li>
      </ul>
    </details>
  );
}
