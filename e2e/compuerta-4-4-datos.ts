import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion } from "./consola";
import type { Cuenta, DiaMedido } from "./cruce-datos";
import { fueraDelRepo } from "./fuera-del-repo";
import { escribir, hoyBogota } from "./recepcion-datos";

// Piezas comunes del ensayo de la fase 4.4 (D-20), que corre `scripts/compuerta-4-4.sh`. La carpeta de la corrida va
// fuera del repo (T-4.4-52). La salida solo dice estados y conteos: nunca guías, nombres, correos ni claves.

/** Carpeta privada de la corrida: existe y está fuera del repo. */
export function salida(): string {
  const carpeta = process.env.COMPUERTA_SALIDA?.trim();
  if (!carpeta || !fueraDelRepo(carpeta)) throw new Error("COMPUERTA_SALIDA falta o está dentro del repo");
  return carpeta;
}

export const guardar = (nombre: string, datos: unknown) =>
  fs.writeFileSync(path.join(salida(), nombre), `${JSON.stringify(datos, null, 2)}\n`, { mode: 0o600 });

export function leer<T>(nombre: string): T {
  const ruta = path.join(salida(), nombre);
  if (!fs.existsSync(ruta)) throw new Error(`falta ${nombre} en la carpeta: corre antes el paso que lo escribe`);
  return JSON.parse(fs.readFileSync(ruta, "utf8")) as T;
}

// --- comprobaciones ------------------------------------------------------------------------------------------

let fallos = 0;

/** Imprime `ok <qué>` o `FALLÓ <qué>` y lo anota para el total del script. */
export function comprobar(condicion: boolean, que: string): boolean {
  console.log(`${condicion ? "ok" : "FALLÓ"} ${que}`);
  fs.appendFileSync(path.join(salida(), "resultados.txt"), condicion ? "ok\n" : "fallo\n", { mode: 0o600 });
  if (!condicion) fallos += 1;
  return condicion;
}

/** Comprobación sin la que no se puede seguir. */
export function exigir(condicion: boolean, que: string): void {
  if (!comprobar(condicion, que)) throw new Error(`no se puede seguir: ${que}`);
}

/** Falla la prueba del paso si alguna comprobación falló. */
export const terminarPaso = () => expect(fallos, "comprobaciones que fallaron").toBe(0);

/** Espera a que `ver` devuelva `esperado` (estados y conteos); si no llega, dice qué vio. */
export async function esperar(que: string, esperado: string, ver: () => Promise<string>, minutos = 10): Promise<void> {
  const limite = Date.now() + minutos * 60_000;
  let visto = await ver();
  while (visto !== esperado && Date.now() < limite) {
    await new Promise((ok) => setTimeout(ok, 2_000));
    visto = await ver();
  }
  exigir(visto === esperado, visto === esperado ? que : `${que} (se vio «${visto}», se esperaba «${esperado}»)`);
}

// --- cuenta y días -------------------------------------------------------------------------------------------

/** Cuenta nueva por corrida (T-4.4-51): el nombre que empieza por IMILE le da el conector. */
export async function crearCuentaEnsayo(page: Page, marca: string, sufijo = ""): Promise<Cuenta> {
  const nombre = `IMILE Ensayo ${marca}${sufijo}`;
  const { id } = await escribir<{ id: string }>(page, "POST", "/api/v1/cuentas", {
    tipo: "ALIADO",
    nombre,
    contrato_inicial: {
      vigente_desde: hoyBogota(),
      modalidad_legal: "SUBCONTRATISTA",
      operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    },
  });
  return { id, nombre, marca };
}

export type Medicion = {
  tipo: string;
  hora: string;
  resultado: string | null;
  resultado_anterior: string | null;
  motivo_medicion: string | null;
};

export type Detalle = DiaMedido & {
  medicion_id: string;
  sin_causa: number | null;
  entregas_sin_hoja: number | null;
  midiendo: boolean;
  faltan: string[];
  comparacion: unknown[];
  reconteo: { estado: string } | null;
  error_plataforma: { corregido_en: string | null } | null;
  /** El más reciente primero. */
  historial: Medicion[];
};

/** El detalle del día; null si aún no se ha medido. */
export async function detalleDia(page: Page, cuentaId: string, dia: string): Promise<Detalle | null> {
  try {
    return await apiConSesion<Detalle>(page, "GET", `/api/v1/cruce/dias/${dia}?cuenta_id=${cuentaId}`);
  } catch (e) {
    if (String(e).includes("HTTP 404")) return null;
    throw e;
  }
}

/** Las mediciones del historial, la más antigua primero. */
export const mediciones = (d: Detalle) => d.historial.filter((e) => e.tipo === "MEDICION").reverse();

/** Estado de un día en una palabra: resultado, diferencias y, en espera, qué archivos faltan. */
export async function estadoDia(page: Page, cuentaId: string, dia: string): Promise<string> {
  const d = await detalleDia(page, cuentaId, dia);
  if (!d) return "sin medir";
  if (d.midiendo) return "midiendo";
  if (d.resultado === "EN_ESPERA") return `EN_ESPERA:${[...d.faltan].sort().join("+") || "reconteo"}`;
  return `${d.resultado}:${d.diferencias}`;
}
