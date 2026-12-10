import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Igual que apps/driver/vite.config.ts: zxing-wasm trae una URL de jsDelivr por defecto en su locateFile; la sobrescribimos
// con el wasm local (consola/lib/escaner.ts), pero la cadena sigue en el bundle. Se quita para que el build no contenga
// ninguna ruta a CDN (T-00.3-30).
const sinCdnZxing = {
  name: "sin-cdn-zxing",
  renderChunk: (codigo: string) => codigo.replaceAll("https://fastly.jsdelivr.net/npm/zxing-wasm@", "/zxing-wasm-local/"),
};

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(process.env.VERCEL_GIT_COMMIT_SHA ?? process.env.APP_VERSION ?? "dev"),
  },
  plugins: [sinCdnZxing, react(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        // El seguimiento público (/t/:guia) va en su propio chunk para no cargar la consola.
        manualChunks: { tracking: ["./src/tracking/Tracking.tsx"] },
      },
    },
  },
});
