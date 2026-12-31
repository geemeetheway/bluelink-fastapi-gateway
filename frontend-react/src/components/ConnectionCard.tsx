import { useState } from "react";
import { errorMessage } from "../api/client";
import { login, sendCode, verifyCode } from "../api/gateway";
import type { CodeMethod, Connection } from "../types";

interface Props {
  connection: Connection;
  onChange: (connection: Connection) => void;
}

const METHOD_LABELS: Record<CodeMethod, string> = {
  email: "Recevoir par courriel",
  sms: "Recevoir par texto",
};

export function ConnectionCard({ connection, onChange }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codeSent, setCodeSent] = useState(false);
  const [code, setCode] = useState("");

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2>Connexion à Hyundai</h2>

      {!connection.code_required && (
        <>
          <p className="muted">Utilise les identifiants de ton fichier .env.</p>
          <button
            type="button"
            className="primary"
            disabled={busy}
            onClick={() => run(async () => onChange(await login()))}
          >
            {busy ? "Connexion…" : "Se connecter"}
          </button>
        </>
      )}

      {connection.code_required && !codeSent && (
        <>
          <p>Hyundai demande un code de vérification.</p>
          <div className="row">
            {connection.code_methods.map((method) => (
              <button
                key={method}
                type="button"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await sendCode(method);
                    setCodeSent(true);
                  })
                }
              >
                {METHOD_LABELS[method]}
              </button>
            ))}
          </div>
        </>
      )}

      {connection.code_required && codeSent && (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void run(async () => onChange(await verifyCode(code.trim())));
          }}
        >
          <p>
            {connection.mode === "mock"
              ? "Mode simulé : entre 123456."
              : "Entre le code que tu viens de recevoir."}
          </p>
          <div className="row">
            <input
              aria-label="Code de vérification"
              inputMode="numeric"
              autoComplete="one-time-code"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              required
            />
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Vérification…" : "Valider"}
            </button>
            <button type="button" disabled={busy} onClick={() => setCodeSent(false)}>
              Renvoyer un code
            </button>
          </div>
        </form>
      )}

      {error && <p className="error">{error}</p>}
    </section>
  );
}
