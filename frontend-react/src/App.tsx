import { FlaskConical, Gauge, KeyRound, LoaderCircle } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { clearApiKey, errorMessage, httpStatus, loadApiKey, saveApiKey } from "./api/client";
import { getConnection, importVehicles, listVehicles } from "./api/gateway";
import { ApiKeyForm } from "./components/ApiKeyForm";
import { ConnectionCard } from "./components/ConnectionCard";
import { ErrorMessage } from "./components/ErrorMessage";
import { VehiclePanel } from "./components/VehiclePanel";
import type { Connection, Vehicle } from "./types";
import "./App.css";

export default function App() {
  const [apiKey, setApiKey] = useState(loadApiKey);
  const [connection, setConnection] = useState<Connection | null>(null);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const forgetKey = useCallback(() => {
    clearApiKey();
    setApiKey("");
    setConnection(null);
    setVehicles([]);
  }, []);

  const handleError = useCallback(
    (cause: unknown) => {
      if (httpStatus(cause) === 401) {
        forgetKey();
      } else if (httpStatus(cause) === 409) {
        // Session Hyundai expirée : réafficher la connexion.
        getConnection().then(setConnection, (next) => setError(errorMessage(next)));
      }
    },
    [forgetKey],
  );

  useEffect(() => {
    if (!apiKey) return;
    let cancelled = false;
    Promise.all([getConnection(), listVehicles()])
      .then(([current, known]) => {
        if (cancelled) return;
        setError(null);
        setConnection(current);
        setVehicles(known);
      })
      .catch((cause) => {
        if (cancelled) return;
        setError(errorMessage(cause));
        handleError(cause);
      });
    return () => {
      cancelled = true;
    };
  }, [apiKey, handleError]);

  async function handleConnection(next: Connection) {
    setConnection(next);
    if (!next.connected) return;
    try {
      await importVehicles();
      setVehicles(await listVehicles());
      setError(null);
    } catch (cause) {
      setError(errorMessage(cause));
    }
  }

  // Par défaut, un véhicule lié au compte Hyundai plutôt qu'un ajouté à la main.
  const selected =
    vehicles.find((vehicle) => vehicle.id === selectedId) ??
    vehicles.find((vehicle) => vehicle.external_id) ??
    vehicles[0];

  return (
    <main>
      <header className="top">
        <h1>{selected ? vehicleLabel(selected) : "Bluelink Gateway"}</h1>
        {vehicles.length > 1 && selected && (
          <select
            aria-label="Véhicule"
            value={selected.id}
            onChange={(event) => setSelectedId(Number(event.target.value))}
          >
            {vehicles.map((vehicle) => (
              <option key={vehicle.id} value={vehicle.id}>
                {vehicleLabel(vehicle)}
              </option>
            ))}
          </select>
        )}
      </header>

      {connection?.mode === "mock" && (
        <p className="banner">
          <FlaskConical />
          Mode simulé : aucune commande n'est envoyée à une vraie voiture.
        </p>
      )}

      {!apiKey && (
        <ApiKeyForm
          error={error}
          onSubmit={(key, remember) => {
            saveApiKey(key, remember);
            setApiKey(key);
          }}
        />
      )}
      {apiKey && error && <ErrorMessage>{error}</ErrorMessage>}
      {apiKey && !connection && !error && (
        <p className="loading" role="status">
          <LoaderCircle className="spin" />
          Chargement
        </p>
      )}

      {connection && !connection.connected && (
        <ConnectionCard
          connection={connection}
          onChange={(next) => void handleConnection(next)}
        />
      )}
      {connection && selected && (
        <VehiclePanel
          key={selected.id}
          vehicle={selected}
          connected={connection.connected}
          onError={handleError}
        />
      )}
      {apiKey && (
        <footer className="foot">
          <a className="quiet" href="#admin">
            <Gauge />
            Administration
          </a>
          <button type="button" className="quiet" onClick={forgetKey}>
            <KeyRound />
            Oublier la clé sur cet appareil
          </button>
        </footer>
      )}
    </main>
  );
}

function vehicleLabel(vehicle: Vehicle): string {
  return vehicle.nickname || vehicle.vin || `Véhicule ${vehicle.id}`;
}
