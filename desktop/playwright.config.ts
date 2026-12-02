import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests",
  timeout: 120_000, // (room for one retry of a slow app start, see tests/helpers.ts)
  workers: 1, // each test starts the whole app (Electron + the Python API)
  reporter: "list",
});
