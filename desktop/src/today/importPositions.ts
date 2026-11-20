// Import a brokerage positions file (Fidelity: Positions → Download → .csv) into the stock
// watchlist: every ticker in it is added once. Used by the Stocks panel and Settings.
import { api, desktop, errorText } from "../api";
import type { useToast } from "../components/toast";

interface Imported { symbols: string[]; added: string[]; already: string[]; skipped: string[] }

export async function importPositions(toast: ReturnType<typeof useToast>, path?: string): Promise<string[] | null> {
  const file = path ?? (await desktop.pickFiles({ filters: [{ name: "Positions file (.csv)", extensions: ["csv"] }] }))[0];
  if (!file) return null;
  try {
    const r = await api.post<Imported>("/stocks/import", { path: file });
    const parts = [
      r.added.length ? `Added ${r.added.length}: ${r.added.join(", ")}.` : "No new tickers.",
      r.already.length ? `${r.already.length} already on your list.` : "",
      r.skipped.length ? `Skipped cash, options and pending items (${r.skipped.length}).` : "",
    ];
    toast(parts.filter(Boolean).join(" "), { kind: r.added.length ? "success" : "info", title: "Imported positions", timeout: 10000 });
    return r.symbols;
  } catch (err) {
    toast(errorText(err), { kind: "error", title: "Couldn't import that file" });
    return null;
  }
}
