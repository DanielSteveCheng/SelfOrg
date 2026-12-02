// The built app (npm run dist → release/win-unpacked): its private Python, the app:// page, the engine.
// Run after a build: npm run test:packaged (skipped in the normal test run).
import { _electron as electron, expect, test } from "@playwright/test";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const EXE = path.join(__dirname, "..", "release", "win-unpacked", "SelfOrg.exe");
test.skip(!process.env.SELFORG_PACKAGED_TEST, "run with npm run test:packaged after npm run dist");

test("the installed app starts on its own Python and shows Today", async () => {
  expect(fs.existsSync(EXE), "build it first: npm run dist").toBe(true);
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "selforg-packaged-"));
  fs.mkdirSync(path.join(tmp, "home"));
  // A home with a set location, so the weather doesn't look up this computer's IP address.
  fs.writeFileSync(path.join(tmp, "home", "config.toml"), `vault = "${path.join(tmp, "vault").replaceAll("\\", "/")}"\nweather_location = "35.78,-78.64"\n`);
  const { ELECTRON_RUN_AS_NODE: _, SELFORG_PYTHON: _p, ...env } = process.env;
  const app = await electron.launch({
    executablePath: EXE,
    env: { ...(env as Record<string, string>), SELFORG_HOME: path.join(tmp, "home"), SELFORG_API_ARGS: "--no-background",
      PATH: "C:\\Windows\\System32" }, // no Python on PATH: it must use its own
  });
  try {
    const page = await app.firstWindow();
    await expect(page.getByRole("listbox", { name: "Tasks" })).toBeVisible({ timeout: 30_000 });
    expect(page.url()).toBe("app://selforg/index.html"); // not file://
    const facts = await app.evaluate(({ app: a }) => ({ packaged: a.isPackaged, resources: process.resourcesPath }));
    expect(facts.packaged).toBe(true);
    expect(fs.existsSync(path.join(facts.resources, "runtime", "python.exe"))).toBe(true);
    // Add a task: the page talks to the engine through CORS from app://selforg.
    await page.getByPlaceholder(/Add a task/).fill("Packaged task");
    await page.keyboard.press("Enter");
    await expect(page.getByRole("option", { name: /Packaged task/ })).toBeVisible();
    expect(fs.readdirSync(path.join(tmp, "vault", "_tasks")).length).toBe(1);
    // Settings → General → About & updates shows this version (updates are off for a test home).
    await page.keyboard.press("Control+,");
    await expect(page.getByText(/^SelfOrg \d+\.\d+\.\d+$/)).toBeVisible();
  } finally {
    await app.close();
    fs.rmSync(tmp, { recursive: true, force: true });
  }
});
