import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "e2e",
  outputDir: "node_modules/.test-results",
  use: { channel: "chrome", baseURL: "http://127.0.0.1:18731" },
  webServer: {
    command: process.platform === "win32" ? "..\\.venv\\Scripts\\python.exe e2e/server.py" : "../.venv/bin/python e2e/server.py",
    url: "http://127.0.0.1:18731/app/",
    timeout: 150000,
    env: {
      RATE_LIMIT_ENABLED: "false",
      DATABASE_URL: "sqlite://",
      JWT_SECRET_KEY: "test-only-12345678901234567890123456789",
    },
  },
});
