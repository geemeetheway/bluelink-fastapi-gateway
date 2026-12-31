import { CircleAlert, CircleCheck, LoaderCircle, X } from "lucide-react";
import { useEffect, useEffectEvent } from "react";
import type { Notice } from "../hooks/useCommand";
import { Elapsed } from "./Elapsed";

interface Props {
  notice: Notice | null;
  onDismiss: () => void;
}

const SUCCESS_VISIBLE_MS = 6_000;

/** Suivi de la commande, fixé en bas pour rester visible où que soit la page. */
export function CommandStatus({ notice, onDismiss }: Props) {
  const dismiss = useEffectEvent(onDismiss);

  useEffect(() => {
    if (notice?.kind !== "ok") return;
    const timer = setTimeout(() => dismiss(), SUCCESS_VISIBLE_MS);
    return () => clearTimeout(timer);
  }, [notice]);

  return (
    <div className="command-status" data-kind={notice?.kind} role="status">
      {notice && (
        <div>
          {notice.kind === "pending" && <LoaderCircle className="spin" />}
          {notice.kind === "ok" && <CircleCheck />}
          {notice.kind === "error" && <CircleAlert />}
          <p>{notice.text}</p>
          {notice.kind === "pending" && <Elapsed />}
          {notice.kind === "error" && (
            <button type="button" aria-label="Fermer le message" onClick={onDismiss}>
              <X />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
