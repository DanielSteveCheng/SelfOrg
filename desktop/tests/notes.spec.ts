// The Notes tab, driven like a user would (keyboard first, mouse where it matters).
import { expect, test } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { type App, launch } from "./helpers";

let s: App;

test.beforeEach(async () => {
  s = await launch({ "CS201/lec1.md": "# Lecture 1\n\nCells are **small** units #exam\n\n- [ ] read ch 4\n\n| a | b |\n|---|---|\n| 1 | 2 |\n" });
  await s.page.keyboard.press("2");
  await expect(s.page.getByRole("tree", { name: "Notes" })).toBeFocused();
});

test.afterEach(async () => s.close());

const editor = () => s.page.locator(".cm-content");

test("open a note: live preview hides markup, ticks boxes, renders tables", async () => {
  const { page } = s;
  await page.getByRole("treeitem", { name: "CS201" }).click();
  await page.getByRole("treeitem", { name: "lec1" }).click();
  await expect(editor()).toContainText("Lecture 1");
  // Not editing: no ** or # symbols, a tag chip, a checkbox and a boxed table.
  await page.getByRole("tree", { name: "Notes" }).focus();
  await expect(page.locator(".cm-lp-strong", { hasText: "small" })).toBeVisible();
  await expect(editor()).not.toContainText("**");
  await expect(page.locator(".cm-lp-title")).toContainText("Lecture 1");
  await expect(page.locator(".cm-lp-tag")).toHaveText("#exam");
  await expect(page.locator(".cm-lp-table th").first()).toHaveText("a");
  await page.locator(".cm-lp-check").click();
  await expect.poll(() => s.file("CS201/lec1.md")).toContain("- [x] read ch 4");
});

test("new note from the keyboard, formatting keys and autosave", async () => {
  const { page } = s;
  await page.keyboard.press("n");
  await page.getByRole("dialog", { name: "New note" }).getByRole("textbox").fill("Ideas/plan");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("treeitem", { name: "plan" })).toBeVisible();
  await expect(editor()).toBeFocused();
  await page.keyboard.press("Control+End");
  await page.keyboard.type("Key term");
  await page.keyboard.press("Shift+Home");
  await page.keyboard.press("Control+b");
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await page.keyboard.type("- first");
  await page.keyboard.press("Enter"); // continues the list
  await page.keyboard.type("second");
  await expect.poll(() => s.file("Ideas/plan.md"), { timeout: 5000 }).toBe("# plan\n\n**Key term**\n- first\n- second");
});

test("wikilinks open (and create) notes; rename, delete and undo", async () => {
  const { page } = s;
  s.write("Home.md", "See [[Other note]] and [[CS201/lec1|lecture one]].\n");
  await page.getByTitle("Search all notes (/ or ctrl+F)").click();
  await page.getByRole("textbox", { name: "Search" }).fill("See");
  await expect(page.getByRole("option", { name: /Home\.md/ })).toBeVisible();
  await page.keyboard.press("ArrowDown");
  await page.keyboard.press("Enter");
  await expect(editor()).toContainText("lecture one");
  await expect(editor()).toBeFocused(); // the app puts the cursor at the hit; wait for that first
  await page.getByRole("tree", { name: "Notes" }).focus(); // preview the line
  await page.locator(".cm-lp-wiki", { hasText: "lecture one" }).click();
  await expect(page.getByRole("region", { name: "Note" })).toContainText("CS201/lec1");
  await page.getByRole("treeitem", { name: "lec1" }).click(); // highlight it in the tree, then r renames
  await expect(page.getByRole("treeitem", { name: "lec1" })).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("r");
  await page.getByRole("dialog", { name: "Rename or move" }).getByRole("textbox").fill("CS201/lecture-1");
  await page.keyboard.press("Enter");
  await expect.poll(() => fs.existsSync(path.join(s.vault, "CS201/lecture-1.md"))).toBe(true);
  await page.getByRole("tree", { name: "Notes" }).focus();
  await page.keyboard.press("x");
  await expect.poll(() => fs.existsSync(path.join(s.vault, "CS201/lecture-1.md"))).toBe(false);
  await page.getByRole("button", { name: "Undo" }).click();
  await expect.poll(() => fs.existsSync(path.join(s.vault, "CS201/lecture-1.md"))).toBe(true);

  // A link to a missing note creates it.
  s.write("Home.md", "See [[Other note]].\n");
  await page.getByRole("tree", { name: "Notes" }).focus();
  await page.keyboard.press("/");
  await page.getByRole("textbox", { name: "Search" }).fill("See");
  await expect(page.getByRole("option", { name: /Other note/ })).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(editor()).toContainText("Other note");
  await expect(editor()).toBeFocused();
  await page.getByRole("tree", { name: "Notes" }).focus();
  await page.locator(".cm-lp-wiki", { hasText: "Other note" }).click();
  await expect.poll(() => fs.existsSync(path.join(s.vault, "Other note.md"))).toBe(true);
});

