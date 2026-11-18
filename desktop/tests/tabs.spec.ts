// Study, Learn, Ask, Grades and Map, through the real app (Claude is the instant fake).
import { expect, test } from "@playwright/test";
import { type App, launch } from "./helpers";

let s: App;

test.beforeEach(async () => {
  s = await launch({
    "bio.md": "# Cells\nMitochondria make energy. See [[genes]].\n",
    "genes.md": "# Genes\nDNA holds the code.\n",
    "Learn/Go/path.md": "# Learn Go\n\n## Week 1\n- [ ] Basics\n- [ ] Goroutines\n",
  });
});

test.afterEach(async () => s.close());

test("study: make flashcards, then review them with keys", async () => {
  const { page } = s;
  await page.keyboard.press("3");
  await expect(page.getByRole("listbox", { name: "Study items" })).toBeFocused();
  await page.keyboard.press("n");
  const dialog = page.getByRole("dialog", { name: "Make something new" });
  await dialog.getByRole("treeitem", { name: "bio" }).click();
  await dialog.getByRole("button", { name: "Next" }).click();
  await page.getByRole("dialog", { name: "Make flashcards" }).getByRole("button", { name: "Make it" }).click();
  await expect(page.getByRole("option", { name: /Test deck/ })).toContainText("2 new");
  // The selected item's page is previewed in the app (right half), not in a browser.
  await expect(page.frameLocator('iframe[title="Study page preview"]').getByText("What is a test?").first()).toBeAttached();

  await page.getByRole("listbox", { name: "Study items" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("What is a test?")).toBeVisible();
  await page.keyboard.press("Space");
  await expect(page.getByText("A check.")).toBeVisible();
  await page.keyboard.press("3"); // good (and doesn't switch tabs)
  await expect(page.getByText("Fake?")).toBeVisible();
  await page.keyboard.press("Space");
  await page.keyboard.press("4");
  await expect(page.getByText("All done")).toBeVisible();
  const deck = JSON.parse(s.file("study/bio - flashcards.json"));
  expect(deck.cards.every((c: { review?: { reps: number } }) => c.review?.reps === 1)).toBe(true);
  await page.keyboard.press("Escape");
  await expect(page.getByRole("option", { name: /Test deck/ })).toContainText("0 new");
});

test("learn: tick steps and talk to the tutor", async () => {
  const { page } = s;
  await page.keyboard.press("4");
  await expect(page.getByRole("option", { name: /Go/ })).toContainText("0/2 steps");
  await page.getByRole("checkbox", { name: "Basics" }).check();
  await expect.poll(() => s.file("Learn/Go/path.md")).toContain("- [x] Basics");
  await expect(page.getByRole("option", { name: /Go/ })).toContainText("1/2 steps");
  await page.getByRole("textbox", { name: "Ask the tutor" }).fill("teach me");
  await page.keyboard.press("Enter");
  const tutor = page.getByRole("region", { name: "Tutor" });
  await expect(tutor.locator("strong", { hasText: "tidy" })).toBeVisible(); // Markdown, not **tidy**
  await expect(tutor).not.toContainText("**");
});

test("ask: an answer with citations that open the note", async () => {
  const { page } = s;
  await page.keyboard.press("6");
  await expect(page.getByRole("textbox", { name: "Question" })).toBeFocused();
  await page.keyboard.type("What do mitochondria do?");
  await page.keyboard.press("Enter");
  await expect(page.getByText("A tidy point")).toBeVisible();
  await expect(page.getByRole("region", { name: "Ask your notes" }).locator("strong", { hasText: "tidy" })).toBeVisible();
  await expect(page.getByRole("region", { name: "Ask your notes" })).not.toContainText("**");
  await expect(page.getByRole("region", { name: "Sources" })).toContainText("bio");
  await page.getByRole("button", { name: "[1]", exact: true }).click();
  await expect(page.getByRole("region", { name: "Note" })).toContainText("Mitochondria");
  await expect(page.locator(".cm-content")).toBeFocused(); // the citation put the cursor at the cited line
  await page.keyboard.press("Escape"); // leave the editor (number keys type text there), then switch tabs
  await page.keyboard.press("6");
  await expect(page.getByRole("textbox", { name: "Question" })).toBeFocused();
  await page.keyboard.press("Control+s");
  await expect(page.getByText(/Saved as Ask\//)).toBeVisible();
});

test("grades: class, category and score from the keyboard", async () => {
  const { page } = s;
  await page.keyboard.press("7");
  await page.keyboard.press("n");
  await expect(page.getByRole("dialog").getByRole("textbox").first()).toBeFocused();
  await page.keyboard.type("CS201");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.getByRole("option", { name: /CS201/ })).toBeVisible();
  await page.getByRole("listbox", { name: "Classes" }).focus();
  await page.keyboard.press("c");
  await expect(page.getByRole("dialog").getByRole("textbox").first()).toBeFocused();
  await page.keyboard.type("Exams");
  await page.keyboard.press("Tab");
  await page.keyboard.type("100");
  await page.keyboard.press("Enter");
  await page.getByTitle("Enter: edit · a: add score · d: delete").focus();
  await page.keyboard.press("a");
  await page.keyboard.type("Midterm");
  await page.keyboard.press("Tab");
  await page.keyboard.type("45");
  await page.keyboard.press("Tab");
  await page.keyboard.press("Control+a");
  await page.keyboard.type("50");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("option", { name: /CS201/ })).toContainText("A- · 90.0%");
  expect(JSON.parse(s.file("_grades.json"))[0].categories[0].scores[0].earned).toBe(45);
});

test("map: find a node and open it", async () => {
  const { page } = s;
  await page.keyboard.press("5");
  await expect(page.locator("svg[aria-label^='Knowledge web'] circle").first()).toBeVisible();
  await page.keyboard.press("/");
  await page.keyboard.type("genes");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("region", { name: "Selected" })).toContainText("bio"); // its connection
  await page.getByRole("button", { name: "Open (Enter)" }).click();
  await expect(page.getByRole("region", { name: "Note" })).toContainText("DNA holds the code");
});

