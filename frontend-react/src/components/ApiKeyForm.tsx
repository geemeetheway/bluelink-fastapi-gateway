import { useState } from "react";

interface Props {
  error: string | null;
  onSubmit: (key: string, remember: boolean) => void;
}

export function ApiKeyForm({ error, onSubmit }: Props) {
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(false);

  return (
    <form
      className="card"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit(key.trim(), remember);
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
      <label className="check">
        <input
          type="checkbox"
          checked={remember}
          onChange={(event) => setRemember(event.target.checked)}
        />
        Garder la clé sur cet appareil (seulement s'il est à toi et verrouillé)
      </label>
      {error && <p className="error">{error}</p>}
    </form>
  );
}
