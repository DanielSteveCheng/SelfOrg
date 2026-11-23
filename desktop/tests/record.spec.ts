// Recorded notes, end to end: a fake microphone (Chromium's test tone) and a fake transcriber
// (says how much audio it heard), so no real mic or speech model is needed.
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { type App, launch, today } from "./helpers";

let s: App;

test.beforeEach(async () => {
  s = await launch({
    "Bio/Lecture 3.md": "# Lecture 3\n\nMy own notes.\n",
    [`_tasks/${today}.md`]: `# ${today}\n\n- [ ] Finish PS four due:2026-12-03\n`, // looks like "Problem Set 4"
  });
});
test.afterEach(async () => s.close());

test("record: live transcript box, typing elsewhere, audio saved, Claude's notes, playback", async () => {
  test.setTimeout(90_000);
  const { page } = s;
  await page.keyboard.press("2");
  await page.getByRole("treeitem", { name: "Bio" }).click();
  await page.getByRole("treeitem", { name: "Lecture 3" }).click();
  const editor = page.locator(".cm-content");
  await expect(editor).toContainText("My own notes.");
  await editor.click();
  await page.keyboard.press("Control+End");

  await page.keyboard.press("Control+Shift+M");
  const bar = page.getByRole("status", { name: "Recording" });
  await expect(bar).toContainText("Recording");
  const box = page.locator(".cm-lp-transcript");
  await expect(box).toContainText("● Recording");

  // You can keep writing in the note while it records.
  await editor.click();
  await page.keyboard.press("Control+Home");
  await page.keyboard.press("End");
  await page.keyboard.type(" (live)");

  // The first piece (~10 s) comes back as a timestamped line in the box.
  await expect(box.locator(".cm-lp-transcript-body")).toContainText(/\[00:00\] Heard \d+ seconds of audio\./, { timeout: 30_000 });
  await bar.getByRole("button", { name: "■ Stop" }).click();
  await expect(page.getByText("Recording saved with its transcript.")).toBeVisible({ timeout: 20_000 });
  await expect(bar).toHaveCount(0);

  const note = () => s.file("Bio/Lecture 3.md");
  await expect.poll(note).toMatch(/^# Lecture 3 \(live\)\n/);
  await expect.poll(note).toMatch(/```transcript id=\d{8}-\d{6} audio="audio\/Lecture 3 \d{8}-\d{6}\.webm"\n\[00:00\] Heard \d+ seconds of audio\.\n/);
  const audio = fs.readdirSync(path.join(s.vault, "Bio", "audio"));
  expect(audio).toHaveLength(1);
  expect(fs.statSync(path.join(s.vault, "Bio", "audio", audio[0])).size).toBeGreaterThan(1000);

  // Claude's notes go below the transcript; the transcript stays.
  await box.getByRole("button", { name: "✨ Notes with Claude" }).dispatchEvent("mousedown");
  const panel = page.getByRole("region", { name: "Organized version" });
  await expect(panel.frameLocator("iframe").getByRole("heading", { name: "Organized" })).toBeVisible();
  await panel.getByTitle("Add these notes under the transcript (Ctrl+Z undoes it)").click();
  await expect.poll(note).toMatch(/```\n\n# Organized\n\n- A \*\*tidy\*\* point \[1\]\n/);
  expect(note()).toContain("Heard"); // transcript kept

  // Things to schedule (fake Claude: a problem set with a due date, office hours with none) stay
  // after the notes are inserted, as "Found …" prompts. Nothing is added until you say so.
  const found = page.getByRole("region", { name: "To schedule" });
  const ps = found.getByRole("group", { name: "Found Problem Set 4" });
  await expect(ps).toContainText("Found “Problem Set 4”.");
  await expect(ps.getByLabel("Due")).toHaveValue("2026-12-04");
  // Something similar is already a task (different wording): it asks first.
  await expect(ps.getByRole("note", { name: "Maybe already scheduled" })).toContainText("“Finish PS four”, a task due");
  await ps.getByRole("button", { name: "Add to tasks anyway" }).click();
  await expect(ps).toContainText("✓ Added “Problem Set 4” to today's tasks");
  await expect.poll(() => s.file(`_tasks/${today}.md`)).toContain("- [ ] Problem Set 4 due:2026-12-04");

  const oh = found.getByRole("group", { name: "Found Office hours" });
  await expect(oh).toContainText("no date said");
  await expect(oh.getByRole("radio", { name: "Event" })).toHaveAttribute("aria-checked", "true");
  await expect(oh.getByLabel("Date")).toHaveValue(""); // left blank, still asked
  await oh.getByRole("button", { name: "Add to calendar" }).click();
  await expect(oh).toContainText("Pick a date");
  await oh.getByLabel("Date").fill("2026-12-02");
  await oh.getByLabel("Start").fill("15:00");
  await oh.getByRole("button", { name: "Add to calendar" }).click();
  await expect(oh).toContainText("✓ Added “Office hours” to the calendar");
  expect(s.file("_calendar/2026-12.md")).toContain("- 2026-12-02 | 15:00 | Office hours | Room 210");

  // The new material went into the note's study guide too.
  await expect(page.getByText(/Started a study guide: Bio\/study\/Lecture 3 - study guide\.md/)).toBeVisible();
  expect(s.file("Bio/study/Lecture 3 - study guide.md")).toContain("**Term**: as said [00:00]");

  // A timestamp plays the recording from there.
  await box.locator(".cm-lp-time").first().dispatchEvent("mousedown");
  await expect(page.getByRole("region", { name: "Note" }).locator("audio")).toHaveAttribute("src", /\/audio\?path=Bio%2Faudio%2FLecture%203%20/);
});
