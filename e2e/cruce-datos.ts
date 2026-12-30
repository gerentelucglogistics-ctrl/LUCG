import { execFileSync } from "node:child_process";
import { randomUUID } from "node:crypto";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, tokenDePagina } from "./consola";
import { escribir, hoyBogota } from "./recepcion-datos";

// Datos sintéticos del e2e del cruce diario (plan 04.4-21). Cada corrida crea su propia cuenta «IMILE E2E Cruce <corrida>»
// (el nombre que empieza por IMILE le da el conector) y nunca registra el inicio sobre otra (T-4.4-46). Los Excel salen de
// `scripts/practica/libros_imile.py`; nada real.

const MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

/** Una guía más larga que el máximo del importador (100): este la rechaza y el lector del cruce sí la cuenta. */
export const guiaLarga = (base: string) => base.padEnd(101, "X");

export type Cuenta = { id: string; nombre: string; marca: string };

/** `AAAA-MM-DD` de hace `n` días en Bogotá (Colombia no cambia de hora). */
export function diaAtras(n: number): string {
  const d = new Date(`${hoyBogota()}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - n);
  return d.toISOString().slice(0, 10);
}

export const nuevaMarca = () => `${Date.now().toString(36)}${randomUUID().slice(0, 4)}`.toUpperCase();

/** Cuenta ficticia con contrato desde hoy. Un aliado cuyo nombre empieza por «IMILE» recibe el conector. */
export async function crearCuentaE2e(
  page: Page,
  tipo: "ALIADO" | "DIRECTO",
  nombre: string,
  marca: string,
): Promise<Cuenta> {
  const { id } = await escribir<{ id: string }>(page, "POST", "/api/v1/cuentas", {
    tipo,
    nombre,
    contrato_inicial: {
      vigente_desde: hoyBogota(),
      modalidad_legal: "SUBCONTRATISTA",
      operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    },
  });
  return { id, nombre, marca };
}

export const crearCuentaCruce = (page: Page, marca: string) =>
  crearCuentaE2e(page, "ALIADO", `IMILE E2E Cruce ${marca}`, marca);

/** Una fila: la guía y su hora de Bogotá; `null` deja la hora ilegible (el importador la rechaza). */
export type Fila = [guia: string, hora: string | null];

// El CLI del generador solo admite horas válidas: aquí se llama a su función `generar`.
const GENERAR = `
import json, sys
from datetime import datetime
sys.path.insert(0, "../../scripts/practica")
from libros_imile import FORMATO_HORA, generar

class SinHora:
    def strftime(self, _):
        return "sin hora"

e = json.load(sys.stdin)
filas = [(g, datetime.strptime(h, FORMATO_HORA) if h else SinHora()) for g, h in e["filas"]]
sys.stdout.buffer.write(generar(e["tipo"], filas))
`;

function libro(tipo: "llegada" | "entregas", filas: Fila[]): Buffer {
  return execFileSync("uv", ["run", "--frozen", "python", "-c", GENERAR], {
    cwd: path.resolve(__dirname, "../apps/api"),
    input: JSON.stringify({ tipo, filas }),
    maxBuffer: 20 * 1024 * 1024,
    timeout: 180_000,
  });
}

/** Carga un archivo de la cuenta por la API y espera a que el worker termine la importación. */
export async function importar(
  page: Page,
  cuenta: Cuenta,
  tipo: "llegada" | "entregas",
  filas: Fila[],
): Promise<void> {
  const r = await page.request.fetch(`${process.env.BASE_URL_API}/api/v1/importaciones/imile`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    multipart: {
      cuenta_id: cuenta.id,
      archivo: { name: `${tipo}-${cuenta.marca}.xlsx`, mimeType: MIME_XLSX, buffer: libro(tipo, filas) },
    },
  });
  if (!r.ok()) throw new Error(`cargar ${tipo}: HTTP ${r.status()}`);
  const { id } = (await r.json()) as { id: string };
  await expect
    .poll(async () => (await apiConSesion<{ estado: string }>(page, "GET", `/api/v1/importaciones/${id}`)).estado, {
      timeout: 120_000,
      intervals: [1_000, 2_000],
    })
    .toMatch(/^(COMPLETADA|COMPLETADA_CON_ERRORES|FALLIDA)$/);
}

export type DiaMedido = { dia: string; resultado: string; diferencias: number | null; midiendo?: boolean };

/**
 * Espera a que el worker haya medido los días con el resultado y las diferencias esperados (`"EXPLICADO:1"`), y a que
 * ninguno siga midiéndose: mientras tanto la pantalla no ofrece acciones.
 */
export async function esperarDias(page: Page, cuenta: Cuenta, esperado: Record<string, string>): Promise<void> {
  const dias = Object.keys(esperado).sort();
  await expect
    .poll(
      async () => {
        const vistos: Record<string, string> = {};
        const { items } = await apiConSesion<{ items: DiaMedido[] }>(page, "GET", `/api/v1/cruce/dias?cuenta_id=${cuenta.id}`);
        for (const dia of dias) {
          const medido = items.find((d) => d.dia === dia);
          if (!medido) continue;
          const { midiendo } = await apiConSesion<{ midiendo: boolean }>(
            page,
            "GET",
            `/api/v1/cruce/dias/${dia}?cuenta_id=${cuenta.id}`,
          );
          vistos[dia] = midiendo ? "midiendo" : `${medido.resultado}:${medido.diferencias}`;
        }
        return vistos;
      },
      { timeout: 150_000, intervals: [1_000, 2_000, 3_000] },
    )
    .toEqual(esperado);
}
