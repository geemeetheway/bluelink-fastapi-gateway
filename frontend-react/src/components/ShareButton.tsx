import { Copy, Send } from "lucide-react";
import { canShare, useShare } from "../hooks/useShare";

/** Le choix de la personne se fait dans la feuille de partage du téléphone. */
export function ShareButton({ text, disabled = false }: { text: string; disabled?: boolean }) {
  const { result, share } = useShare();
  return (
    <>
      <button
        type="button"
        className="primary"
        disabled={disabled}
        onClick={() => void share(text)}
      >
        {canShare ? <Send /> : <Copy />}
        {canShare ? "Envoyer à quelqu'un" : "Copier le message"}
      </button>
      {result && (
        <p className="note" role="status">
          {result === "copied"
            ? "Message copié. Colle-le où tu veux."
            : "La copie n'a pas fonctionné. Sélectionne le message ci-dessus."}
        </p>
      )}
    </>
  );
}
