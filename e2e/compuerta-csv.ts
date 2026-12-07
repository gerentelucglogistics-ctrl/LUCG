// CSV privado de equivalencias de la compuerta H1 (compuerta-dev.spec.ts, D-12). Módulo puro: sin Playwright ni
// archivos, para probarlo con `node --test` (scripts/tests/compuerta-csv.test.ts). Los errores solo llevan conteos.

import { TEXTO_TIPO_DOCUMENTO } from "../apps/web/src/consola/lib/etiquetas.ts";

const CABECERA_CSV = ["nombre", "tipo_documento", "numero_documento", "da", "no_liquidable_motivo"];
/** Texto de cada tipo de documento en el selector de la consola: el mismo catálogo que usa la pantalla. */
export const TEXTO_TIPO = TEXTO_TIPO_DOCUMENTO;

export type FilaCsv = { nombre: string; tipo: string; numero: string; motivo: string };

/** Regla 5 de la skill imile-conector: sin acentos, espacios simples, minúsculas. */
export function normalizarDa(texto: string): string {
  return texto
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/** CSV mínimo (comillas dobles, BOM, CRLF); sin dependencias nuevas. */
export function parsearCsv(texto: string): string[][] {
  const filas: string[][] = [];
  let fila: string[] = [];
  let campo = "";
  let entre = false;
  const limpio = texto.replace(/^\uFEFF/, "");
  for (let i = 0; i < limpio.length; i++) {
    const c = limpio[i]!;
    if (entre) {
      if (c === '"' && limpio[i + 1] === '"') {
        campo += '"';
        i++;
      } else if (c === '"') entre = false;
      else campo += c;
    } else if (c === '"') entre = true;
    else if (c === ",") {
      fila.push(campo);
      campo = "";
    } else if (c === "\n" || c === "\r") {
      if (c === "\r" && limpio[i + 1] === "\n") i++;
      fila.push(campo);
      campo = "";
      if (fila.some((x) => x.trim() !== "")) filas.push(fila);
      fila = [];
    } else campo += c;
  }
  fila.push(campo);
  if (fila.some((x) => x.trim() !== "")) filas.push(fila);
  return filas;
}

/**
 * DA normalizado -> fila del CSV. Solo valida la cabecera y que haya algún DA: las filas se validan después, y solo
 * las de los DA pendientes (`revisarPendientes`), porque las de DA ya resueltos no se usan.
 */
export function leerCsv(texto: string): Map<string, FilaCsv> {
  const filas = parsearCsv(texto);
  const cabecera = (filas[0] ?? []).map((c) => c.trim());
  if (!CABECERA_CSV.every((c, i) => cabecera[i] === c)) {
    throw new Error(`el CSV privado debe tener la cabecera ${CABECERA_CSV.join(",")}`);
  }
  const mapa = new Map<string, FilaCsv>();
  let repetidos = 0;
  for (const f of filas.slice(1)) {
    const [nombre = "", tipo = "", numero = "", da = "", motivo = ""] = f.map((x) => x.trim());
    const clave = normalizarDa(da);
    if (clave === "") continue;
    if (mapa.has(clave)) repetidos++;
    else mapa.set(clave, { nombre, tipo, numero, motivo });
  }
  if (mapa.size === 0) throw new Error("el CSV privado no trae ningún DA");
  // Dos filas con el mismo DA normalizado serían ambiguas: nunca se elige una en silencio.
  if (repetidos > 0) throw new Error(`DA repetidos en el CSV privado: ${repetidos}`);
  return mapa;
}

/** Una fila sirve si trae motivo de no liquidable o un repartidor completo (nombre, tipo del catálogo y número). */
export function filaCompleta(f: FilaCsv): boolean {
  return f.motivo !== "" || (f.nombre !== "" && f.numero !== "" && Object.hasOwn(TEXTO_TIPO, f.tipo));
}

/**
 * Falla cerrado, solo con conteos, si algún DA pendiente no tiene fila en el CSV o su fila está incompleta. Las filas
 * de DA que no están pendientes no se revisan.
 */
export function revisarPendientes(csv: Map<string, FilaCsv>, dasPendientes: string[]): void {
  let sinFila = 0;
  let incompletas = 0;
  for (const da of dasPendientes) {
    const fila = csv.get(normalizarDa(da));
    if (fila === undefined) sinFila++;
    else if (!filaCompleta(fila)) incompletas++;
  }
  if (sinFila > 0) throw new Error(`DA pendientes sin fila en el CSV privado: ${sinFila}`);
  if (incompletas > 0) throw new Error(`DA pendientes con fila incompleta en el CSV privado (sin motivo ni repartidor completo): ${incompletas}`);
}
