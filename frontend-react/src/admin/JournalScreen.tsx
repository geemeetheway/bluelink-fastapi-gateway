import { useCallback, useState } from "react";
import { ErrorMessage } from "../components/ErrorMessage";
import { Switch } from "../components/Switch";
import { errorMessage } from "../api/client";
import { getJournal } from "./api";
import { EntryList } from "./EntryList";
import { type EntryKind, type JournalFilters, type JournalPage, KINDS } from "./types";
import { useLoaded } from "./useLoaded";

const NO_FILTER: JournalFilters = { kinds: [], failed: false, since: "", until: "" };

export function JournalScreen({ onRefused }: { onRefused: () => void }) {
  const [filters, setFilters] = useState(NO_FILTER);
  const change = (changes: Partial<JournalFilters>) => setFilters({ ...filters, ...changes });
  const load = useCallback(() => getJournal(filters), [filters]);
  const { data, error, stale } = useLoaded(load, onRefused);

  return (
    <section>
      <h2>Journal</h2>
      <div className="filters">
        <div className="chips" role="group" aria-label="Types">
          {(Object.keys(KINDS) as EntryKind[]).map((kind) => (
            <label key={kind}>
              <input
                type="checkbox"
                checked={filters.kinds.includes(kind)}
                onChange={({ target }) =>
                  change({
                    kinds: target.checked
                      ? [...filters.kinds, kind]
                      : filters.kinds.filter((known) => known !== kind),
                  })
                }
              />
              <span>{KINDS[kind]}</span>
            </label>
          ))}
        </div>
        <label className="field">
          <span>Du</span>
          <input
            type="date"
            value={filters.since}
            max={filters.until || undefined}
            onChange={({ target }) => change({ since: target.value })}
          />
        </label>
        <label className="field">
          <span>Au</span>
          <input
            type="date"
            value={filters.until}
            min={filters.since || undefined}
            onChange={({ target }) => change({ until: target.value })}
          />
        </label>
        <Switch
          label="Échecs seulement"
          checked={filters.failed}
          onChange={(failed) => change({ failed })}
        />
      </div>
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {/* Changer un filtre repart à la première page */}
      {data && (
        <div className="history" data-stale={stale}>
          <Pages key={JSON.stringify(filters)} first={data} filters={filters} />
        </div>
      )}
    </section>
  );
}

function Pages({ first, filters }: { first: JournalPage; filters: JournalFilters }) {
  const [more, setMore] = useState<JournalPage[]>([]);
  const [error, setError] = useState<string | null>(null);
  const entries = [first, ...more].flatMap((page) => page.entries);
  const next = (more.at(-1) ?? first).next_before;

  if (entries.length === 0) return <p className="muted">Rien ne correspond à ces filtres.</p>;
  return (
    <>
      <EntryList entries={entries} byDay />
      {error && <ErrorMessage>{error}</ErrorMessage>}
      {next && (
        <button
          type="button"
          onClick={() =>
            getJournal(filters, next).then(
              (page) => setMore([...more, page]),
              (cause) => setError(errorMessage(cause)),
            )
          }
        >
          Voir plus
        </button>
      )}
    </>
  );
}
