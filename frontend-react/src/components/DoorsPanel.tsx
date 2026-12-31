import { Lock, LockOpen } from "lucide-react";
import { useState } from "react";
import { UNKNOWN } from "../format";
import type { CommandRunner } from "../hooks/useCommand";

import { Panel } from "./Panel";

interface Props {
  locked: boolean | null;
  command: CommandRunner;
}

export function DoorsPanel({ locked, command }: Props) {
  const [confirming, setConfirming] = useState(false);
  const state = locked == null ? UNKNOWN : locked ? "Verrouillées" : "Déverrouillées";

  return (
    <Panel
      icon={locked === false ? LockOpen : Lock}
      title="Portes"
      state={state}
      tone={locked === false ? "warn" : "neutral"}
    >
      <fieldset disabled={command.busy}>
        <legend className="sr-only">Commandes des portes</legend>
        {/* Les deux commandes restent offertes : l'état affiché peut dater. */}
        {confirming ? (
          <>
            <p className="confirm">Déverrouiller la voiture ?</p>
            <div className="pair">
              <button
                type="button"
                className="danger"
                onClick={() => {
                  setConfirming(false);
                  void command.send("Déverrouillage", "unlock");
                }}
              >
                <LockOpen />
                Déverrouiller
              </button>
              <button type="button" autoFocus onClick={() => setConfirming(false)}>
                Annuler
              </button>
            </div>
          </>
        ) : (
          <div className="pair">
            <button
              type="button"
              className="primary"
              onClick={() => void command.send("Verrouillage", "lock")}
            >
              <Lock />
              Verrouiller
            </button>
            <button type="button" onClick={() => setConfirming(true)}>
              <LockOpen />
              Déverrouiller
            </button>
          </div>
        )}
      </fieldset>
    </Panel>
  );
}