test("grades: import a class from Canvas and keep it linked", async () => {
  await s.close(); // this test needs Canvas set up before start
  s = await launch({}, { "canvas.json": JSON.stringify({ url: "https://x.instructure.com", token: "t" }) });
  const { page } = s;
  await page.keyboard.press("7");
  await page.getByTitle("Import classes, weights and scores from Canvas (they stay in sync)").click();
  const dialog = page.getByRole("dialog", { name: "Grades from Canvas" });
  await expect(dialog).toContainText("Canvas: 87.2% (B+)");
  await expect(dialog).toContainText("Exams 60%, Homework 40% (drop 1)");
  await dialog.getByRole("button", { name: "Import 1 class" }).click();
  await expect(page.getByRole("option", { name: /CS 201/ })).toContainText("B+ · 87.2%"); // 92 * .6 + 80 * .4, same as Canvas
  await expect(page.getByRole("region", { name: "Class", exact: true })).toContainText("Canvas says 87.2%");
  const saved = JSON.parse(s.file("_grades.json"));
  expect(saved[0].categories.map((c: { name: string }) => c.name)).toEqual(["Exams", "Homework"]);
  // Canvas owns its categories and the class name: read-only here.
  const cls = page.getByRole("region", { name: "Class", exact: true });
  await expect(cls.getByTitle("Synced from Canvas: read-only").first()).toBeVisible();
  await expect(cls.getByRole("button", { name: "Delete" })).toHaveCount(0);
  await page.getByRole("listbox", { name: "Classes" }).focus();
  await page.keyboard.press("d");
  await expect(page.getByText(/synced from Canvas. Use “Stop syncing” first/)).toBeVisible();
  await page.getByRole("button", { name: "Stop syncing" }).click();
  await expect(page.getByRole("region", { name: "Class", exact: true })).not.toContainText("Canvas says");
});

test("study: a cheat sheet preview fits the window at any size", async () => {
  const { page, app } = s;
  await page.keyboard.press("3");
  await page.keyboard.press("n");
  const dialog = page.getByRole("dialog", { name: "Make something new" });
  await dialog.getByRole("radio", { name: "cheat sheet" }).check();
  await dialog.getByRole("treeitem", { name: "bio" }).click();
  await dialog.getByRole("button", { name: "Next" }).click();
  await page.getByRole("dialog", { name: "Make cheat sheet" }).getByRole("button", { name: "Make it" }).click();
  await expect(page.getByRole("option", { name: /cheat sheet|Organized|bio/ }).first()).toBeVisible();

  const frame = async () => {
    await expect.poll(() => page.frames().some((f) => f.url().includes("/study/page") && f.url().includes("fit=true"))).toBe(true);
    return page.frames().find((f) => f.url().includes("/study/page") && f.url().includes("fit=true"))!;
  };
  // Nothing sticks out sideways: the 8.5-inch page is scaled down to the frame.
  const overflow = async () => (await frame()).evaluate(() => {
    const zoom = Number(document.body.style.zoom || 1);
    const d = document.documentElement; // clientWidth excludes the vertical scrollbar
    return { cut: d.scrollWidth > d.clientWidth, zoom };
  });
  await expect.poll(async () => (await overflow()).cut).toBe(false);
  const big = (await overflow()).zoom;
  expect(big).toBeLessThan(1);

  // A smaller window: it re-fits instead of cutting the page off.
  await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0].setSize(1000, 700));
  await expect.poll(async () => (await overflow()).zoom).toBeLessThan(big);
  await expect.poll(async () => (await overflow()).cut).toBe(false);

  // The print copy is the real size (no fit script).
  const res = await page.evaluate(async (url) => (await fetch(url)).text(), (await frame()).url().replace("&fit=true", ""));
  expect(res).not.toContain("SelfOrg preview: fit");
});

test("study: the New dialog shows notes as a folder tree", async () => {
  const { page } = s;
  s.write("Classes/CS201/lec1.md", "# Lecture 1\n");
  await page.keyboard.press("3");
  await page.keyboard.press("n");
  const tree = page.getByRole("dialog", { name: "Make something new" }).getByRole("tree", { name: "Sources" });
  const classes = tree.getByRole("treeitem", { name: "Classes" });
  await expect(classes).toHaveAttribute("aria-expanded", "false");
  await expect(tree.getByRole("treeitem", { name: "lec1" })).toHaveCount(0); // inside a closed folder
  await classes.click();
  await tree.getByRole("treeitem", { name: "CS201" }).click();
  const lec = tree.getByRole("treeitem", { name: "lec1" });
  await expect(lec).toHaveAttribute("style", /padding-left: 2\.2rem/); // nested two levels deep
  await page.getByPlaceholder("Filter by name…").fill("lec");
  await expect(tree.getByRole("treeitem")).toHaveText(["▾Classes", "▾CS201", "lec1"]);
  await lec.dblclick();
  await expect(page.getByRole("dialog", { name: "Make flashcards" })).toContainText("Classes/CS201/lec1.md");
});
