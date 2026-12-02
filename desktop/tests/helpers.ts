// Starts the real app (Electron + built renderer + Python API) on a temporary vault.
// The API runs with --fake-network (no weather / stock / radar requests, and an instant fake
// Claude) and SELFORG_HOME (never touches ~/.selforg).
import { _electron as electron, type ElectronApplication, expect, type Page } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export interface App {
  app: ElectronApplication;
  page: Page;
  tmp: string;
  vault: string;
  file(rel: string): string;
  write(rel: string, text: string): void;
  close(): Promise<void>;
}

const pad = (n: number) => String(n).padStart(2, "0");
const now = new Date();
export const today = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;

/** files: vault files to create; home: files for ~/.selforg (e.g. canvas.json).
 * firstRun: a new computer (no vault chosen yet; the user folder is a temporary one, <tmp>/user). */
export async function launch(files: Record<string, string> = {}, home: Record<string, string> = {},
  { firstRun = false } = {}): Promise<App> {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "selforg-ui-"));
  const vault = path.join(tmp, "vault");
  fs.mkdirSync(vault);
  const write = (rel: string, text: string) => {
    fs.mkdirSync(path.dirname(path.join(vault, rel)), { recursive: true });
    fs.writeFileSync(path.join(vault, rel), text);
  };
  for (const [rel, text] of Object.entries(files)) write(rel, text);
  fs.mkdirSync(path.join(tmp, "home"), { recursive: true });
  for (const [rel, text] of Object.entries(home)) fs.writeFileSync(path.join(tmp, "home", rel), text);
  // Editors' terminals (VS Code tools) may set this, which turns Electron into plain Node.
  const { ELECTRON_RUN_AS_NODE: _, OneDrive: _o, OneDriveConsumer: _c, OneDriveCommercial: _b, ...env } = process.env;
  const user = path.join(tmp, "user");
  if (firstRun) fs.mkdirSync(path.join(user, "Documents"), { recursive: true });
  const start = async () => {
    const app = await electron.launch({
      args: [path.join(__dirname, "..")],
      env: {
        ...(env as Record<string, string>),
        ...(firstRun ? { SELFORG_USER_DIR: user } : { SELFORG_VAULT: vault }),
        SELFORG_HOME: path.join(tmp, "home"),
        SELFORG_API_ARGS: "--fake-network --no-background",
        SELFORG_FAKE_MEDIA: "1", // a fake microphone (test tone)
      },
    });
    const log: string[] = [];
    app.process().stderr?.on("data", (d) => log.push(String(d).trim()));
    return { app, log };
  };
  // The app must open its window (after the engine starts) and show today's tasks. If a start stalls
  // (a busy computer), say why and try once more.
  let started: Awaited<ReturnType<typeof start>> & { page: Page };
  for (let attempt = 1; ; attempt++) {
    const { app: a, log } = await start();
    let p: Page | null = null;
    try {
      p = await a.firstWindow({ timeout: 45_000 });
      p.on("pageerror", (e) => log.push(`page error: ${e.message}`));
      p.on("console", (m) => m.type() === "error" && log.push(`console: ${m.text()}`));
      const shown = firstRun ? p.getByRole("listbox", { name: "Vault folders" }) : p.getByRole("listbox", { name: "Tasks" });
      await expect(shown).toBeVisible({ timeout: 20_000 });
      started = { app: a, log, page: p };
      break;
    } catch (err) {
      const onScreen = p ? await p.locator("body").innerText().catch(() => "(no page)") : "(no window yet)";
      console.warn(`App start ${attempt} stalled. On screen: ${onScreen.slice(0, 200).replace(/\n/g, " | ")}\n` +
        log.slice(-15).join("\n"));
      await a.close().catch(() => {});
      if (attempt >= 2) throw err;
    }
  }
  const { app, page } = started;
  return {
    app,
    page,
    tmp,
    vault,
    write,
    file: (rel) => fs.readFileSync(path.join(vault, rel), "utf-8"),
    async close() {
      if (process.env.SCREENSHOT) await page.screenshot({ path: process.env.SCREENSHOT });
      await app.close();
      fs.rmSync(tmp, { recursive: true, force: true });
    },
  };
}
