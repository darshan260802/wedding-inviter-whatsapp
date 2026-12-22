import { defineConfig } from "@playwright/test";
export default defineConfig({
  use: { baseURL: "http://127.0.0.1:8766", channel: "chromium" },
  webServer: {
    command:
      "INVITER_HOME=.inviter-test .venv/bin/uvicorn main:app --port 8766",
    port: 8766,
  },
});
