import fs from "node:fs";
import path from "node:path";
import { defineConfig, devices } from "@playwright/test";

function resolveBackendPython(): string {
  const winVenv = path.resolve("../backend/.venv/Scripts/python.exe");
  if (fs.existsSync(winVenv)) {
    return `"${winVenv}"`;
  }
  const unixVenv = path.resolve("../backend/.venv/bin/python");
  if (fs.existsSync(unixVenv)) {
    return `"${unixVenv}"`;
  }
  return "python";
}

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:4173",
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "chromium",
      use: {
        ...devices["Desktop Chrome"],
        ...(process.env.CI ? {} : { channel: "chrome" }),
      },
    },
  ],
  webServer: [
    {
      command: `${resolveBackendPython()} -m scripts.e2e_server`,
      cwd: path.resolve("../backend"),
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: false,
      timeout: 60_000,
    },
    {
      command: "npm run preview -- --host 127.0.0.1 --port 4173",
      url: "http://127.0.0.1:4173",
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
