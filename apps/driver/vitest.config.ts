import { defineConfig, mergeConfig } from "vitest/config";
import viteConfig from "./vite.config";

// Hereda vite.config.ts (define de __APP_VERSION__ y plugins). Los componentes (*.test.tsx) se prueban en jsdom; las
// pruebas de la cola (*.test.ts) siguen en node con fake-indexeddb.
export default mergeConfig(
  viteConfig,
  defineConfig({
    test: {
      environmentMatchGlobs: [["src/**/*.test.tsx", "jsdom"]],
      setupFiles: ["./src/test/setup.ts"],
    },
  }),
);
