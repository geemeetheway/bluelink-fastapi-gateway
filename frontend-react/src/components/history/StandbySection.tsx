import { getStandby } from "../../api/insights";
import { oneDecimal, shortDay, whole } from "../../format";
import type { StandbyHistory, StandbyPeriod } from "../../types";
import { Loaded } from "./Loaded";

interface Props {
  vehicleId: number;
  alert: boolean;
}

/** Ce que la grosse batterie perd quand la voiture ne bouge pas */
export function StandbySection({ vehicleId, alert }: Props) {
  return (
    <Loaded load={getStandby} vehicleId={vehicleId}>
      {(standby) => <Standby standby={standby} alert={alert} />}
    </Loaded>
  );
}

function Standby({ standby, alert }: { standby: StandbyHistory; alert: boolean }) {
  const { percent_per_day: rate, kwh_per_day, bands, periods } = standby;
  const unusual = periods.some((period) => period.unusual);

  return (
    <section>
      <h2>Perte à l'arrêt</h2>
      {rate === null ? (
        <p className="muted">
          Pas encore assez de données. Il faut au moins {standby.needed_days} jours de repos au
          total, débranchée et sans rouler.
        </p>
      ) : (
        <p className="headline">
          <strong>{oneDecimal.format(rate)} %</strong>
          <span>par jour, soit environ {oneDecimal.format(kwh_per_day!)} kWh</span>
        </p>
      )}
      {bands.length > 1 && (
        <table>
          <caption className="sr-only">Perte habituelle selon la température</caption>
          <thead>
            <tr>
              <th scope="col">Température dehors</th>
              <th scope="col">Par jour</th>
            </tr>
          </thead>
          <tbody>
            {bands.map((band) => (
              <tr key={band.label}>
                <th scope="row">{band.label}</th>
                <td>{oneDecimal.format(band.percent_per_day)} %</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {periods.length > 0 && (
        <>
          <h3>Derniers stationnements</h3>
          <table>
            <thead>
              <tr>
                <th scope="col">Depuis le</th>
                <th scope="col">Perte</th>
                <th scope="col">Par jour</th>
              </tr>
            </thead>
            <tbody>
              {periods.map((period) => (
                <tr key={period.started_at}>
                  <th scope="row">
                    {shortDay.format(new Date(period.started_at))}
                    <small>{details(period)}</small>
                  </th>
                  <td>
                    {period.loss_percent} %
                    <small>{oneDecimal.format(period.loss_kwh)} kWh</small>
                  </td>
                  <td className={period.unusual ? "flag-line" : undefined}>
                    {period.percent_per_day === null
                      ? "—"
                      : `${oneDecimal.format(period.percent_per_day)} %`}
                    {period.unusual && <small>Inhabituel</small>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {unusual && (
        <>
          <h3>Quoi vérifier</h3>
          <ul className="advice">
            <li>Un appareil branché&nbsp;: caméra de bord, chargeur, prise V2L.</li>
            <li>Le mode utilitaire, s'il est resté actif.</li>
            <li>
              Les réveils à distance, par cette application ou par une autre. Le nombre de
              réveils demandés ici est écrit sous la date.
            </li>
          </ul>
        </>
      )}
      <p className="note">
        Le temps passé branchée, en recharge ou climatisée à distance ne compte pas. Le niveau
        est arrondi au pour cent&nbsp;: une courte période est imprécise, et le froid peut le
        faire baisser un peu sans vraie perte.{" "}
        <a href="#automatisations">
          {alert ? "Changer l'alerte" : "Activer l'alerte dans Automatisations"}
        </a>
      </p>
    </section>
  );
}

function details({ rest_hours, temperature_c, wakes, climate }: StandbyPeriod): string {
  const length =
    rest_hours < 48 ? `${whole.format(rest_hours)} h` : `${whole.format(rest_hours / 24)} j`;
  return [
    length,
    temperature_c !== null && `${whole.format(temperature_c).replace("-", "−")} °C`,
    wakes > 0 && `réveillée ${wakes} fois`,
    climate && "climatisée",
  ]
    .filter(Boolean)
    .join(", ");
}
