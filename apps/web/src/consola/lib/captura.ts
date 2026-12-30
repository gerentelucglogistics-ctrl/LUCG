import type { components } from "@lucg/api-client";
import { ErrorApi } from "./errores";
import { TEXTOS_PESO } from "./textosTarifas";

// Captura rápida (D-04): valores del formulario y su cuerpo para la API. Solo presentación (regla 5).

type Esquemas = components["schemas"];

/** Lo que se teclea en la captura (D-04): todo texto; `aCuerpo` lo convierte al cuerpo de la API. */
export type ValoresCaptura = {
  bultos: string;
  peso: string;
  destinatario: string;
  telefono: string;
  direccion: string;
  municipio: string;
  referencia: string;
  valor_declarado: string;
  recaudo: string;
  observaciones: string;
  remitente_nombre: string;
  remitente_telefono: string;
};

export const valoresVacios: ValoresCaptura = {
  bultos: "1",
  peso: "",
  destinatario: "",
  telefono: "",
  direccion: "",
  municipio: "",
  referencia: "",
  valor_declarado: "",
  recaudo: "",
  observaciones: "",
  remitente_nombre: "",
  remitente_telefono: "",
};

const OBLIGATORIOS = ["bultos", "destinatario", "telefono", "direccion", "municipio"] as const;

/** Solo que los obligatorios no estén vacíos: el formato, el rango y la cobertura los decide la API (regla 5). */
export function capturaCompleta(v: ValoresCaptura): boolean {
  return OBLIGATORIOS.every((c) => v[c].trim() !== "");
}

const textoONulo = (t: string) => t.trim() || null;

/**
 * Cuerpo de la API: textos vacíos → null y bultos a número (un valor no entero lo rechaza la API con su motivo). El peso
 * viaja como se tecleó, con su coma, y vacío no viaja.
 */
export function aCuerpo(v: ValoresCaptura): Esquemas["EnvioDeSobranteIn"] {
  return {
    bultos: Number(v.bultos),
    ...(v.peso.trim() ? { peso: v.peso.trim() } : {}),
    destinatario: v.destinatario.trim(),
    telefono: v.telefono.trim(),
    direccion: v.direccion.trim(),
    municipio: v.municipio.trim(),
    referencia: textoONulo(v.referencia),
    valor_declarado: textoONulo(v.valor_declarado),
    recaudo: textoONulo(v.recaudo),
    observaciones: textoONulo(v.observaciones),
    remitente_nombre: textoONulo(v.remitente_nombre),
    remitente_telefono: textoONulo(v.remitente_telefono),
  };
}

/** Un rechazo de la API por el remitente: aunque la pantalla no sepa el tipo de la cuenta, se muestran sus campos. */
export function pideRemitente(e: unknown): boolean {
  return e instanceof ErrorApi && (e.message.startsWith("REMITENTE_") || e.message === "TELEFONO_REMITENTE_INVALIDO");
}

/**
 * Errores por campo de un 422 de validación de la API (`campos` de `ErrorApi`); nada más del cuerpo. PESO_INVALIDO no
 * nombra su campo: se le pone aquí.
 */
export function camposDeError(e: unknown): Readonly<Record<string, string>> {
  if (!(e instanceof ErrorApi)) return {};
  return e.message === "PESO_INVALIDO" ? { ...e.campos, peso: TEXTOS_PESO.falta } : e.campos;
}
