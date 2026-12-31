import { ArrowRight, KeyRound } from "lucide-react";
import { useState } from "react";
import { ErrorMessage } from "./ErrorMessage";

interface Props {
  error: string | null;
  onSubmit: (key: string, remember: boolean) => void;
}

export function ApiKeyForm({ error, onSubmit }: Props) {
  const [key, setKey] = useState("");
  const [remember, setRemember] = useState(false);

  return (
    <form
      className="gate"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit(key.trim(), remember);
      }}
    >
      <KeyRound className="gate-icon" />
      <h2 id="key-title">Clé d'accès</h2>
      <p className="muted">C'est la valeur de API_KEY dans ton fichier .env.</p>
      <input
        type="password"
        aria-labelledby="key-title"
        autoComplete="off"
        value={key}
        onChange={(event) => setKey(event.target.value)}
        required
      />
      <label className="check">
        <input
          type="checkbox"
          checked={remember}
          onChange={(event) => setRemember(event.target.checked)}
        />
        Garder la clé sur cet appareil, s'il est à toi et verrouillé
      </label>
      <button type="submit" className="primary">
        Continuer
        <ArrowRight />
      </button>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </form>
  );
}
