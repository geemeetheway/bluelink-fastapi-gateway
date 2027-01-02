import { Car, ChartColumn, Zap } from "lucide-react";
import type { Tab } from "../hooks/useTab";

const ITEMS = [
  { tab: "voiture", label: "Voiture", Icon: Car },
  { tab: "historique", label: "Historique", Icon: ChartColumn },
  { tab: "automatisations", label: "Automatisations", Icon: Zap },
] as const;

export function TabBar({ current }: { current: Tab }) {
  // Le planificateur de voyage s'ouvre depuis l'écran de la voiture.
  const shown = current === "voyage" ? "voiture" : current;
  return (
    <nav className="tabs" aria-label="Écrans">
      {ITEMS.map(({ tab, label, Icon }) => (
        <a key={tab} href={`#${tab}`} aria-current={tab === shown ? "page" : undefined}>
          <Icon />
          {label}
        </a>
      ))}
    </nav>
  );
}
