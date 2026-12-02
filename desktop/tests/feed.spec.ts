// The Feed tab, with the fake search APIs and fake Claude (--fake-network): add a keyword, read
// the article on the left, explore related research, filter by tags.
import { expect, test } from "@playwright/test";
import { type App, launch } from "./helpers";

let s: App;
test.beforeEach(async () => {
  s = await launch({});
});
test.afterEach(async () => s.close());

test("feed: keyword, article, explore related", async () => {
  const { page } = s;
  await page.keyboard.press("7");
  const list = page.getByRole("listbox", { name: "Articles" });
  await expect(list).toBeFocused();
  await expect(page.getByRole("region", { name: "Article" })).toContainText("Add a keyword");

  // a adds a keyword; it's searched right away.
  await page.keyboard.press("a");
  await page.getByRole("dialog", { name: "Add a keyword" }).getByRole("textbox").fill("quantum error correction");
  await page.keyboard.press("Enter");
  await expect(list.getByRole("option")).toHaveCount(2); // the news story and the paper (the oil paper isn't relevant)
  await expect(page.getByText(/Found 2 articles about “quantum error correction”/)).toBeVisible();
  const paper = list.getByRole("option", { name: /Surface Codes Below Threshold/ });
  await expect(paper).toContainText("quantum error correction"); // its tag, on top
  await expect(paper).not.toContainText("Summary"); // no summaries in the list: they're made on request
  await expect(list.getByRole("option", { name: /ClickBait/ })).toHaveCount(0); // not a reputable site

  // The left side: Claude's summary and the real abstract.
  await paper.click();
  const article = page.getByRole("region", { name: "Article" });
  await expect(article.getByRole("heading", { level: 1 })).toHaveText("Surface Codes Below Threshold on a Superconducting Processor");
  await expect(article).toContainText("We demonstrate logical error rates");
  await expect(article).toContainText("Ada Lovelace, Alan Turing");
  await expect(article).toContainText("cited by 12");

  // Summarize: Claude reads the full paper (its open-access PDF, read by the engine).
  await article.getByRole("button", { name: /Summarize/ }).click();
  const summary = article.getByRole("region", { name: "Claude's summary" });
  await expect(summary).toContainText(/A summary from \d+ words/);
  await expect(summary).toContainText("Summary · Claude, from the full paper (PDF)");
  await expect(summary.getByText("Key points")).toBeVisible();

  // Save keeps it under Saved (in the vault, synced).
  await article.getByRole("button", { name: "Save", exact: true }).click();
  await expect(article.getByRole("button", { name: "Unsave" })).toBeVisible();
  await expect.poll(() => s.file("_feed/saved.json")).toContain("Surface Codes Below Threshold");
  await page.getByRole("button", { name: /^Saved/ }).click();
  await expect(list.getByRole("option")).toHaveCount(1);
  await expect(summary).toBeVisible(); // the saved copy has the summary too
  await page.getByRole("button", { name: "All", exact: true }).click();

  // Explore related: Claude plans searches, the APIs answer, it gets its own tag.
  await article.getByRole("button", { name: /Explore related/ }).click();
  await expect(page.getByText("Found 1 related article: QEC decoders.")).toBeVisible();
  await expect(page.getByRole("button", { name: "QEC decoders", exact: true })).toHaveAttribute("aria-pressed", "true");
  await expect(list.getByRole("option")).toHaveCount(1);
  await expect(list.getByRole("option").first()).toContainText("Decoding surface codes in real time");
  await expect(page.getByText("Related to “Surface Codes Below Threshold")).toBeVisible();

  // Back to everything; keys move through the list.
  await page.getByRole("button", { name: "All", exact: true }).click();
  await expect(list.getByRole("option")).toHaveCount(2);
  await list.focus();
  await page.keyboard.press("Home");
  await expect(list.getByRole("option").first()).toHaveAttribute("aria-selected", "true");
  await page.keyboard.press("ArrowDown");
  await expect(list.getByRole("option").nth(1)).toHaveAttribute("aria-selected", "true");
});
