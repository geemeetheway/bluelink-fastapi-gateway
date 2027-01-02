import { Camera, FileText, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useAction } from "../hooks/useAction";
import { ErrorMessage } from "./ErrorMessage";

interface Props {
  /** Avec son article : « le reçu » */
  name: string;
  /** Type du fichier déjà joint */
  current: string | null | undefined;
  file: File | null;
  onFile: (file: File | null) => void;
  load: () => Promise<Blob>;
  onRemove: () => Promise<void>;
}

/** Choisir une photo ou un PDF, et voir ou retirer celui qui est déjà joint */
export function ReceiptField({ name, current, file, onFile, load, onRemove }: Props) {
  return (
    <>
      {current && !file && (
        <Attached name={name} type={current} load={load} onRemove={onRemove} />
      )}
      <label className="button file">
        <Camera />
        {file ? file.name : `${current ? "Remplacer" : "Joindre"} ${name}`}
        <input
          type="file"
          accept="image/*,application/pdf"
          onChange={(event) => onFile(event.target.files?.[0] ?? null)}
        />
      </label>
    </>
  );
}

type AttachedProps = Pick<Props, "name" | "load" | "onRemove"> & { type: string };

/** Chargé seulement à la demande. La clé d'accès empêche un simple lien. */
function Attached({ name, type, load, onRemove }: AttachedProps) {
  const [url, setUrl] = useState<string | null>(null);
  const { busy, error, run } = useAction();

  useEffect(
    () => () => {
      if (url) URL.revokeObjectURL(url);
    },
    [url],
  );

  return (
    <div className="receipt">
      {!url && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void run(async () => setUrl(URL.createObjectURL(await load())))}
        >
          <FileText />
          Voir {name}
        </button>
      )}
      {url && type === "application/pdf" && (
        <a className="button" href={url} target="_blank" rel="noreferrer">
          <FileText />
          Ouvrir le PDF
        </a>
      )}
      {url && type !== "application/pdf" && <img src={url} alt={`Photo : ${name}`} />}
      <button
        type="button"
        className="quiet"
        disabled={busy}
        onClick={() => void run(onRemove)}
      >
        <Trash2 />
        Retirer {name}
      </button>
      {error && <ErrorMessage>{error}</ErrorMessage>}
    </div>
  );
}
