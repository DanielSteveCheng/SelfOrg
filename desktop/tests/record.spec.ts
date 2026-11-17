// Recorded notes, end to end: a fake microphone (Chromium's test tone) and a fake transcriber
// (says how much audio it heard), so no real mic or speech model is needed.
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { type App, launch } from "./helpers";

let s: App;

test.beforeEach(async () => {
  s = await launch({ "Bio/Lecture 3.md": "# Lecture 3\n\nMy own notes.\n" });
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

  // A timestamp plays the recording from there.
  await box.locator(".cm-lp-time").first().dispatchEvent("mousedown");
  await expect(page.getByRole("region", { name: "Note" }).locator("audio")).toHaveAttribute("src", /\/audio\?path=Bio%2Faudio%2FLecture%203%20/);
});
