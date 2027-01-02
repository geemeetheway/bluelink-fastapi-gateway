import { CircleAlert, CircleCheck, Download, RefreshCw, Trash2, X } from "lucide-react";
import { prepareMap, removeMap } from "../../api/planner";
import { longDate, whole } from "../../format";
import { useAction } from "../../hooks/useAction";
import type { PlannerState } from "../../types";
import { ErrorMessage } from "../ErrorMessage";

const STAGES = {
  download: "Téléchargement de la carte",
  build: "Préparation des routes",
  pack: "Dernière étape",
};

interface Props {
  planner: PlannerState;
  /** Tout est en place : les détails se replient. */
  ready: boolean;
  onChange: (planner: PlannerState) => void;
}

/** La carte et la liste des bornes, gardées sur le serveur. */
export function PlannerSetup({ planner, ready, onChange }: Props) {
  const content = (
    <div className="setup">
      <MapSetup planner={planner} onChange={onChange} />
      <StationSetup stations={planner.stations} />
    </div>
  );
  if (!ready) return content;
  return (
    <details className="suggestions">
      <summary>Carte et bornes</summary>
      {content}
    </details>
  );
}

function MapSetup({ planner, onChange }: Omit<Props, "ready">) {
  const { map } = planner;
  const { busy, error, run } = useAction();
  const act = (action: () => Promise<PlannerState>) => () =>
    void run(async () => onChange(await action()));

  return (
    <section>
      <h3>
        {map.built_at ? <CircleCheck /> : <CircleAlert />}
        La carte des routes
      </h3>
      <p>
        {map.built_at
          ? `Carte « ${map.name} » préparée le ${longDate(map.built_at)}. Une mise à jour de temps en temps suffit.`
          : "Le trajet se calcule ici, avec une carte d'OpenStreetMap. Pour le Québec : environ 1 Go à télécharger une fois, et 6 Go libres pendant la préparation, qui prend quelques minutes."}
      </p>
      {map.stage && (
        <div className="stage" role="status">
          <span>
            {STAGES[map.stage]}
            {map.percent != null && ` : ${map.percent} %`}
          </span>
          <progress
            aria-label={STAGES[map.stage]}
            max={100}
            value={map.percent ?? undefined}
          />
          <p className="note">Tu peux quitter cette page : la préparation continue.</p>
        </div>
      )}
      {map.error && !map.stage && <ErrorMessage>{map.error}</ErrorMessage>}
      {map.stage ? (
        <button type="button" disabled={busy} onClick={act(removeMap)}>
          <X />
          Arrêter
        </button>
      ) : map.built_at ? (
        <div className="pair">
          <button type="button" disabled={busy} onClick={act(prepareMap)}>
            <RefreshCw />
            Mettre à jour
          </button>
          <button type="button" disabled={busy} onClick={act(removeMap)}>
            <Trash2 />
            Effacer
          </button>
        </div>
      ) : (
        <button type="button" className="primary" disabled={busy} onClick={act(prepareMap)}>
          <Download />
          Télécharger la carte
        </button>
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </section>
  );
}

function StationSetup({ stations }: { stations: PlannerState["stations"] }) {
  return (
    <section>
      <h3>
        {stations.configured ? <CircleCheck /> : <CircleAlert />}
        La liste des bornes
      </h3>
      {stations.configured ? (
        <p>
          {stations.fetched_at
            ? `${whole.format(stations.count)} stations rapides au Canada, liste du ${longDate(stations.fetched_at)}.`
            : "Elle se téléchargera avec ton premier voyage, puis une fois par jour au plus."}
        </p>
      ) : (
        <ol className="steps">
          <li>
            Demande une clé gratuite sur{" "}
            <a href="https://developer.nlr.gov/signup/" target="_blank" rel="noreferrer">
              developer.nlr.gov
            </a>
            , le site du département de l'Énergie des États-Unis.
          </li>
          <li>
            Ajoute-la au fichier <code>.env</code>&nbsp;: <code>STATIONS_API_KEY=ta-clé</code>
          </li>
          <li>Redémarre l'application.</li>
        </ol>
      )}
    </section>
  );
}
