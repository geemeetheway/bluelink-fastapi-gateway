import { Map as MapIcon, MapPin, Search, X } from "lucide-react";
import { lazy, Suspense, useCallback, useMemo, useState } from "react";
import { searchPlaces } from "../../api/planner";
import { useAction } from "../../hooks/useAction";
import type { Place } from "../../types";
import { ErrorMessage } from "../ErrorMessage";

const ZoneMap = lazy(() => import("../ZoneMap"));

interface Props {
  /** « Destination » ou « Départ » */
  label: string;
  value: Place | null;
  onChange: (place: Place | null) => void;
  /** La recherche par nom est offerte. */
  search: boolean;
}

export function PlacePicker({ label, value, onChange, search }: Props) {
  const [text, setText] = useState("");
  const [found, setFound] = useState<Place[] | null>(null);
  const [mapShown, setMapShown] = useState(!search);
  const { busy, error, run } = useAction();
  const pick = useCallback(
    (latitude: number, longitude: number) =>
      onChange({ name: "Point choisi sur la carte", latitude, longitude }),
    [onChange],
  );
  const zones = useMemo(
    () =>
      value
        ? [
            {
              name: label,
              latitude: value.latitude,
              longitude: value.longitude,
              radius_m: 300,
            },
          ]
        : [],
    [label, value],
  );

  function choose(place: Place) {
    onChange(place);
    setFound(null);
    setText("");
  }

  return (
    <div className="place" role="group" aria-label={label}>
      <span className="stepper-label">{label}</span>
      {value ? (
        <p className="chosen">
          <MapPin />
          <span>{value.name}</span>
          <button
            type="button"
            className="icon-only"
            aria-label={`Changer : ${label}`}
            onClick={() => onChange(null)}
          >
            <X />
          </button>
        </p>
      ) : (
        search && (
          <form
            className="search"
            onSubmit={(event) => {
              event.preventDefault();
              void run(async () => setFound(await searchPlaces(text)));
            }}
          >
            <input
              type="search"
              aria-label={`Chercher : ${label}`}
              placeholder="Ville ou adresse"
              minLength={2}
              maxLength={200}
              required
              value={text}
              onChange={(event) => setText(event.target.value)}
            />
            <button type="submit" disabled={busy}>
              <Search />
              Chercher
            </button>
          </form>
        )
      )}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {!value && found && (
        <ul className="found" aria-label="Résultats">
          {found.length === 0 && <li className="muted">Aucun endroit trouvé.</li>}
          {found.map((place) => (
            <li key={`${place.latitude},${place.longitude}`}>
              <button type="button" onClick={() => choose(place)}>
                <MapPin />
                <span>{place.name}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {search && (
        <button type="button" className="quiet" onClick={() => setMapShown(!mapShown)}>
          <MapIcon />
          {mapShown ? "Fermer la carte" : "Choisir sur la carte"}
        </button>
      )}
      {mapShown && (
        <>
          <Suspense fallback={<p className="muted">Chargement de la carte</p>}>
            <ZoneMap zones={zones} car={null} onPick={pick} />
          </Suspense>
          <p className="note">Touche la carte. Ses images viennent d'OpenStreetMap.</p>
        </>
      )}
    </div>
  );
}
