import { useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { newIdempotencyKey } from "../api/backtests";
import { ProblemError } from "../api/client";
import type { Watchlist, WatchlistIn } from "../api/types";
import {
  useCreateWatchlist,
  useDeleteWatchlist,
  useSaveWatchlist,
  useWatchlist,
  useWatchlists,
} from "../api/watchlists";
import { Field, TitleWithInfo } from "../components/InfoTip";
import { Empty, Loading, ProblemNotice } from "../components/States";
import { useSingleFlight } from "../lib/useSingleFlight";

function parseSymbols(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((s) => s.trim().toUpperCase())
    .filter(Boolean);
}

function NewWatchlist({ onCreated }: { onCreated: (id: number) => void }) {
  const [key] = useState(newIdempotencyKey);
  const create = useCreateWatchlist(key);
  const [name, setName] = useState("");
  const [symbols, setSymbols] = useState("");
  const once = useSingleFlight();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    once((done) =>
      create.mutate(
        { name, symbols: parseSymbols(symbols) },
        { onSuccess: (w) => onCreated(w.id), onSettled: done },
      ),
    );
  };
  return (
    <form className="form" onSubmit={submit} aria-labelledby="new-watchlist">
      <h2 id="new-watchlist" className="section-title">
        New watchlist
      </h2>
      <label className="field">
        Name
        <input required maxLength={100} value={name} onChange={(e) => setName(e.target.value)} />
      </label>
      <Field label="Symbols" topic="symbols">
        {(id) => (
          <input id={id} placeholder="AAPL, MSFT, SPY" value={symbols} onChange={(e) => setSymbols(e.target.value)} />
        )}
      </Field>
      <button type="submit" className="button" disabled={create.isPending}>
        Create watchlist
      </button>
      {create.isError && <ProblemNotice error={create.error} />}
    </form>
  );
}

interface Conflict {
  mine: WatchlistIn;
  action: "save" | "delete";
}

/**
 * Edits one watchlist with optimistic concurrency. A save names the version
 * it read (If-Match). If someone saved in between, the server answers 412 and
 * the user chooses: keep their version, or overwrite it knowingly. Nothing is
 * lost silently (DDIA ch. 8: lost updates).
 */
