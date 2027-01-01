import { CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";
import { getBattery12V } from "../../api/insights";
import { fullDate } from "../../format";
import type { Battery12V, VehicleConfig } from "../../types";
import { DailyChart } from "../DailyChart";
import { Loaded } from "./Loaded";

const RECALL =
  "https://recalls-rappels.canada.ca/fr/avis-rappel/numero-rappel-transports-canada-2024701-hyundai";

interface Props {
  vehicleId: number;
  rule: VehicleConfig["watch_12v"];
}

export function Battery12VSection({ vehicleId, rule }: Props) {
  return (
    <Loaded load={getBattery12V} vehicleId={vehicleId}>
      {(battery) => <Battery battery={battery} rule={rule} />}
    </Loaded>
  );
}

const STATES = {
  ok: { Icon: CircleCheck, tone: "ok", text: "Niveau normal" },
  falling: { Icon: TriangleAlert, tone: "warn", text: "Plus basse que d'habitude" },
  check: { Icon: TriangleAlert, tone: "warn", text: "Basse au dernier relevé, à confirmer" },
  low: { Icon: CircleAlert, tone: "low", text: "Trop basse" },
};

function Battery({ battery, rule }: { battery: Battery12V; rule: Props["rule"] }) {
  if (battery.state === "unknown") {
    return (
      <section>
        <h2>Batterie 12 V</h2>
        <p className="muted">La voiture n'a pas encore donné ce niveau.</p>
      </section>
    );
  }

  const { Icon, tone, text } = STATES[battery.state];
  const missing = battery.needed_days - battery.reference_days;
  return (
    <section>
      <h2>Batterie 12 V</h2>
      <p className="headline">
        <strong>{battery.level} %</strong>
        <span>
          {battery.usual != null
            ? `contre ${battery.usual} % d'habitude`
            : "niveau habituel encore inconnu"}
        </span>
      </p>
      <p className="battery-state" data-tone={tone}>
        <Icon />
        <span>
          {text}
          {battery.read_at && <small>Relevé du {fullDate(battery.read_at)}</small>}
        </span>
      </p>
      {battery.paused && (
        <p>
          Les réveils et le préchauffage automatiques sont en pause pour la ménager. Ils
          reprendront seuls quand le niveau remontera.
        </p>
      )}

      <DailyChart
        title="Niveau le plus bas du jour"
        total={rule.enabled ? `Alerte sous ${rule.threshold} %` : "Alerte désactivée"}
        kind="line"
        domain={[0, 100]}
        limit={rule.enabled ? rule.threshold : undefined}
        points={battery.days.map(({ day, lowest }) => ({ day, value: lowest }))}
        format={(value) => `${value} %`}
      />

      {battery.state !== "ok" && (
        <>
          <h3>Quoi faire</h3>
          <ol className="advice">
            <li>
              Roule ou branche l'auto&nbsp;: la grosse batterie recharge alors la 12 V au
              besoin.
            </li>
            <li>Débranche ce qui reste alimenté à l'arrêt, comme une caméra de bord.</li>
            <li>
              Si le niveau ne remonte pas, fais vérifier la batterie et son circuit de
              recharge. Les Ioniq 5 de 2022 à 2024 sont visées par le{" "}
              <a href={RECALL} target="_blank" rel="noreferrer">
                rappel 2024-701
              </a>
              , même celles déjà réparées pour le rappel précédent&nbsp;:{" "}
              <a href="#historique/rappels">vérifie la tienne</a>.
            </li>
            <li>
              Un témoin ou un message au tableau de bord peut annoncer une perte de
              puissance&nbsp;: arrête-toi dès que c'est sécuritaire.
            </li>
          </ol>
        </>
      )}

      <p className="note">
        {missing > 0
          ? `Il manque ${missing} jour${missing > 1 ? "s" : ""} de relevés pour connaître le niveau habituel de ta voiture. `
          : ""}
        Hyundai donne un pourcentage, pas une tension&nbsp;: c'est la tendance qui compte.{" "}
        <a href="#automatisations">
          {rule.enabled ? "Changer l'alerte" : "Activer l'alerte dans Automatisations"}
        </a>
      </p>
    </section>
  );
}
