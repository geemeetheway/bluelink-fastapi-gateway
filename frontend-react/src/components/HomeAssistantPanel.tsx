import { HouseWifi } from "lucide-react";
import { useEffect, useState } from "react";
import { getHomeAssistant } from "../api/insights";
import { useNow } from "../hooks/useNow";
import type { Settings } from "../hooks/useSettings";
import type { HomeAssistantLink, VehicleConfig } from "../types";
import { Panel } from "./Panel";
import { Switch } from "./Switch";

interface Props {
  config: VehicleConfig;
  update: Settings["update"];
}

export function HomeAssistantPanel({ config, update }: Props) {
  const [link, setLink] = useState<HomeAssistantLink | null>(null);
  const now = useNow(15_000);

  useEffect(() => {
    let cancelled = false;
    getHomeAssistant().then(
      (loaded) => !cancelled && setLink(loaded),
      () => undefined,
    );
    return () => {
      cancelled = true;
    };
  }, [now]);

  if (!link) return null;
  if (!link.configured) {
    return (
      <Panel icon={HouseWifi} title="Home Assistant" state="Non configuré">
        <p className="note">
          Pour voir et commander ta voiture dans Home Assistant, remplis <code>MQTT_HOST</code>{" "}
          dans le fichier <code>.env</code> de ton serveur. Les étapes sont dans le README.
        </p>
      </Panel>
    );
  }
  return (
    <Panel
      icon={HouseWifi}
      title="Home Assistant"
      state={link.connected ? "Connecté" : "Déconnecté"}
      tone={link.connected ? "active" : "warn"}
    >
      {link.problem && (
        <p className="flag-line" role="status">
          {link.problem}
        </p>
      )}
      <p className="note">
        Home Assistant peut verrouiller, climatiser et recharger, jusqu'à 12 commandes par
        heure. Il ne reçoit pas la position de la voiture.
      </p>
      <Switch
        label="Permettre aussi de déverrouiller"
        checked={config.home_assistant.allow_unlock}
        onChange={(allow_unlock) => update({ home_assistant: { allow_unlock } })}
      >
        Toute personne ou automatisation de ta maison pourra alors ouvrir ta voiture.
      </Switch>
    </Panel>
  );
}
