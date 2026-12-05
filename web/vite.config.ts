import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const api = process.env.MEMORYMESH_API ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": api, "/fonts": api },
  },
  build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
});
