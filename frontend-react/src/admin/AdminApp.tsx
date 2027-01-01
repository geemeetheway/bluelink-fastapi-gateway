import {
  Activity,
  ArrowLeft,
  Car,
  HeartPulse,
  KeyRound,
  ScrollText,
  SlidersHorizontal,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiKeyForm } from "../components/ApiKeyForm";
import { useRoute } from "../hooks/useTab";
import { ActivityScreen } from "./ActivityScreen";
import { loadAdminKey, saveAdminKey } from "./api";
import { CarScreen } from "./CarScreen";
import { HealthScreen } from "./HealthScreen";
import { JournalScreen } from "./JournalScreen";
import { ManageScreen } from "./ManageScreen";
import "../App.css";
import "./admin.css";

const SECTIONS = [
  { id: "sante", label: "Santé", Icon: HeartPulse, Screen: HealthScreen },
  { id: "activite", label: "Activité", Icon: Activity, Screen: ActivityScreen },
  { id: "voiture", label: "Voiture", Icon: Car, Screen: CarScreen },
  { id: "journal", label: "Journal", Icon: ScrollText, Screen: JournalScreen },
  { id: "gestion", label: "Gestion", Icon: SlidersHorizontal, Screen: ManageScreen },
];

export default function AdminApp() {
  const [key, setKey] = useState(loadAdminKey);
  const [refused, setRefused] = useState(false);
  const { section } = useRoute();
  const current = SECTIONS.find(({ id }) => id === section) ?? SECTIONS[0];
  const nav = useRef<HTMLElement>(null);

  useEffect(() => {
    const link = nav.current?.querySelector("[aria-current]");
    link?.scrollIntoView({ block: "nearest", inline: "center" });
  }, [current.id, key]);

  const forget = useCallback(() => {
    saveAdminKey("");
    setKey("");
  }, []);
  const handleRefused = useCallback(() => {
    forget();
    setRefused(true);
  }, [forget]);

  return (
    <main className="admin">
      <header className="top">
        <h1>Administration</h1>
        <a className="back" href="#voiture">
          <ArrowLeft />
          Retour à la voiture
        </a>
      </header>

      {!key ? (
        <ApiKeyForm
          title="Clé d'administration"
          hint="C'est la valeur de ADMIN_API_KEY dans ton fichier .env. Elle est oubliée à la fermeture de l'onglet."
          rememberable={false}
          error={refused ? "Clé refusée." : null}
          onSubmit={(next) => {
            saveAdminKey(next);
            setRefused(false);
            setKey(next);
          }}
        />
      ) : (
        <div className="admin-body">
          <nav ref={nav} className="subtabs" aria-label="Sections de l'administration">
            {SECTIONS.map(({ id, label, Icon }) => (
              <a
                key={id}
                href={`#admin/${id}`}
                aria-current={id === current.id ? "page" : undefined}
              >
                <Icon />
                {label}
              </a>
            ))}
          </nav>
          <div className="admin-screen">
            <current.Screen onRefused={handleRefused} />
          </div>
        </div>
      )}
      {key && (
        <footer className="foot">
          <button type="button" className="quiet" onClick={forget}>
            <KeyRound />
            Fermer l'administration
          </button>
        </footer>
      )}
    </main>
  );
}
