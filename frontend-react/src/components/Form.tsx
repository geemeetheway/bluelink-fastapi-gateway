import { Check } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { localToday } from "../format";
import { useAction } from "../hooks/useAction";
import { Confirm } from "./Confirm";
import { ErrorMessage } from "./ErrorMessage";

interface FieldProps {
  label: string;
  hint?: string;
  value: string;
  onChange: (value: string) => void;
  type?: "text" | "number" | "date" | "time";
  required?: boolean;
  min?: number;
  max?: number;
  step?: number;
  maxLength?: number;
  /** Identifiant d'une liste de suggestions */
  list?: string;
}

export function Field({ label, hint, value, onChange, type = "text", ...rest }: FieldProps) {
  return (
    <label className={type === "text" ? "field wide" : "field"}>
      <span>
        {label}
        {hint && <small>{hint}</small>}
      </span>
      <input
        {...rest}
        type={type}
        inputMode={type === "number" ? (rest.step ? "decimal" : "numeric") : undefined}
        max={type === "date" ? localToday() : rest.max}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

interface FormProps {
  submit: string;
  onSubmit: () => Promise<void>;
  onCancel: () => void;
  remove?: { label: string; question: string; action: () => Promise<void> };
  children: ReactNode;
}

export function Form({ submit, onSubmit, onCancel, remove, children }: FormProps) {
  const { busy, error, run } = useAction();
  const [confirming, setConfirming] = useState(false);

  function send(event: FormEvent) {
    event.preventDefault();
    void run(onSubmit);
  }

  if (confirming && remove) {
    return (
      <>
        <Confirm
          question={remove.question}
          action={remove.label}
          onConfirm={() => void run(remove.action).then(() => setConfirming(false))}
          onCancel={() => setConfirming(false)}
        />
        {error && <ErrorMessage>{error}</ErrorMessage>}
      </>
    );
  }
  return (
    <form className="task-form" onSubmit={send}>
      {children}
      {error && <ErrorMessage>{error}</ErrorMessage>}
      <div className="pair">
        <button type="submit" className="primary" disabled={busy}>
          <Check />
          {submit}
        </button>
        <button type="button" onClick={onCancel}>
          Annuler
        </button>
      </div>
      {remove && (
        <button type="button" className="quiet" onClick={() => setConfirming(true)}>
          {remove.label}
        </button>
      )}
    </form>
  );
}
