import { ArrowRight, KeyRound } from "lucide-react";
import { useState } from "react";
import { ErrorMessage } from "./ErrorMessage";

interface Props {
  title?: string;
  hint?: string;
  /** Offre de garder la clé sur l'appareil */
  rememberable?: boolean;
  error: string | null;
  onSubmit: (key: string, remember: boolean) => void;
}

export function ApiKeyForm({
  title = "Clé d'accès",
  hint = "C'est la valeur de API_KEY dans ton fichier .env.",
  rememberable = true,
  error,
  onSubmit,
}: Props) {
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
      <h2 id="key-title">{title}</h2>
      <p className="muted">{hint}</p>
      <input
        type="password"
        aria-labelledby="key-title"
        autoComplete="off"
        value={key}
        onChange={(event) => setKey(event.target.value)}
        required
      />
      {rememberable && (
        <label className="check">
          <input
            type="checkbox"
            checked={remember}
            onChange={(event) => setRemember(event.target.checked)}
          />
          Garder la clé sur cet appareil, s'il est à toi et verrouillé
        </label>
      )}
      <button type="submit" className="primary">
        Continuer
        <ArrowRight />
      </button>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </form>
  );
}
