import { randomUUID } from "node:crypto";
import type { Page } from "@playwright/test";
import { apiConSesion } from "./consola";
import { crearCuenta, escribir, hoyBogota, nuevaCorrida } from "./recepcion-datos";

// Datos sintéticos del e2e de PQR (plan 04.3-30). Por API, con la sesión del e2e: una cuenta DIRECTO nueva por corrida
// con un envío de un bulto recibido en bodega por «Nuevo envío». Nada real: nombres, dirección y teléfono de prueba. Las
// PQR no se borran (D-05): toda la que registre la prueba queda anotada y `cerrarPendientes` la deja respondida
// (T-4.3-60), también la que no es de ninguna cuenta.

export const VALOR_DECLARADO = "120000";

export type Ficha = {
  id: string;
  numero: number;
  version: number;
  estado: "ABIERTA" | "REABIERTA" | "CERRADA";
  /** Desde cuándo corre el plazo: la recepción o, en una reabierta, el recurso. */
  inicio_plazo: string;
  plazo: { vence_en: string };
  envio: { bultos_siniestrables: { codigo: string }[] } | null;
  movimientos: { id: string; tipo: string; tiene_adjunto: boolean }[];
};

export type DatosPqr = {
  marca: string;
  cuentaId: string;
  nombreCuenta: string;
  envioId: string;
  guia: string;
};

export const leerPqr = (page: Page, id: string) => apiConSesion<Ficha>(page, "GET", `/api/v1/pqr/${id}`);

/** `dias` días de lunes a viernes antes de hoy en Bogotá (AAAA-MM-DD). Con un festivo en medio son menos hábiles. */
export function habilesAtras(dias: number): string {
  const d = new Date(`${hoyBogota()}T00:00:00Z`);
  for (let faltan = dias; faltan > 0; ) {
    d.setUTCDate(d.getUTCDate() - 1);
    if (d.getUTCDay() !== 0 && d.getUTCDay() !== 6) faltan--;
  }
  return d.toISOString().slice(0, 10);
}

/** La página ya debe tener la sesión. */
export async function prepararPqr(page: Page): Promise<DatosPqr> {
  const base = nuevaCorrida(false);
  const marca = base.prefijo.replace("E2E-REC-", "");
  const nombreCuenta = `E2E PQR ${marca}`;
  const cuentaId = await crearCuenta(page, { ...base, nombreCuenta });
  const envio = await escribir<{ id: string; guia_lucg: string }>(
    page,
    "POST",
    "/api/v1/capturas",
    {
      cuenta_id: cuentaId,
      caja_aqui: true,
      bultos: 1,
      referencia: `E2E-PQR-${marca}`,
      destinatario: `Destinatario Prueba ${marca}`,
      telefono: "3000000001",
      direccion: "Calle 1 # 1-1",
      municipio: "Apartadó",
      valor_declarado: VALOR_DECLARADO,
    },
  );
  return { marca, cuentaId, nombreCuenta, envioId: envio.id, guia: envio.guia_lucg };
}

/** PQR registradas por la prueba en curso que aún pueden estar sin cerrar. */
const porCerrar = new Set<string>();

/** Anota toda PQR que la página registre, aunque la prueba falle antes de abrir su detalle. */
export function anotarRegistradas(page: Page): void {
  page.on("response", async (r) => {
    if (r.request().method() !== "POST" || !r.url().endsWith("/api/v1/pqr") || r.status() !== 201) return;
    porCerrar.add(((await r.json()) as { id: string }).id);
  });
}

/** Para `afterEach`: ninguna PQR de la prueba queda abierta. Si alguna no se pudo cerrar, lanza. */
export async function cerrarPendientes(page: Page): Promise<void> {
  let fallo: unknown;
  for (const id of [...porCerrar]) {
    for (let intento = 1; porCerrar.has(id); intento++) {
      try {
        // La prueba pudo dejar la página en otra parte: la sesión se lee de la consola.
        await page.goto("/consola");
        const pqr = await leerPqr(page, id);
        if (pqr.estado !== "CERRADA") {
          await escribir(page, "POST", `/api/v1/pqr/${id}/respuesta`, {
            version: pqr.version,
            texto: "Cierre de una PQR de prueba.",
            fecha: hoyBogota(),
            canal: "TELEFONO",
          });
        }
        porCerrar.delete(id);
      } catch (error) {
        if (intento < 3) await new Promise((r) => setTimeout(r, 2_000 * intento));
        else {
          fallo = error;
          porCerrar.delete(id);
          console.error(`la PQR de prueba ${id} quedó sin cerrar`);
        }
      }
    }
  }
  if (fallo) throw fallo;
}

/** Un PDF mínimo; el texto cambia en cada llamada para que la huella del adjunto sea propia de la corrida. */
export const pdfDePrueba = () =>
  Buffer.from(`%PDF-1.4\n% ${randomUUID()}\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n`, "latin1");