function Editor({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const client = useQueryClient();
  const query = useWatchlist(id);
  const save = useSaveWatchlist(id);
  const remove = useDeleteWatchlist(id);
  const [draft, setDraft] = useState<{ name: string; symbols: string } | null>(null);
  const [conflict, setConflict] = useState<Conflict | null>(null);
  const [saved, setSaved] = useState(false);

  if (query.isPending) return <Loading what="the watchlist" />;
  if (query.isError) return <ProblemNotice error={query.error} />;
  const { data: current, etag } = query.data;
  const form = draft ?? { name: current.name, symbols: current.symbols.join(", ") };
  const mine: WatchlistIn = { name: form.name, symbols: parseSymbols(form.symbols) };

  const onConflict = (action: Conflict["action"]) => (error: unknown) => {
    if (error instanceof ProblemError && error.status === 412) {
      setConflict({ mine, action });
      void client.invalidateQueries({ queryKey: ["watchlist", id] });
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setSaved(false);
    save.mutate(
      { body: mine, etag: etag ?? "" },
      {
        onSuccess: () => {
          setDraft(null);
          setSaved(true);
        },
        onError: onConflict("save"),
      },
    );
  };

  const resolve = (choice: "theirs" | "mine") => {
    if (!conflict) return;
    if (choice === "theirs") {
      setDraft(null);
      setConflict(null);
      return;
    }
    // Overwrite knowingly: retry with the version we have now seen.
    const fresh = etag ?? "";
    if (conflict.action === "delete") {
      remove.mutate(fresh, { onSuccess: onDeleted, onError: onConflict("delete") });
    } else {
      save.mutate(
        { body: conflict.mine, etag: fresh },
        { onSuccess: () => setDraft(null), onError: onConflict("save") },
      );
    }
    setConflict(null);
  };

  return (
    <div className="editor">
      <form className="form" onSubmit={submit} aria-labelledby="edit-title">
        <h2 id="edit-title" className="section-title">
          {current.name} <span className="muted">version {current.version}</span>
        </h2>
        <label className="field">
          Name
          <input
            required
            maxLength={100}
            value={form.name}
            onChange={(e) => setDraft({ ...form, name: e.target.value })}
          />
        </label>
        <Field label="Symbols" topic="symbols">
          {(fieldId) => (
            <input id={fieldId} value={form.symbols} onChange={(e) => setDraft({ ...form, symbols: e.target.value })} />
          )}
        </Field>
        <div className="button-row">
          <button type="submit" className="button" disabled={save.isPending}>
            Save changes
          </button>
          <button
            type="button"
            className="button button-quiet"
            disabled={remove.isPending}
            onClick={() => remove.mutate(etag ?? "", { onSuccess: onDeleted, onError: onConflict("delete") })}
          >
            Delete watchlist
          </button>
        </div>
        {saved && <p role="status">Saved.</p>}
        {save.isError && !(save.error instanceof ProblemError && save.error.status === 412) && (
          <ProblemNotice error={save.error} />
        )}
      </form>

      {conflict && (
        <div className="conflict" role="alertdialog" aria-labelledby="conflict-title" aria-describedby="conflict-text">
          <h3 id="conflict-title">Someone changed this watchlist</h3>
          <p id="conflict-text">
            It was saved in another window or by someone else after you opened it. It now reads: <strong>{current.name}</strong>,{" "}
            {current.symbols.join(", ") || "no symbols"}. Yours: <strong>{conflict.mine.name}</strong>,{" "}
            {conflict.mine.symbols.join(", ") || "no symbols"}.
          </p>
          <div className="button-row">
            <button type="button" className="button button-quiet" onClick={() => resolve("theirs")}>
              Keep their version
            </button>
            {/* Wait for the current version: overwriting must name the ETag we have seen. */}
            <button type="button" className="button" disabled={query.isFetching} onClick={() => resolve("mine")}>
              {conflict.action === "delete" ? "Delete anyway" : "Overwrite with mine"}
            </button>
          </div>
        </div>
      )}

      <p className="muted">
        {current.symbols.map((s, i) => (
          <span key={s}>
            {i > 0 && ", "}
            <Link to={`/tickers/${s}`}>{s}</Link>
          </span>
        ))}
      </p>
    </div>
  );
}

export function WatchlistsPage() {
  const [params, setParams] = useSearchParams();
  const idParam = params.get("id");
  const id = idParam && /^\d+$/.test(idParam) ? Number(idParam) : null;
  const lists = useWatchlists();

  return (
    <section>
      <TitleWithInfo as="h1" className="page-title" topic="watchlistsPage">
        Watchlists
      </TitleWithInfo>
      <p className="page-lede">
        Your own lists of stocks to keep an eye on. Create one below, then click a stock to see its signal and chart.
      </p>
      <div className="backtests">
        <div>
          {lists.isPending ? (
            <Loading what="watchlists" />
          ) : lists.isError ? (
            <ProblemNotice error={lists.error} />
          ) : lists.data.length === 0 ? (
            <Empty>
              <p>No watchlists yet. Give one a name, type a few symbols (for example AAPL, MSFT) and create it.</p>
            </Empty>
          ) : (
            <ul className="list">
              {lists.data.map((w: Watchlist) => (
                <li key={w.id}>
                  <button
                    type="button"
                    className="list-item"
                    aria-current={w.id === id ? "true" : undefined}
                    onClick={() => setParams({ id: String(w.id) })}
                  >
                    {w.name} <span className="muted">{w.symbols.length} stocks</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
          <NewWatchlist key={id ?? "new"} onCreated={(created) => setParams({ id: String(created) })} />
        </div>
        <div>
          {id === null ? (
            <p className="muted">Pick a list on the left to see or change it.</p>
          ) : (
            <Editor key={id} id={id} onDeleted={() => setParams({})} />
          )}
        </div>
      </div>
    </section>
  );
}
