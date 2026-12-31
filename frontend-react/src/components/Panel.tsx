import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

interface Props {
  icon: LucideIcon;
  title: string;
  state: string;
  tone?: "neutral" | "active" | "warn";
  children: ReactNode;
}

/** Une fonction de la voiture : son état et ses commandes, ensemble. */
export function Panel({ icon: Icon, title, state, tone = "neutral", children }: Props) {
  return (
    <section className="panel" data-tone={tone}>
      <header>
        <Icon />
        <h2>{title}</h2>
        <p className="state">{state}</p>
      </header>
      {children}
    </section>
  );
}
