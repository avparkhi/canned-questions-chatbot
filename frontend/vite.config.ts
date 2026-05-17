import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/topics": "http://localhost:8000",
      "/chat": "http://localhost:8000",
      "/suggestions": "http://localhost:8000",
      "/bank": "http://localhost:8000",
      "/health": "http://localhost:8000",
    },
  },
});
