import { Trash2 } from "lucide-react";

interface Props {
  question: string;
  action?: string;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Remplace le bouton qui efface; le choix prudent reçoit le focus. */
export function Confirm({ question, action = "Effacer", onConfirm, onCancel }: Props) {
  return (
    <div className="confirm-block">
      <p className="confirm">{question}</p>
      <div className="pair">
        <button type="button" className="danger" onClick={onConfirm}>
          <Trash2 />
          {action}
        </button>
        <button type="button" autoFocus onClick={onCancel}>
          Annuler
        </button>
      </div>
    </div>
  );
}
