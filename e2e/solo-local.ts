import type { Page } from "@playwright/test";
import { test } from "./bypass";

const ES_DE_ESTA_MAQUINA = ["localhost", "127.0.0.1"];

/**
 * Para lo que solo puede existir en local: fuera del proyecto `local` la prueba se omite con su motivo. El nombre del
 * proyecto no basta, porque `local` con direcciones de otro ambiente también escribiría allá: en ese caso falla. La consola
 * usa su propia `VITE_API_URL`, que aquí no se ve; por eso se corta toda petición de la página que salga de esta máquina.
 */
export async function soloLocal(page: Page, motivo: string): Promise<void> {
  test.skip(test.info().project.name !== "local", motivo);
  const destinos = [
    process.env.BASE_URL_API,
    process.env.BASE_URL_WEB ?? "http://localhost:5173",
    process.env.E2E_SUPABASE_URL,
  ];
  if (!destinos.every((url) => url && ES_DE_ESTA_MAQUINA.includes(new URL(url).hostname))) {
    throw new Error("esta prueba solo escribe en la base local y alguna dirección es de otro ambiente (T-5.1-56)");
  }
  await page.route(
    (url) => /^https?:$/.test(url.protocol) && !ES_DE_ESTA_MAQUINA.includes(url.hostname),
    (ruta) => ruta.abort(),
  );
}
