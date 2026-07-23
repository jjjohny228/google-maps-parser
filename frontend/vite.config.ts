import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Proxy Django-served paths during development. /media carries analysis screenshots
    // and mockup assets; /site serves the public mockup pages (the target of the dashboard
    // "view" links) — both are rendered by Django, not the React app.
    proxy: {
      "/api": "http://localhost:8000",
      "/media": "http://localhost:8000",
      "/site": "http://localhost:8000",
    },
  },
});
