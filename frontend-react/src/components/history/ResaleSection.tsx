import { FileDown } from "lucide-react";
import { useState } from "react";
import { downloadResale, getMaintenance } from "../../api/insights";
import { useAction } from "../../hooks/useAction";
import type { ResaleSection as Part, Vehicle } from "../../types";
import { ErrorMessage } from "../ErrorMessage";
import { Switch } from "../Switch";
import { Loaded } from "./Loaded";

const PARTS: [Part, string][] = [
  ["kilometres", "Kilomètres"],
  ["battery", "Capacité de la batterie"],
  ["charging", "Habitudes de recharge"],
  ["maintenance", "Entretien et pneus"],
  ["recalls", "Rappels de sécurité"],
];

export function ResaleSection({ vehicle }: { vehicle: Vehicle }) {
  return (
    <Loaded load={getMaintenance} vehicleId={vehicle.id}>
      {({ log }) => (
        <Resale
          vehicle={vehicle}
          documents={log.filter((entry) => entry.receipt !== null).length}
        />
      )}
    </Loaded>
  );
}

function Resale({ vehicle, documents }: { vehicle: Vehicle; documents: number }) {
  const [parts, setParts] = useState(() => PARTS.map(([part]) => part));
  const [vin, setVin] = useState(false);
  const [receipts, setReceipts] = useState(false);
  const { busy, error, run } = useAction();
  const upkeep = parts.includes("maintenance");

  return (
    <section className="resale">
      <h2>Dossier de revente</h2>
      <p>
        Un PDF à remettre à un acheteur. Aucune position, aucun trajet et aucune adresse n'y
        sont ajoutés. Les coûts et les notes n'y sont pas non plus.
      </p>
      <fieldset>
        <legend>Ce qu'il contient</legend>
        {PARTS.map(([part, label]) => (
          <Switch
            key={part}
            label={label}
            checked={parts.includes(part)}
            onChange={(on) =>
              setParts(on ? [...parts, part] : parts.filter((other) => other !== part))
            }
          />
        ))}
      </fieldset>
      <fieldset>
        <legend>Plus délicat</legend>
        {vehicle.vin && (
          <Switch label="Numéro de série" checked={vin} onChange={setVin}>
            Pour un acheteur sérieux seulement. Ne le mets pas dans une annonce.
          </Switch>
        )}
        {documents > 0 && upkeep ? (
          <Switch label="Documents du carnet" checked={receipts} onChange={setReceipts}>
            {documents === 1
              ? "Le document est ajouté tel quel"
              : `Les ${documents} documents sont ajoutés tels quels`}
            . Ton nom, ton adresse ou le numéro de série peuvent y paraître.
          </Switch>
        ) : (
          <p className="note">
            {upkeep ? (
              <>
                Une facture ou un test de batterie du concessionnaire se joint à sa ligne du{" "}
                <a href="#historique/entretien">carnet d'entretien</a>.
              </>
            ) : (
              "Les documents du carnet viennent avec la partie Entretien."
            )}
          </p>
        )}
      </fieldset>
      <button
        type="button"
        className="primary"
        disabled={busy || parts.length === 0}
        onClick={() =>
          void run(() =>
            downloadResale(vehicle.id, {
              section: parts,
              vin,
              receipts: receipts && upkeep && documents > 0,
            }),
          )
        }
      >
        <FileDown />
        {busy ? "Préparation" : "Créer le PDF"}
      </button>
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <p className="note">
        Relis-le avant de le remettre. Les titres du carnet et les noms des pneus y sont repris
        comme tu les as écrits.
      </p>
    </section>
  );
}
