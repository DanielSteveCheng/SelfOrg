// The Settings page (⚙ / Ctrl+,) and importing a Fidelity positions file into the watchlist.
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { type App, launch } from "./helpers";

let s: App;

test.beforeEach(async () => {
  s = await launch({ "CS201/lec1.md": "# Lecture 1\n" });
});

test.afterEach(async () => s.close());

test("settings: grouped by tab, saved to config.toml (keeping the file's comments) and applied live", async () => {
  const { page } = s;
  const config = path.join(s.tmp, "home", "config.toml");
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await expect(settings.getByRole("tab", { name: "General" })).toBeFocused();
  await expect(settings.getByRole("tab")).toHaveText(["General", "Today", "Notes", "Study & Learn", "Grades", "Feed"]);

  // ↓ moves between sections, like a tab list.
  await page.keyboard.press("ArrowDown");
  await expect(settings.getByRole("tab", { name: "Today" })).toHaveAttribute("aria-selected", "true");
  await settings.getByRole("textbox", { name: "Your name" }).fill("Sam");
  await page.keyboard.press("Enter");
  await expect.poll(() => fs.readFileSync(config, "utf8")).toMatch(/^name = "Sam" {2}# shown in the greeting$/m);
  await settings.getByRole("combobox").filter({ hasText: "Celsius" }).selectOption("celsius");
  await expect.poll(() => fs.readFileSync(config, "utf8")).toContain('temperature_unit = "celsius"');
  await settings.getByRole("textbox", { name: "Stock refresh seconds" }).fill("-5");
  await settings.getByRole("textbox", { name: "Stock refresh seconds" }).blur();
  await expect(settings.getByRole("textbox", { name: "Stock refresh seconds" })).toHaveValue("60"); // not allowed: put back

  // Notes: Ask's default search.
  await settings.getByRole("tab", { name: "Notes" }).click();
  await settings.getByRole("combobox").filter({ hasText: "The open note's folder" }).selectOption("all");
  const saved = () => {
    try {
      return JSON.parse(fs.readFileSync(path.join(s.tmp, "home", "state.json"), "utf8"))["desktop.ask_scope"];
    } catch {
      return null; // not written yet
    }
  };
  await expect.poll(saved).toBe("all");

  // General: appearance applies at once.
  await settings.getByRole("tab", { name: "General" }).click();
  await settings.getByRole("combobox").filter({ hasText: "Dark" }).selectOption("light");
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");

  await page.keyboard.press("Escape");
  await expect(settings).toBeHidden();
  await expect(page.getByRole("heading", { level: 1 }).first()).toContainText("Sam"); // the greeting picked up the name

  // The Ask bubble now starts with all notes.
  await page.keyboard.press("2");
  await page.getByRole("button", { name: "Ask your notes" }).click();
  await expect(page.getByRole("region", { name: "Ask your notes" })).toContainText("Searching: All notes");
});

test("stocks: import a Fidelity positions file", async () => {
  const { page } = s;
  const csv = path.join(__dirname, "..", "..", "tests", "fixtures", "fidelity_positions.csv");
  await s.app.evaluate(({ dialog }, file) => {
    dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: [file] })) as typeof dialog.showOpenDialog;
  }, csv);
  const stocks = page.getByRole("region", { name: "Stocks" });
  await stocks.getByRole("button", { name: "Import" }).click();
  await expect(page.getByText(/Added 3: VTI, BRK-B, FXAIX. 1 already/)).toBeVisible();
  await expect.poll(() => s.file("_watchlist.md")).toContain("- BRK-B");
  expect(s.file("_watchlist.md")).not.toContain("SPAXX");
});

test("settings: turn tabs and features off (hidden, not deleted) and back on", async () => {
  const { page } = s;
  const config = path.join(s.tmp, "home", "config.toml");
  const tabs = page.getByRole("navigation", { name: "Tabs" });
  await expect(tabs.getByRole("tab", { name: "Grades" })).toBeVisible();
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings.getByRole("switch", { name: "Grades tab" }).click();
  await settings.getByRole("switch", { name: "Canvas" }).click();
  await expect.poll(() => fs.readFileSync(config, "utf8")).toContain('disabled = "grades, canvas"');
  await expect(tabs.getByRole("tab", { name: "Grades" })).toHaveCount(0);
  await expect(settings.getByRole("tab", { name: "Grades" })).toHaveCount(0); // its settings section too
  await settings.getByRole("button", { name: "Done" }).click();

  // Number keys follow the tabs that are left (Feed moves up to 6); Canvas leaves the task list.
  await page.keyboard.press("6");
  await expect(tabs.getByRole("tab", { name: "Feed" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("1");
  await expect(page.getByRole("button", { name: "Canvas" })).toHaveCount(0);

  await page.keyboard.press("Control+,");
  await settings.getByRole("switch", { name: "Grades tab" }).click();
  await settings.getByRole("switch", { name: "Canvas" }).click();
  await expect.poll(() => fs.readFileSync(config, "utf8")).toContain('disabled = ""');
  await expect(tabs.getByRole("tab", { name: "Grades" })).toBeVisible();
});
