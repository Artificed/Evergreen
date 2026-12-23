import { defineConfig, devices } from "@playwright/test";

const isCi = Boolean(process.env.CI);
const deployed = process.env.PAGE_URL;
const local = "http://localhost:4173";

export default defineConfig({
  testDir: "e2e",
  forbidOnly: isCi,
  fullyParallel: true,
  retries: isCi ? 1 : 0,
  reporter: isCi ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: deployed ?? local, trace: "retain-on-failure" },
  projects: [
    { name: "desktop", use: devices["Desktop Chrome"] },
    { name: "phone", use: devices["Pixel 7"] },
    { name: "iphone", use: devices["iPhone 15"] },
    { name: "firefox", use: devices["Desktop Firefox"] },
  ],
  ...(deployed
    ? {}
    : {
        webServer: {
          command: "npm run build && npx vite preview --strictPort",
          url: local,
          reuseExistingServer: !isCi,
        },
      }),
});
