import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests",
  timeout: 60_000,
  workers: 1, // each test starts the whole app (Electron + the Python API)
  reporter: "list",
});
