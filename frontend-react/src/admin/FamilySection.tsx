import { Check, Copy, Share2, Trash2, UserPlus } from "lucide-react";
import { useState } from "react";
import { copy } from "../clipboard";
import { ErrorMessage } from "../components/ErrorMessage";
import { Switch } from "../components/Switch";
import { fullDate } from "../format";
import { addFamilyAccess, deleteFamilyAccess, getFamilyAccess, sharePosition } from "./api";
import type { FamilyAccess } from "./types";
import { useLoaded } from "./useLoaded";
import { useReloadingAction, type RunAction } from "./useReloadingAction";

interface Invitation {
  id: number;
  name: string;
  link: string;
}

export function FamilySection({ onRefused }: { onRefused: () => void }) {
  const { data, error, reload } = useLoaded(getFamilyAccess, onRefused);
  const action = useReloadingAction(reload);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [invitation, setInvitation] = useState<Invitation | null>(null);

  async function add() {
    setBusy(true);
    await action.run(async () => {
      const { id, key, ...access } = await addFamilyAccess(name.trim());
      // Après le # : la clé n'est pas envoyée au serveur quand le lien s'ouvre.
      const link = `${window.location.origin}/#famille/${key}`;
      setInvitation({ id, name: access.name, link });
      setName("");
    });
    setBusy(false);
  }

  return (
    <section>
      <h2>Famille</h2>
      <p className="note">
        Chaque personne voit la batterie, l'autonomie, la recharge et les portes. Elle ne peut
        rien commander, rien régler, ni réveiller la voiture.
      </p>
      {(error ?? action.error) && <ErrorMessage>{error ?? action.error}</ErrorMessage>}
      {invitation && (
        <InvitationPanel
          key={invitation.id}
          invitation={invitation}
          onDone={() => setInvitation(null)}
        />
      )}
      <ul className="managed">
        {data?.map((access) => (
          <AccessRow
            key={access.id}
            access={access}
            run={action.run}
            onRemoved={() =>
              setInvitation((shown) => (shown?.id === access.id ? null : shown))
            }
          />
        ))}
      </ul>
      <form
        className="rename"
        onSubmit={(event) => {
          event.preventDefault();
          void add();
        }}
      >
        <input
          type="text"
          aria-label="Nom de la personne"
          placeholder="Nom de la personne"
          autoComplete="off"
          maxLength={40}
          value={name}
          onChange={(event) => setName(event.target.value)}
        />
        <button type="submit" disabled={busy || !name.trim()}>
          <UserPlus />
          Donner un accès
        </button>
      </form>
    </section>
  );
}

interface AccessRowProps {
  access: FamilyAccess;
  run: RunAction;
  onRemoved: () => void;
}

function AccessRow({ access, run, onRemoved }: AccessRowProps) {
  const [shown, setShown] = useState(access.show_position);

  async function share(next: boolean) {
    setShown(next);
    try {
      await sharePosition(access.id, next);
    } catch (cause) {
      setShown(!next);
      throw cause;
    }
  }

  return (
    <li className="access">
      <div>
        <p className="name">{access.name}</p>
        <p className="muted">
          {access.last_used_at
            ? `Dernière utilisation le ${fullDate(access.last_used_at)}`
            : "Jamais utilisé"}
        </p>
      </div>
      <div className="row-actions">
        <button
          type="button"
          aria-label={`Retirer l'accès de ${access.name}`}
          onClick={() => {
            onRemoved();
            void run(() => deleteFamilyAccess(access.id));
          }}
        >
          <Trash2 />
          Retirer l'accès
        </button>
      </div>
      <Switch
        label="Montrer la position"
        checked={shown}
        onChange={(next) => void run(() => share(next))}
      />
    </li>
  );
}

const LOCAL = ["localhost", "127.0.0.1", "[::1]"];

function InvitationPanel({
  invitation: { name, link },
  onDone,
}: {
  invitation: Invitation;
  onDone: () => void;
}) {
  const [copied, setCopied] = useState<boolean | null>(null);

  return (
    <div className="panel invitation">
      <h3>Lien pour {name}</h3>
      <p>
        Envoie-le maintenant : il n'est affiché qu'une fois. Ne l'envoie qu'à cette personne.
      </p>
      <input
        type="text"
        readOnly
        aria-label={`Lien pour ${name}`}
        value={link}
        onFocus={(event) => event.target.select()}
      />
      {LOCAL.includes(window.location.hostname) && (
        <p className="warn">
          Ce lien ne marche que sur cet ordinateur. Ouvre plutôt l'administration avec ton
          adresse Tailscale, puis recommence.
        </p>
      )}
      <div className="row-actions">
        <button type="button" className="primary" onClick={() => setCopied(copy(link))}>
          {copied ? <Check /> : <Copy />}
          {copied ? "Lien copié" : "Copier le lien"}
        </button>
        {"share" in navigator && (
          <button
            type="button"
            // Partage annulé : rien à signaler
            onClick={() => void navigator.share({ url: link }).catch(() => undefined)}
          >
            <Share2 />
            Partager
          </button>
        )}
        <button type="button" onClick={onDone}>
          C'est fait
        </button>
      </div>
      {copied === false && (
        <p role="status" className="warn">
          La copie n'a pas fonctionné. Touche le lien pour le sélectionner.
        </p>
      )}
      <p className="note">
        Il lui faut aussi Tailscale, et que tu partages cet ordinateur avec elle :{" "}
        <a
          href="https://github.com/geemeetheway/bluelink-fastapi-gateway/blob/develop/README.md#8-share-with-family"
          target="_blank"
          rel="noreferrer"
        >
          voir les étapes
        </a>
        .
      </p>
    </div>
  );
}
