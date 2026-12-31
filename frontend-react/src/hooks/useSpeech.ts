import { useEffect, useRef, useState } from "react";

/** Le strict nécessaire de l'API de reconnaissance vocale, absente des types standards. */
interface Recognition {
  lang: string;
  interimResults: boolean;
  onresult: (event: {
    results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }>;
  }) => void;
  onerror: (event: { error: string }) => void;
  onend: () => void;
  start: () => void;
  abort: () => void;
}

type RecognitionClass = new () => Recognition;

const scope = window as unknown as {
  SpeechRecognition?: RecognitionClass;
  webkitSpeechRecognition?: RecognitionClass;
};
const RecognitionImpl = scope.SpeechRecognition ?? scope.webkitSpeechRecognition;

const ERRORS: Record<string, string> = {
  "not-allowed": "Le micro est bloqué. Autorise-le dans les réglages du site.",
  "service-not-allowed": "Le micro est bloqué. Autorise-le dans les réglages du site.",
  "no-speech": "Je n'ai rien entendu.",
  "audio-capture": "Aucun micro trouvé.",
  network: "La reconnaissance vocale demande Internet.",
};

/** Le navigateur n'ouvre le micro que sur une adresse https, ou sur cet ordinateur. */
export const canListen = RecognitionImpl !== undefined && window.isSecureContext;

export function useSpeech(onHeard: (text: string) => void) {
  const [listening, setListening] = useState(false);
  const [partial, setPartial] = useState("");
  const [error, setError] = useState<string | null>(null);
  const current = useRef<Recognition | null>(null);

  useEffect(() => () => current.current?.abort(), []);

  function listen() {
    if (!RecognitionImpl) return;
    window.speechSynthesis?.cancel();
    const recognition = new RecognitionImpl();
    recognition.lang = "fr-CA";
    recognition.interimResults = true;
    recognition.onresult = ({ results }) => {
      const last = results[results.length - 1];
      setPartial(last[0].transcript);
      if (last.isFinal) onHeard(last[0].transcript);
    };
    recognition.onerror = ({ error: code }) => {
      if (code !== "aborted") setError(ERRORS[code] ?? "Le micro n'a pas fonctionné.");
    };
    recognition.onend = () => setListening(false);
    current.current = recognition;
    setPartial("");
    setError(null);
    setListening(true);
    recognition.start();
  }

  return { listening, partial, error, listen, stop: () => current.current?.abort() };
}

/** Lit la réponse à voix haute, si le téléphone a une voix. */
export function speak(text: string) {
  if (!("speechSynthesis" in window)) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = "fr-CA";
  window.speechSynthesis.cancel();
  window.speechSynthesis.speak(utterance);
}
