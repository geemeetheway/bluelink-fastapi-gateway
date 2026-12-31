import { LoaderCircle, LogIn, Mail, MessageSquare, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "../api/client";
import { login, sendCode, verifyCode } from "../api/gateway";
import type { CodeMethod, Connection } from "../types";
import { ErrorMessage } from "./ErrorMessage";

interface Props {
  connection: Connection;
  onChange: (connection: Connection) => void;
}

const METHODS: Record<CodeMethod, { label: string; Icon: typeof Mail }> = {
  email: { label: "Par courriel", Icon: Mail },
  sms: { label: "Par texto", Icon: MessageSquare },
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
    <section className="gate">
      <ShieldCheck className="gate-icon" />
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
            {busy ? <LoaderCircle className="spin" /> : <LogIn />}
            {busy ? "Connexion en cours" : "Se connecter"}
          </button>
        </>
      )}

      {connection.code_required && !codeSent && (
        <>
          <p>Hyundai demande un code de vérification. Comment veux-tu le recevoir ?</p>
          <div className="pair">
            {connection.code_methods.map((method) => {
              const { label, Icon } = METHODS[method];
              return (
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
                  <Icon />
                  {label}
                </button>
              );
            })}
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
          <input
            className="code"
            aria-label="Code de vérification"
            inputMode="numeric"
            autoComplete="one-time-code"
            value={code}
            onChange={(event) => setCode(event.target.value)}
            autoFocus
            required
          />
          <div className="pair">
            <button type="submit" className="primary" disabled={busy}>
              {busy ? "Vérification" : "Valider"}
            </button>
            <button type="button" disabled={busy} onClick={() => setCodeSent(false)}>
              Renvoyer un code
            </button>
          </div>
        </form>
      )}

      {error && <ErrorMessage>{error}</ErrorMessage>}
    </section>
  );
}
