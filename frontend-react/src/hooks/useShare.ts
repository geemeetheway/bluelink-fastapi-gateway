import { useState } from "react";
import { copy } from "../clipboard";

/** La feuille de partage demande une adresse https, et un appareil qui en a une. */
export const canShare = typeof navigator.share === "function";

/** Ouvre la feuille de partage du téléphone. Sans elle, copie le message. */
export function useShare() {
  const [result, setResult] = useState<"copied" | "failed" | null>(null);

  async function share(text: string) {
    setResult(null);
    if (canShare) {
      try {
        await navigator.share({ text });
        return;
      } catch (error) {
        // Feuille refermée sans choisir personne : rien à dire.
        if (error instanceof DOMException && error.name === "AbortError") return;
      }
    }
    setResult(copy(text) ? "copied" : "failed");
  }

  return { result, share };
}
