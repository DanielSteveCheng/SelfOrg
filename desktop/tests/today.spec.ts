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
  await expect(row).toContainText("1 day left"); // counted from today, next to the due date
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

test("a checklist under a task (packing list), and drag to reorder", async () => {
  const list = page.getByRole("listbox", { name: "Tasks" });
  await page.keyboard.press("a");
  await page.keyboard.type("Laundry");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: /Laundry/ })).toBeVisible();
  await page.keyboard.type("Pack for the trip");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: /Pack for the trip/ })).toHaveAttribute("aria-selected", "true");
  await list.focus();

  // l opens the item box under the selected task; Enter adds and keeps it open; Esc closes it.
  await page.keyboard.press("l");
  await expect(page.getByRole("textbox", { name: "New checklist item" })).toBeFocused();
  for (const item of ["Toothbrush", "Phone charger", "Passport"]) {
    await page.keyboard.type(item);
    await page.keyboard.press("Enter");
  }
  await page.keyboard.press("Escape");
  await expect(list).toBeFocused();
  const checklist = page.getByRole("list", { name: "Checklist for Pack for the trip" });
  await checklist.getByRole("checkbox", { name: "Toothbrush" }).click();
  await expect(page.getByRole("option", { name: /Pack for the trip/ })).toContainText("☑ 1/3");
  const file = () => vaultFile(`_tasks/${today}.md`).replace(/\r\n/g, "\n"); // (Windows line endings)
  await expect.poll(file).toContain("- [ ] Pack for the trip\n  - [x] Toothbrush\n  - [ ] Phone charger\n  - [ ] Passport\n");

  // Keyboard on an item: e edits, Delete removes (with Undo).
  await checklist.getByRole("checkbox", { name: "Phone charger" }).focus();
  await page.keyboard.press("e");
  await page.getByRole("textbox", { name: "Edit checklist item" }).fill("USB-C charger");
  await page.keyboard.press("Enter");
  await expect.poll(file).toContain("  - [ ] USB-C charger");
  await checklist.getByRole("checkbox", { name: "Passport" }).focus();
  await page.keyboard.press("Delete");
  await expect.poll(file).not.toContain("Passport");

  // Drag "Pack for the trip" above "Laundry".
  const laundry = page.getByRole("option", { name: /Laundry/ });
  await page.getByRole("option", { name: /Pack for the trip/ }).dragTo(laundry, { targetPosition: { x: 20, y: 4 } }); // its top half
  await expect.poll(file).toMatch(/- \[ \] Pack for the trip\n( {2}- .*\n)+- \[ \] Laundry/);

  // A finished list folds away when another task is selected, and opens again when you select its task.
  await checklist.getByRole("checkbox", { name: "USB-C charger" }).click();
  await expect(page.getByRole("option", { name: /Pack for the trip/ })).toContainText("☑ 2/2");
  await expect(checklist).toBeVisible(); // still selected
  await laundry.click();
  await expect(checklist).toBeHidden();
  await page.getByRole("option", { name: /Pack for the trip/ }).click();
  await expect(checklist).toBeVisible();
  // The arrow folds and unfolds it by hand (and ← / → in the list).
  await page.getByRole("button", { name: "Collapse checklist" }).click();
  await expect(checklist).toBeHidden();
  await expect(page.getByRole("button", { name: "Expand checklist" })).toHaveAttribute("aria-expanded", "false");
  await list.focus();
  await page.keyboard.press("ArrowRight");
  await expect(checklist).toBeVisible();
  await page.keyboard.press("ArrowLeft");
  await expect(checklist).toBeHidden();
  // Ticking the task itself folds its list; unticking opens it.
  await page.keyboard.press("ArrowRight");
  await expect(checklist).toBeVisible();
  const pack = page.getByRole("option", { name: /Pack for the trip/ });
  await pack.getByRole("button", { name: "Mark done" }).click();
  await expect(checklist).toBeHidden();
  await pack.getByRole("button", { name: "Mark not done" }).click();
  await expect(checklist).toBeVisible();
  // Select another task and back: a done task's list opens when selected.
  await pack.getByRole("button", { name: "Mark done" }).click();
  await laundry.click();
  await pack.click();
  await expect(checklist).toBeVisible();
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

  // The weather scene (fake weather: partly cloudy, day) fills the greeting card and animates.
  const scene = page.locator(".so-anim pre");
  await expect(scene).toContainText(/[●~()]/); // the sun and clouds, drawn in characters
  const first = await scene.textContent();
  await expect.poll(() => scene.textContent(), { timeout: 5000 }).not.toBe(first);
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

test("calendars: import a class schedule .ics file (read-only)", async () => {
  const pad2 = (n: number) => String(n).padStart(2, "0");
  const d = new Date();
  const ymd = `${d.getFullYear()}${pad2(d.getMonth() + 1)}${pad2(d.getDate())}`;
  const ics = path.join(tmp, "My Class Schedule.ics");
  fs.writeFileSync(ics, ["BEGIN:VCALENDAR", "VERSION:2.0", "BEGIN:VEVENT", "UID:lec@school", "SUMMARY:CS 201 - LEC",
    `DTSTART:${ymd}T140000`, `DTEND:${ymd}T151500`, "RRULE:FREQ=WEEKLY;COUNT=3", "END:VEVENT", "END:VCALENDAR", ""].join("\r\n"));
  // The native file picker returns our file.
  await s.app.evaluate(({ dialog }, file) => {
    dialog.showOpenDialog = (async () => ({ canceled: false, filePaths: [file] })) as typeof dialog.showOpenDialog;
  }, ics);

  await page.getByTitle("Subscribed Google / Outlook calendars").click();
  const win = page.getByRole("dialog", { name: "Google & Outlook calendars" });
  await win.getByRole("button", { name: "Import .ics file…" }).click();
  await expect(win.getByRole("option", { name: /My Class Schedule/ })).toContainText("from file · 3 events");
  await expect(page.getByText("Imported My Class Schedule: 3 events.")).toBeVisible();
  await page.keyboard.press("Escape");

  const ev = page.locator(".fc-event", { hasText: "CS 201 - LEC" }).first();
  await expect(ev).toBeVisible();
  await ev.click(); // read-only: details, not the edit form
  await expect(page.getByRole("dialog", { name: "CS 201 - LEC" })).toContainText("From “My Class Schedule”, an imported calendar file. Read-only");
  const stored = fs.readdirSync(path.join(s.vault, "_calendar", "files"));
  expect(stored).toHaveLength(1); // a copy in the vault, so it syncs to your other computers
});
