// Stock watchlist (<vault>/_watchlist.md) with quotes from core/stocks.py.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, desktop, errorText } from "../api";
import { useToast } from "../components/toast";
import { icons } from "../components/icons";
import { ChoiceDialog, Empty, inputCls, Panel, Toolbar, rowCls } from "../components/ui";
import { useApp } from "../context";
import type { Quote } from "../types";
import { isTyping, useInterval, handleKeys } from "../util";
import { importPositions } from "./importPositions";

export default function StocksPanel({ active }: { active: boolean }) {
  const toast = useToast();
  const { config } = useApp();
  const [quotes, setQuotes] = useState<Quote[] | null>(null);
  const [symbols, setSymbols] = useState<string[]>([]);
  const [sel, setSel] = useState(0);
  const [adding, setAdding] = useState(false);
  const [newSym, setNewSym] = useState("");
  const [loading, setLoading] = useState(false);
  const [updated, setUpdated] = useState<Date | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const listRef = useRef<HTMLUListElement>(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const q = await api.get<Quote[]>("/stocks/quotes"); // one per watchlist symbol, in order
      setSymbols(q.map((x) => x.symbol));
      setQuotes(q);
      setUpdated(new Date());
    } catch (err) {
      toast(errorText(err), { kind: "error", title: "Stocks" });
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => void refresh(), [refresh]);
  useInterval(() => active && void refresh(), config.stock_refresh_seconds * 1000);

  const saveList = async (next: string[]) => {
    try {
      setSymbols(await api.put<string[]>("/stocks/watchlist", { symbols: next }));
      await refresh();
    } catch (err) {
      toast(errorText(err), { kind: "error" });
    }
  };

  const actions = {
    add: () => setAdding(true),
    commitAdd: async () => {
      // Several at once: "NVDA, TSLA ^GSPC"
      const added = newSym.split(/[\s,]+/).filter(Boolean);
      setAdding(false);
      setNewSym("");
      listRef.current?.focus();
      if (added.length) await saveList([...symbols, ...added]);
    },
    importFile: async () => {
      if (await importPositions(toast)) await refresh();
    },
    remove: () => {
      if (symbols[sel]) setRemoving(symbols[sel]); // asks first
    },
    open: () => {
      const sym = symbols[sel];
      if (sym) desktop.openExternal(`https://finance.yahoo.com/quote/${encodeURIComponent(sym)}`);
    },
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (isTyping(e)) return;
    const map: Record<string, () => void> = {
      ArrowDown: () => setSel((s) => Math.min(s + 1, symbols.length - 1)),
      ArrowUp: () => setSel((s) => Math.max(s - 1, 0)),
      n: actions.add,
      "+": actions.add,
      d: actions.remove,
      Delete: actions.remove,
      r: () => void refresh(),
      o: actions.open,
      Enter: actions.open,
      i: () => void actions.importFile(),
    };
    handleKeys(e, map);
  };

  return (
    <Panel
      label="Stocks"
      title={
        <>
          Stocks{" "}
          <span className="text-[0.75rem] font-normal text-muted">
            {loading ? "updating…" : updated ? `· updated ${updated.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}` : ""}
          </span>
        </>
      }
      onKeyDown={onKeyDown}
      right={
        <Toolbar
          className="flex-nowrap gap-0"
          items={[
            [icons.plus, actions.add, "Add a ticker (n or +)", "Add"],
            [icons.minus, actions.remove, "Remove the selected ticker (d)", "Remove"],
            [icons.import, () => void actions.importFile(), "Import a positions file: in Fidelity, Positions → Download (.csv) (i)", "Import"],
            [icons.refresh, () => void refresh(), "Refresh (r)", "Refresh"],
            [icons.external, actions.open, "Open in the browser (o)", "Open"],
          ]}
        />
      }
      bodyClass="flex flex-col max-h-64"
    >
      {adding && (
        <form
          className="px-3 pb-1"
          onSubmit={(e) => {
            e.preventDefault();
            void actions.commitAdd();
          }}
        >
          <input
            autoFocus
            className={inputCls}
            value={newSym}
            onChange={(e) => setNewSym(e.target.value)}
            onBlur={() => setAdding(false)}
            onKeyDown={(e) => {
              if (e.key === "Escape") {
                e.stopPropagation();
                setAdding(false);
                listRef.current?.focus();
              }
            }}
            placeholder="Tickers, e.g. NVDA, TSLA, ^GSPC, BTC-USD"
            aria-label="New ticker"
          />
        </form>
      )}
      <ul ref={listRef} tabIndex={0} role="listbox" aria-label="Stocks" className="min-h-0 flex-1 overflow-y-auto px-1.5 pt-1 pb-2 outline-none">
        {quotes && quotes.length === 0 && <Empty>No tickers. Press n to add one.</Empty>}
        {(quotes ?? []).map((q, i) => (
          <li
            key={q.symbol}
            role="option"
            aria-selected={i === sel}
            onClick={() => setSel(i)}
            onDoubleClick={actions.open}
            className={`grid grid-cols-[4.5rem_1fr_5rem_4.5rem_4.5rem] items-center gap-2 rounded-md px-2 py-1 text-[0.85rem] ${rowCls(i === sel)}`}
          >
            <span className="font-mono font-semibold" title={q.name}>
              {q.symbol}
            </span>
            {q.error ? (
              <span className="col-span-4 truncate text-muted">{q.error}</span>
            ) : (
              <>
                <Sparkline values={q.closes} up={(q.change ?? 0) >= 0} />
                <span className="text-right font-mono">{q.price?.toLocaleString(undefined, { maximumFractionDigits: 2 })}</span>
                <span className={`text-right font-mono ${(q.change ?? 0) >= 0 ? "text-ok" : "text-danger"}`}>
                  {q.change === null ? "" : `${q.change >= 0 ? "▲ +" : "▼ "}${q.change.toFixed(2)}`}
                </span>
                <span className={`text-right font-mono ${(q.change ?? 0) >= 0 ? "text-ok" : "text-danger"}`}>
                  {q.change_pct === null ? "" : `${q.change_pct >= 0 ? "+" : ""}${q.change_pct.toFixed(2)}%`}
                </span>
              </>
            )}
          </li>
        ))}
      </ul>
      {removing && (
        <ChoiceDialog
          title="Remove ticker"
          message={<>Remove {removing} from your watchlist?</>}
          choices={[
            { label: "Remove", key: "d", variant: "danger", run: () => void saveList(symbols.filter((x) => x !== removing)) },
          ]}
          onClose={() => {
            setRemoving(null);
            listRef.current?.focus();
          }}
        />
      )}
    </Panel>
  );
}

function Sparkline({ values, up }: { values: number[]; up: boolean }) {
  if (values.length < 2) return <span />;
  const lo = Math.min(...values), hi = Math.max(...values);
  const span = hi - lo || 1;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * 100},${20 - ((v - lo) / span) * 18 - 1}`).join(" ");
  return (
    <svg viewBox="0 0 100 20" preserveAspectRatio="none" className="h-5 w-full" aria-hidden>
      <polyline points={pts} fill="none" stroke={up ? "var(--so-ok)" : "var(--so-danger)"} strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
    </svg>
  );
}
