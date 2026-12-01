import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    // Lets a Cloudflare quick tunnel (cloudflared tunnel --url http://localhost:5173) serve the app.
    allowedHosts: [".trycloudflare.com"],
    // The browser calls /api on the same origin and Vite forwards it to the backend, so one
    // tunnel covers both and there's no cross-origin request to allow.
    proxy: {
      "/api": {
        target: BACKEND_URL,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});
