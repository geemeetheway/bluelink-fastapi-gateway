import { useState } from "react";

interface Props {
  error: string | null;
  onSubmit: (key: string) => void;
}

export function ApiKeyForm({ error, onSubmit }: Props) {
  const [key, setKey] = useState("");

  return (
    <form
      className="card"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit(key.trim());
      }}
    >
      <h2>Clé d'accès</h2>
      <p className="muted">C'est la valeur de API_KEY dans ton fichier .env.</p>
      <div className="row">
        <input
          type="password"
          aria-label="Clé d'accès"
          autoComplete="off"
          value={key}
          onChange={(event) => setKey(event.target.value)}
          required
        />
        <button type="submit" className="primary">
          Continuer
        </button>
      </div>
      {error && <p className="error">{error}</p>}
    </form>
  );
}
