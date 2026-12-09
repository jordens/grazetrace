import { defineConfig } from "@playwright/test";
import { resolve } from "node:path";

const baseURL = "http://127.0.0.1:18765";
const storage = process.env.GRAZETRACE_DOWNLOAD_ONLY
  ? "--download-only"
  : "--project-dir test-results/projects";

export default defineConfig({
  testDir: "tests/browser",
  timeout: 120_000,
  forbidOnly: Boolean(process.env.CI),
  webServer: {
    env: {
      HOME: resolve("test-results/home"),
      USERPROFILE: resolve("test-results/home"),
    },
    command: `python -m grazetrace.workbench events/berlin.json ${storage} --port 18765`,
    url: baseURL,
  },
  use: {
    baseURL,
    channel: "chromium",
    launchOptions: { executablePath: process.env.CHROME_BIN },
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
});
