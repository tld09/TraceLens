import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: {
    rollupOptions: { input: ["index.html", "docs.html"] },
  },
  // Monaco also vendors a copy. Redirect its relative import to the locked package.
  resolve: {
    alias: [
      { find: /^\.\/dompurify\/dompurify\.js$/, replacement: "dompurify" },
    ],
  },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
