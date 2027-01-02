import { LoaderCircle, LockOpen, Mic, Square, Volume2 } from "lucide-react";
import { useState } from "react";
import { errorMessage } from "../api/client";
import { say } from "../api/gateway";
import type { CommandRunner } from "../hooks/useCommand";
import { speak, useSpeech } from "../hooks/useSpeech";
import type { Spoken } from "../types";
import { ErrorMessage } from "./ErrorMessage";
import { Panel } from "./Panel";
import { ShareButton } from "./ShareButton";

interface Props {
  vehicleId: number;
  command: CommandRunner;
  /** Après une commande : relire l'état de la voiture */
  onDone: () => void;
}

export function VoicePanel({ vehicleId, command, onDone }: Props) {
  const [heard, setHeard] = useState<string | null>(null);
  const [answer, setAnswer] = useState<Spoken | null>(null);
  const [waiting, setWaiting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function ask(text: string) {
    setHeard(text);
    setWaiting(true);
    try {
      const reply = await say(text, vehicleId);
      setAnswer(reply);
      speak(reply.message);
      // Un calcul ne change rien à la voiture.
      if (reply.ok && !reply.share) onDone();
    } catch (cause) {
      setError(errorMessage(cause));
    } finally {
      setWaiting(false);
    }
  }

  const speech = useSpeech((text) => void ask(text));
  const words = speech.listening ? speech.partial : heard;

  return (
    <Panel
      icon={Mic}
      title="À la voix"
      state={speech.listening ? "J'écoute" : ""}
      tone={speech.listening ? "active" : "neutral"}
    >
      {speech.listening ? (
        <button type="button" onClick={speech.stop}>
          <Square />
          Arrêter
        </button>
      ) : (
        <button
          type="button"
          className="primary"
          disabled={waiting || command.busy}
          onClick={() => {
            setHeard(null);
            setAnswer(null);
            setError(null);
            speech.listen();
          }}
        >
          <Mic />
          Parler
        </button>
      )}

      {words && <p className="heard">« {words} »</p>}
      {waiting && (
        <p className="loading" role="status">
          <LoaderCircle className="spin" />
          J'attends la réponse de la voiture
        </p>
      )}
      {answer && !waiting && (
        <p className="spoken" role="status">
          <Volume2 />
          {answer.message}
        </p>
      )}
      {answer?.share && !waiting && (
        <>
          <blockquote className="message">{answer.share}</blockquote>
          <ShareButton text={answer.share} />
        </>
      )}
      {answer?.needs_confirmation && (
        <button
          type="button"
          className="danger"
          onClick={() => {
            setAnswer(null);
            void command.send("Déverrouillage", "unlock");
          }}
        >
          <LockOpen />
          Déverrouiller
        </button>
      )}
      {(speech.error ?? error) && <ErrorMessage>{speech.error ?? error}</ErrorMessage>}
      {!words && !speech.error && (
        <p className="note">
          « Barre les portes », « chauffe l'auto à 22 degrés », « combien de batterie », « à
          quelle heure j'arrive au chalet ». Ta voix est transcrite par ton navigateur : dans
          Chrome, elle passe par Google.
        </p>
      )}
    </Panel>
  );
}