test("organize side by side, then accept; flashcards from a note", async () => {
  const { page } = s;
  await page.getByRole("treeitem", { name: "CS201" }).click();
  await page.getByRole("treeitem", { name: "lec1" }).click();
  await page.getByTitle("Claude tidies up this note; you see it side by side first").click();
  const panel = page.getByRole("region", { name: "Organized version" });
  await expect(panel.frameLocator("iframe").getByRole("heading", { name: "Organized" })).toBeVisible();
  await panel.getByTitle("Replace your note (Ctrl+Z undoes it)").click();
  await expect.poll(() => s.file("CS201/lec1.md")).toBe("# Organized\n\n- A **tidy** point [1]\n");

  await page.getByRole("tree", { name: "Notes" }).focus();
  await page.keyboard.press("c"); // flashcards from the selected note
  await page.getByRole("dialog", { name: "Make flashcards" }).getByRole("button", { name: "Make it" }).click();
  await expect(page.getByText(/Made flashcards: CS201\/study\/lec1 - flashcards.json/)).toBeVisible();
});

test("trash window restores; preview renders the note", async () => {
  const { page } = s;
  await page.getByRole("treeitem", { name: "CS201" }).click();
  await page.getByRole("treeitem", { name: "lec1" }).click();
  await expect(editor()).toContainText("Lecture 1");
  await page.keyboard.press("Control+r");
  await expect(page.frameLocator('iframe[title="Preview"]').getByRole("cell", { name: "2", exact: true })).toBeVisible();
  await page.keyboard.press("Control+r");
  await expect(editor()).toBeFocused(); // back to editing puts the cursor in the note
  await page.getByRole("tree", { name: "Notes" }).focus();
  await page.keyboard.press("x");
  await expect.poll(() => fs.existsSync(path.join(s.vault, "CS201/lec1.md"))).toBe(false);
  await page.keyboard.press("t");
  const trash = page.getByRole("dialog", { name: "Trash" });
  await expect(trash).toContainText("CS201/lec1.md");
  await page.keyboard.press("r");
  await expect.poll(() => fs.existsSync(path.join(s.vault, "CS201/lec1.md"))).toBe(true);
});

test("click the empty space for the top level; drag and drop moves notes and folders", async () => {
  const { page } = s;
  const tree = page.getByRole("tree", { name: "Notes" });
  const exists = (p: string) => fs.existsSync(path.join(s.vault, p));
  await page.getByRole("treeitem", { name: "CS201" }).click();
  await page.getByRole("treeitem", { name: "lec1" }).click();
  await expect(editor()).toContainText("Lecture 1");
  // Clicking below the items deselects, so a new folder goes in the top level.
  const box = (await tree.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height - 10);
  await expect(page.getByRole("treeitem", { name: "lec1" })).toHaveAttribute("aria-selected", "false");
  await page.getByTitle("New folder (f)").click();
  const dialog = page.getByRole("dialog", { name: "New folder" });
  await expect(dialog).toContainText("the top level");
  await dialog.getByRole("textbox").fill("Archive");
  await page.keyboard.press("Enter");
  await expect.poll(() => exists("Archive")).toBe(true);

  // Drag the note into Archive, then the CS201 folder into Archive too.
  await page.getByRole("treeitem", { name: "lec1" }).dragTo(page.getByRole("treeitem", { name: "Archive" }));
  await expect.poll(() => exists("Archive/lec1.md")).toBe(true);
  await expect(page.getByRole("treeitem", { name: "lec1" })).toHaveAttribute("data-path", "Archive/lec1.md"); // the tree caught up
  expect(exists("CS201/lec1.md")).toBe(false);
  await page.getByRole("treeitem", { name: "CS201" }).dragTo(page.getByRole("treeitem", { name: "Archive" }));
  await expect.poll(() => exists("Archive/CS201")).toBe(true);
  await expect(page.getByRole("treeitem", { name: "CS201" })).toHaveAttribute("data-path", "Archive/CS201");
  // And the note back out to the top level, by dropping it on the empty space.
  await page.getByRole("treeitem", { name: "lec1" }).dragTo(tree, { targetPosition: { x: box.width / 2, y: box.height - 10 } });
  await expect.poll(() => exists("lec1.md")).toBe(true);
});
