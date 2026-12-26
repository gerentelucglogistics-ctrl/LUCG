import { randomUUID } from "node:crypto";
import type { Page } from "@playwright/test";
import { tokenDePagina } from "./consola";

// Datos sintéticos del e2e de relación, recepción y acta (plan 02.3-17). Nada real: nombres y direcciones de prueba,
// teléfonos ficticios y correos del dominio reservado `.test` en local o la dirección de prueba del proveedor en dev
// (T-2.3-71, T-2.3-72: en dev el worker solo puede entregar a esa dirección y nunca a una persona).

/** Código del Code 128 que reproduce la cámara falsa (`e2e/fixtures/codigo128.y4m`). */
export const CODIGO_CAMARA = "LUCG-PRUEBA-01-1";

/** Dirección de prueba de Resend: acepta el envío y no entrega a nadie (ADR-025). */
const CORREO_PRUEBA_PROVEEDOR = "delivered@resend.dev";

export const hoyBogota = (): string => new Intl.DateTimeFormat("en-CA", { timeZone: "America/Bogota" }).format(new Date());

export type Corrida = {
  /** Prefijo único de la corrida: los códigos y la cuenta no chocan con corridas anteriores. */
  prefijo: string;
  nombreCuenta: string;
  correos: string[];
  /** Bulto del envío 1: el de la cámara en local; uno propio de la corrida en dev. */
  codigoUno: string;
  /** Envío 2: el primero se recibe con el lector y el segundo se marca dañado. */
  codigosDos: [string, string];
  /** Envío 3: el primero se recibe y el segundo queda faltante. */
  codigosTres: [string, string];
  /** Código que no está en la relación: sobrante. */
  sobrante: string;
};

export function nuevaCorrida(conCamara: boolean): Corrida {
  const marca = `${Date.now().toString(36)}${randomUUID().slice(0, 4)}`.toUpperCase();
  const prefijo = `E2E-REC-${marca}`;
  return {
    prefijo,
    nombreCuenta: `E2E Recepción ${marca}`,
    correos: conCamara ? [`actas-${marca.toLowerCase()}@lucg.test`] : [CORREO_PRUEBA_PROVEEDOR],
    codigoUno: conCamara ? CODIGO_CAMARA : `${prefijo}-1-1`,
    codigosDos: [`${prefijo}-2-1`, `${prefijo}-2-2`],
    codigosTres: [`${prefijo}-3-1`, `${prefijo}-3-2`],
    sobrante: `${prefijo}-SOBRANTE`,
  };
}

/** Relación .csv como la guarda Excel es-CO: BOM, separador `;`, coma decimal. 3 envíos y 5 bultos. */
export function csvRelacion(c: Corrida): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    `${c.prefijo}-1;1;${c.codigoUno};Destinatario Prueba 1;300 000 0001;Calle 1 # 1-1;Apartadó;1.234,50;0;`,
    `${c.prefijo}-2;2;"${c.codigosDos.join(";")}";Destinatario Prueba 2;3000000002;Calle 2 # 2-2;Turbo;50000;0;`,
    `${c.prefijo}-3;2;"${c.codigosTres.join(";")}";Destinatario Prueba 3;3000000003;Calle 3 # 3-3;Apartadó;;0;Frágil`,
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

/**
 * Escritura en la API con la sesión de la página y su propia `Idempotency-Key` (regla 4). El error solo lleva el método,
 * la ruta sin ids y el estado: nunca el cuerpo ni el token.
 */
export async function escribir<T>(page: Page, metodo: "POST" | "PATCH", ruta: string, datos: unknown): Promise<T> {
  const api = process.env.BASE_URL_API ?? "";
  const r = await page.request.fetch(`${api}${ruta}`, {
    method: metodo,
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    data: datos,
  });
  if (!r.ok()) {
    // Solo el código estable del error de dominio o la ubicación del campo inválido: nunca valores enviados.
    const cuerpo = (await r.json().catch(() => ({}))) as { title?: string; detail?: { loc?: unknown[] }[] };
    const motivo = cuerpo.title ?? (Array.isArray(cuerpo.detail) ? cuerpo.detail.map((d) => d.loc?.join(".")).join(", ") : "");
    throw new Error(`${metodo} ${ruta.replace(/[0-9a-f-]{36}/g, ":id")}: HTTP ${r.status()} ${motivo}`.trim());
  }
  return (await r.json()) as T;
}

/**
 * Cuenta DIRECTO nueva con contrato vigente desde hoy y correos de notificación sintéticos; `reglas` cambia las del
 * contrato. Devuelve su id.
 */
export async function crearCuenta(page: Page, c: Corrida, reglas?: Record<string, unknown>): Promise<string> {
  const cuenta = await escribir<{ id: string }>(page, "POST", "/api/v1/cuentas", {
    tipo: "DIRECTO",
    nombre: c.nombreCuenta,
    // Subcontratista con el operador sintético de los demás e2e (sembrar-cuentas-e2e.sh): el servicio propio exige la
    // habilitación postal de LUCG, que el ambiente puede no tener (D-21).
    contrato_inicial: {
      vigente_desde: hoyBogota(),
      reglas,
      modalidad_legal: "SUBCONTRATISTA",
      operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    },
  });
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: c.correos });
  return cuenta.id;
}
