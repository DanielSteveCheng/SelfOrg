// Security fixes from docs/audit/security-audit.md, checked in the real app (Electron + engine).
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { type App, launch } from "./helpers";

let s: App;
test.beforeEach(async () => {
  s = await launch({ "bio.md": "# Bio\n\nCells.\n", "study/bio - study guide.md": "# Bio guide\n\n**Cell**: a unit.\n" });
});
test.afterEach(async () => s.close());

test("H2: 'open file' opens documents and folders, never programs", async () => {
  // Record what the main process would ask Windows to do, instead of doing it.
  await s.app.evaluate(({ shell }) => {
    const g = globalThis as unknown as { opened: string[] };
    g.opened = [];
    shell.openPath = async (p: string) => { g.opened.push(`open ${p}`); return ""; };
    shell.showItemInFolder = (p: string) => { g.opened.push(`show ${p}`); };
  });
  const exe = path.join(s.tmp, "setup.bat");
  const pdf = path.join(s.tmp, "notes.pdf");
  fs.writeFileSync(exe, "echo hi");
  fs.writeFileSync(pdf, "%PDF-1.4");
  await s.page.evaluate(async ([a, b]) => {
    const bridge = (window as unknown as { selforg: { openPath(p: string): Promise<string> } }).selforg;
    await bridge.openPath(a);
    await bridge.openPath(b);
  }, [exe, pdf]);
  const opened = await s.app.evaluate(() => (globalThis as unknown as { opened: string[] }).opened);
  expect(opened).toEqual([`show ${exe}`, `open ${pdf}`]); // the .bat is only shown in its folder
});

test("M3: the Feed's viewer can't download files", async () => {
  const listeners = await s.app.evaluate(({ session }) => session.fromPartition("feed").listenerCount("will-download"));
  expect(listeners).toBeGreaterThan(0);
});

test("L2: the page can't make the engine open a file you didn't pick, even with its token", async () => {
  const secret = path.join(s.tmp, "not-picked.ics");
  fs.writeFileSync(secret, "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n");
  const status = await s.page.evaluate(async (file) => {
    const bridge = (window as unknown as { selforg: { apiInfo(): Promise<{ base: string; token: string }> } }).selforg;
    const { base, token } = await bridge.apiInfo();
    const r = await fetch(`${base}/calendar/feeds/import`, {
      method: "POST", headers: { "X-SelfOrg-Token": token, "Content-Type": "application/json" },
      body: JSON.stringify({ path: file }),
    });
    const grant = await fetch(`${base}/grants`, {
      method: "POST", headers: { "X-SelfOrg-Token": token, "Content-Type": "application/json" },
      body: JSON.stringify({ paths: [file] }),
    });
    return [r.status, grant.status];
  }, secret);
  expect(status).toEqual([403, 403]); // refused, and the page can't approve it itself
});

test("H1: study pages never carry the API token", async () => {
  const items = await s.page.evaluate(async () => {
    const bridge = (window as unknown as { selforg: { apiInfo(): Promise<{ base: string; token: string }> } }).selforg;
    const { base, token } = await bridge.apiInfo();
    const list = (await (await fetch(`${base}/study/items`, { headers: { "X-SelfOrg-Token": token } })).json()) as { page: string }[];
    // Each page opens from its signed address alone, with no token sent at all.
    const opened = await Promise.all(list.map(async (it) => (await fetch(base + it.page)).status));
    return { pages: list.map((it) => it.page), opened };
  });
  expect(items.pages.length).toBe(1);
  for (const page of items.pages) expect(page).not.toMatch(/[?&]t=/);
  expect(items.opened).toEqual([200]);
});

test("M2: secret calendar addresses stay on this computer, out of the synced vault", async () => {
  // A vault from another computer (or from before the keychain): one calendar with its address in feeds.json, one without.
  const feeds = path.join(s.vault, "_calendar", "feeds.json");
  fs.mkdirSync(path.dirname(feeds), { recursive: true });
  fs.writeFileSync(feeds, JSON.stringify([
    { id: "school-1", name: "School", url: "https://calendar.example.com/private-abc123/basic.ics" },
    { id: "work-2", name: "Work", url: "" },
  ]));
  await s.page.getByTitle("Subscribed Google / Outlook calendars").click();
  const win = s.page.getByRole("dialog", { name: "Google & Outlook calendars" });
  await expect(win.getByRole("option", { name: /Work/ })).toContainText("address needed on this computer");
  await expect(win.getByRole("option", { name: /School/ })).not.toContainText("address needed");
  expect(fs.readFileSync(feeds, "utf8")).not.toContain("private-abc123"); // moved to the keychain

  await win.getByRole("option", { name: /Work/ }).getByRole("button", { name: "Paste address…" }).click();
  const prompt = s.page.getByRole("dialog", { name: "Address for “Work”" });
  await prompt.getByRole("textbox").fill("webcal://calendar.example.com/private-xyz789/basic.ics");
  await prompt.getByRole("button", { name: "Save and sync" }).click();
  await expect(s.page.getByText("Calendars synced.")).toBeVisible();
  await expect(win.getByRole("option", { name: /Work/ })).toContainText("1 events");
  expect(fs.readFileSync(feeds, "utf8")).not.toContain("private-xyz789");
  for (const f of fs.readdirSync(path.join(s.vault, "_calendar"), { recursive: true }) as string[]) {
    const p = path.join(s.vault, "_calendar", f);
    if (fs.statSync(p).isFile()) expect(fs.readFileSync(p, "utf8")).not.toMatch(/private-(abc123|xyz789)/);
  }
});

test("storage: a new computer asks where the vault goes, then starts on it", async () => {
  const first = await launch({}, {}, { firstRun: true });
  try {
    const choices = first.page.getByRole("listbox", { name: "Vault folders" });
    await expect(choices.getByRole("option")).toHaveText([/This computer only.*not synced/]); // no sync apps here
    expect(fs.existsSync(path.join(first.tmp, "user", "Documents", "SelfOrg Vault"))).toBe(false); // nothing made yet
    const picked = path.join(first.tmp, "Synced", "My Vault");
    await first.app.evaluate(({ dialog }, folder) => {
      dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: [folder] })) as typeof dialog.showOpenDialog;
    }, picked);
    await first.page.keyboard.press("o"); // Choose another folder…
    await expect(first.page.getByRole("listbox", { name: "Tasks" })).toBeVisible({ timeout: 20_000 }); // restarted on it
    await expect(first.page.getByTitle(picked)).toBeVisible(); // the vault path in the title bar
    expect(fs.readFileSync(path.join(first.tmp, "home", "config.toml"), "utf8")).toContain(picked.replaceAll("\\", "/"));
  } finally {
    await first.close();
  }
});
