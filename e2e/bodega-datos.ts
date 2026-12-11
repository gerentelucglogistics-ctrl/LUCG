import { randomUUID } from "node:crypto";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, tokenDePagina } from "./consola";
import { crearCuenta, escribir, hoyBogota, nuevaCorrida, type Corrida } from "./recepcion-datos";

// Datos sintéticos del e2e de clasificación, bloqueos e inventario (plan 02.5-14). Por API, con la sesión del e2e:
// una cuenta DIRECTO nueva sin conector (la de `recepcion-datos.ts`), una relación con un envío A de 2 bultos y un
// envío B de 1 bulto, ambos con código propio por bulto, y la recepción de los 3 bultos. B queda RECIBIDO_BODEGA sin
// zona: el e2e nunca lo clasifica. Nombres, teléfonos y direcciones de prueba; nada real.

/** Prefijo del nombre de las cuentas de este e2e: sirve para reconocer los restos de corridas anteriores. */
export const PREFIJO_CUENTA = "E2E Bodega ";
const MOTIVO_LIMPIEZA = "Limpieza del e2e";

export type CorridaBodega = Corrida & {
  /** Envío A: el bulto 1 se clasifica y se lee en el conteo; el bulto 2 queda no encontrado. */
  codigosA: [string, string];
  /** Envío B: un bulto que se retiene sin zona, se libera desde Retenidos y se lee en el conteo. */
  codigoB: string;
};

export type Preparado = {
  c: CorridaBodega;
  cuentaId: string;
  relacionId: string;
  envioA: string;
  envioB: string;
};

export function nuevaCorridaBodega(): CorridaBodega {
  const base = nuevaCorrida(false);
  const marca = base.prefijo.replace("E2E-REC-", "");
  const prefijo = `E2E-BOD-${marca}`;
  return {
    ...base,
    prefijo,
    nombreCuenta: `${PREFIJO_CUENTA}${marca}`,
    codigosA: [`${prefijo}-A-1`, `${prefijo}-A-2`],
    codigoB: `${prefijo}-B-1`,
  };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`). 2 envíos y 3 bultos, todos en Apartadó (una sola zona). */
function csvRelacion(c: CorridaBodega): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    `${c.prefijo}-A;2;"${c.codigosA.join(";")}";Destinatario Bodega A;3000000011;Calle 11 # 11-11;Apartadó;50000;0;`,
    `${c.prefijo}-B;1;${c.codigoB};Destinatario Bodega B;3000000012;Calle 12 # 12-12;Apartadó;20000;0;`,
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

/** Sube la relación por API (multipart, con `Idempotency-Key`); el error no lleva cuerpo ni token. */
async function subirRelacion(page: Page, c: CorridaBodega, cuentaId: string): Promise<string> {
  const r = await page.request.fetch(`${process.env.BASE_URL_API ?? ""}/api/v1/relaciones`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    multipart: {
      archivo: { name: `${c.prefijo}.csv`, mimeType: "text/csv", buffer: csvRelacion(c) },
      cuenta_id: cuentaId,
      fecha_anunciada: hoyBogota(),
    },
  });
  if (!r.ok()) throw new Error(`POST /api/v1/relaciones: HTTP ${r.status()}`);
  return ((await r.json()) as { id: string }).id;
}

/** Id del envío de un código de bulto (resolvedor de la API, sin ambigüedad: el código es único por corrida). */
async function envioDe(page: Page, codigo: string): Promise<string> {
  const r = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
    page,
    "GET",
    `/api/v1/envios/resolver?ref=${encodeURIComponent(codigo)}`,
  );
  expect(r.resultado).toBe("ENCONTRADO");
  return r.candidatos[0]!.envio_id;
}

/** Cuenta, relación y recepción de los 3 bultos por API. La página ya debe tener la sesión cargada (`/consola`). */
export async function prepararBodega(page: Page): Promise<Preparado> {
  const c = nuevaCorridaBodega();
  const cuentaId = await crearCuenta(page, c);
  const relacionId = await subirRelacion(page, c, cuentaId);

  // El worker procesa la relación por fila y la deja ABIERTA con sus envíos.
  await expect
    .poll(
      async () => {
        const r = await apiConSesion<{ estado: string; envios_creados: number }>(page, "GET", `/api/v1/relaciones/${relacionId}`);
        return `${r.estado}:${r.envios_creados}`;
      },
      { timeout: 60_000, intervals: [500, 1_000, 2_000] },
    )
    .toBe("ABIERTA:2");

  for (const codigo of [...c.codigosA, c.codigoB]) {
    const r = await escribir<{ resultado: string }>(page, "POST", `/api/v1/relaciones/${relacionId}/lecturas`, {
      codigo,
      hora_dispositivo: new Date().toISOString(),
    });
    expect(r.resultado).toBe("RECIBIDO");
  }

  return { c, cuentaId, relacionId, envioA: await envioDe(page, c.codigosA[0]), envioB: await envioDe(page, c.codigoB) };
}

type ConteoResumen = { id: string; estado: string; filtro_cuenta_id: string | null; cuenta: string | null };

/**
 * Anula (motivo «Limpieza del e2e», `inventario.cerrar`) los conteos ABIERTO filtrados por la cuenta de prueba o por la
 * cuenta de una corrida anterior de este e2e (nombre con `PREFIJO_CUENTA`): son restos de corridas que fallaron a
 * mitad y la apertura con los mismos filtros respondería 409 CONTEO_YA_ABIERTO. Nunca toca conteos de otras cuentas.
 * Devuelve cuántos anuló.
 */
export async function anularConteosAbiertos(page: Page, cuentaId: string): Promise<number> {
  const pagina = await apiConSesion<{ items: ConteoResumen[] }>(page, "GET", "/api/v1/inventario/conteos?estado=ABIERTO&limite=500");
  const restos = pagina.items.filter(
    (k) => k.estado === "ABIERTO" && (k.filtro_cuenta_id === cuentaId || (k.cuenta ?? "").startsWith(PREFIJO_CUENTA)),
  );
  for (const k of restos) {
    await escribir(page, "POST", `/api/v1/inventario/conteos/${k.id}/anulacion`, { motivo: MOTIVO_LIMPIEZA });
  }
  return restos.length;
}
