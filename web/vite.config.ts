/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    // Tests type whole questions with user-event; with every file running in parallel on a busy
    // CPU that can pass 5 s, the default limit, though each takes 1-2 s on its own.
    testTimeout: 15000,
  },
});
