import { getBattery } from "../../api/insights";
import { monthName, oneDecimal } from "../../format";
import type { BatteryHealth } from "../../types";
import { Loaded } from "./Loaded";

export function BatterySection({ vehicleId }: { vehicleId: number }) {
  return (
    <Loaded load={getBattery} vehicleId={vehicleId}>
      {(battery) => <Battery battery={battery} />}
    </Loaded>
  );
}

function Battery({ battery }: { battery: BatteryHealth }) {
  const [latest] = battery.months;

  return (
    <section>
      <h2>Capacité de la batterie</h2>
      {!latest ? (
        <p className="muted">
          Pas encore assez de données. Il faut, dans un même mois, au moins trois périodes
          entre deux recharges où la batterie baisse de 20 % ou plus, hors grand froid.
        </p>
      ) : (
        <>
          <p className="headline">
            <strong>{latest.percent} %</strong>
            <span>
              de la capacité d'origine, soit environ {oneDecimal.format(latest.capacity_kwh)}{" "}
              kWh
            </span>
          </p>
          <table>
            <caption className="sr-only">Capacité estimée par mois</caption>
            <thead>
              <tr>
                <th scope="col">Mois</th>
                <th scope="col">Capacité</th>
                <th scope="col">D'origine</th>
              </tr>
            </thead>
            <tbody>
              {battery.months.map((month) => (
                <tr key={month.month}>
                  <th scope="row">{monthName(month.month)}</th>
                  <td>
                    {oneDecimal.format(month.capacity_kwh)} ±{" "}
                    {oneDecimal.format(month.margin_kwh)} kWh
                  </td>
                  <td>{month.percent} %</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <p className="note">
        C'est une estimation, pas un diagnostic. Une variation d'un mois à l'autre est
        normale&nbsp;: regarde la tendance sur un an. La capacité d'origine est celle choisie
        dans Automatisations, {oneDecimal.format(battery.reference_kwh)} kWh.
      </p>
    </section>
  );
}
