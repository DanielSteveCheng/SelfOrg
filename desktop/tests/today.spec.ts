// Drives the real app (Electron + built renderer + Python API) against a temporary vault.
// The API runs with --fake-network (no weather / stock / radar requests) and SELFORG_HOME
// (never touches ~/.selforg). Run with: npm test
import { expect, type Page, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { type App, launch, today } from "./helpers";

let s: App;
let page: Page;
let tmp: string;

test.beforeEach(async () => {
  s = await launch();
  page = s.page;
  tmp = s.tmp;
});

test.afterEach(async () => s.close());

const vaultFile = (rel: string) => s.file(rel);

test("add, tick, edit and delete tasks with the keyboard", async () => {
  await expect(page.getByRole("listbox", { name: "Tasks" })).toBeFocused(); // focus starts in the list
  await page.keyboard.press("a");
  await page.keyboard.type("Write essay !high due:tomorrow");
  await page.keyboard.press("Enter");
  const row = page.getByRole("option", { name: /Write essay/ });
  await expect(row).toContainText("high");
  await expect.poll(() => vaultFile(`_tasks/${today}.md`)).toMatch(/- \[ \] Write essay !high due:\d{4}-\d\d-\d\d/);

  const dots = page.locator(`.fc-daygrid-day[data-date="${today}"] [data-task-dots]`);
  await expect(dots).toHaveAttribute("data-task-dots", "1/0"); // one open task (orange dot)

  await page.keyboard.press("Escape"); // back to the list
  await page.keyboard.press("Space");
  await expect.poll(() => vaultFile(`_tasks/${today}.md`)).toContain("- [x] Write essay");
  await expect(dots).toHaveAttribute("data-task-dots", "0/1"); // now done (green ring)

  await page.keyboard.press("e");
  await page.getByRole("textbox", { name: "Edit task" }).fill("Write final essay !low");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: /Write final essay/ })).toContainText("low");
  await expect.poll(() => vaultFile(`_tasks/${today}.md`)).toContain("- [x] Write final essay !low");

  await page.keyboard.press("d");
  await expect(page.getByRole("listbox", { name: "Tasks" }).getByRole("option")).toHaveCount(0);
  await page.getByRole("button", { name: "Undo" }).click(); // mouse works too
  await expect(page.getByRole("option", { name: /Write final essay/ })).toBeVisible();
});

test("create an event from the keyboard and see it on the calendar", async () => {
  await page.keyboard.press("c");
  const dialog = page.getByRole("dialog", { name: "New event" });
  await expect(dialog).toBeVisible();
  await page.keyboard.type("Lab meeting");
  await dialog.getByLabel("Start").fill("10:00");
  await dialog.getByLabel("End").fill("11:30");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toBeHidden();
  await expect(page.locator(".fc-event", { hasText: "Lab meeting" })).toBeVisible();
  expect(vaultFile(`_calendar/${today.slice(0, 7)}.md`)).toContain(`- ${today} | 10:00-11:30 | Lab meeting`);

  // An end before the start is refused with core/events.py's message.
  await page.keyboard.press("c");
  await page.keyboard.type("Bad");
  await dialog.getByLabel("Start").fill("10:00");
  await dialog.getByLabel("End").fill("09:00");
  await dialog.getByRole("button", { name: "Save" }).click();
  await expect(dialog).toContainText("End time must be after start time");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
});

test("tabs, views, weather and theme", async () => {
  await expect(page.getByText("Testville")).toBeVisible(); // fake weather
  await expect(page.getByRole("option", { name: /SPY/ })).toBeVisible(); // default watchlist, fake quotes

  // The month view fits its box with no scroll bar, even after the header finishes loading.
  await expect
    .poll(() =>
      page.locator(".fc-dayGridMonth-view .fc-scroller").evaluateAll((els) =>
        els.some((el) => el.scrollHeight > el.clientHeight + 1),
      ),
    )
    .toBe(false);

  await page.keyboard.press("v"); // month -> day
  await expect(page.locator(".fc-timeGridDay-view")).toBeVisible();
  await expect.poll(() => JSON.parse(fs.readFileSync(path.join(tmp, "home", "state.json"), "utf-8")).calendar_view).toBe("day");
  await expect(page.getByRole("radio", { name: "day" })).toHaveAttribute("aria-checked", "true");

  // Day view: clicking an empty time starts a 1-hour event there.
  await page.locator('.fc-timegrid-slot-lane[data-time="14:00:00"]').click();
  const dialog = page.getByRole("dialog", { name: "New event" });
  await expect(dialog.getByLabel("Start")).toHaveValue("14:00");
  await expect(dialog.getByLabel("End")).toHaveValue("15:00");
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();

  // Stocks: several tickers at once.
  await page.getByTitle("Add a ticker (n or +)").click();
  await page.keyboard.type("NVDA, TSLA");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: /NVDA/ })).toBeVisible();
  await expect(page.getByRole("option", { name: /TSLA/ })).toBeVisible();

  await page.keyboard.press("2");
  await expect(page.getByRole("tree", { name: "Notes" })).toBeFocused(); // focus moves into the new tab
  await page.keyboard.press("1");
  await expect(page.getByRole("listbox", { name: "Tasks" })).toBeFocused();

  await page.getByTitle("Light / dark theme").click();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "light");
});
