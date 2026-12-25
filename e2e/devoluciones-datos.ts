import { randomUUID } from "node:crypto";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, tokenDePagina } from "./consola";
import { crearCuenta, escribir, hoyBogota, nuevaCorrida, type Corrida } from "./recepcion-datos";

// Datos sintéticos del e2e de devoluciones (plan 04.1-20). Por API, con la sesión del e2e: una cuenta DIRECTO nueva por
// corrida y SIN correos (la notificación del lote debe quedar FALLIDA y no salir a nadie), con 20 envíos de un bulto
// recibidos en bodega. El primero queda además clasificado (DISPONIBLE_ASIGNACION), para probar que un envío por
// devolver no se asigna a una hoja. Nombres, teléfonos y direcciones de prueba; nada real.

export const TOTAL_ENVIOS = 20;

export type CorridaDevoluciones = Corrida & {
  /** Un código de bulto por envío, único por corrida. */
  codigos: string[];
};

export type EnvioPreparado = { envioId: string; bultoId: string; guia: string; codigo: string };

export type Devoluciones = { c: CorridaDevoluciones; cuentaId: string; envios: EnvioPreparado[] };

export function nuevaCorridaDevoluciones(): CorridaDevoluciones {
  const base = nuevaCorrida(false);
  const marca = base.prefijo.replace("E2E-REC-", "");
  const prefijo = `E2E-DEV-${marca}`;
  return {
    ...base,
    prefijo,
    nombreCuenta: `E2E Devolución ${marca}`,
    correos: [],
    codigos: Array.from({ length: TOTAL_ENVIOS }, (_, i) => `${prefijo}-${String(i + 1).padStart(2, "0")}`),
  };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`): 20 envíos de un bulto, todos en Apartadó. */
function csvRelacion(c: CorridaDevoluciones): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...c.codigos.map((codigo, i) => {
      const n = String(i + 1).padStart(2, "0");
      return `${codigo};1;${codigo};Destinatario Devolución ${n};30000001${n};Calle ${n} # 1-${n};Apartadó;10000;0;`;
    }),
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

/** Sube la relación por API (multipart, con `Idempotency-Key`); el error no lleva cuerpo ni token. */
async function subirRelacion(page: Page, c: CorridaDevoluciones, cuentaId: string): Promise<string> {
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

async function envioDe(page: Page, codigo: string): Promise<EnvioPreparado> {
  const r = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
    page,
    "GET",
    `/api/v1/envios/resolver?ref=${encodeURIComponent(codigo)}`,
  );
  expect(r.resultado).toBe("ENCONTRADO");
  const envioId = r.candidatos[0]!.envio_id;
  const envio = await apiConSesion<{ guia_lucg: string; bultos: { id: string }[] }>(page, "GET", `/api/v1/envios/${envioId}`);
  return { envioId, bultoId: envio.bultos[0]!.id, guia: envio.guia_lucg, codigo };
}

/** Cuenta, relación, recepción de los 20 bultos y clasificación del primero. La página ya debe tener la sesión. */
export async function prepararDevoluciones(page: Page): Promise<Devoluciones> {
  const c = nuevaCorridaDevoluciones();
  const cuentaId = await crearCuenta(page, c);
  const relacionId = await subirRelacion(page, c, cuentaId);

  // El worker procesa la relación y la deja ABIERTA con sus envíos.
  await expect
    .poll(
      async () => {
        const r = await apiConSesion<{ estado: string; envios_creados: number }>(page, "GET", `/api/v1/relaciones/${relacionId}`);
        return `${r.estado}:${r.envios_creados}`;
      },
      { timeout: 90_000, intervals: [500, 1_000, 2_000] },
    )
    .toBe(`ABIERTA:${TOTAL_ENVIOS}`);

  const envios: EnvioPreparado[] = [];
  for (const codigo of c.codigos) {
    const r = await escribir<{ resultado: string }>(page, "POST", `/api/v1/relaciones/${relacionId}/lecturas`, {
      codigo,
      hora_dispositivo: new Date().toISOString(),
    });
    expect(r.resultado).toBe("RECIBIDO");
    envios.push(await envioDe(page, codigo));
  }

  const primero = envios[0]!;
  const zona = await apiConSesion<{ zona_propuesta: { id: string } | null }>(
    page,
    "GET",
    `/api/v1/bodega/envios/${primero.envioId}/zona`,
  );
  expect(zona.zona_propuesta, "el municipio de prueba debe tener una sola zona activa").not.toBeNull();
  await escribir(page, "POST", "/api/v1/bodega/clasificaciones", {
    bulto_id: primero.bultoId,
    zona_id: zona.zona_propuesta!.id,
    hora_dispositivo: new Date().toISOString(),
  });

  return { c, cuentaId, envios };
}

/** Un PDF mínimo y válido, generado en memoria: hace de acta firmada. */
export function actaFirmadaPdf(): { name: string; mimeType: string; buffer: Buffer } {
  const objetos = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
  ];
  let cuerpo = "%PDF-1.4\n";
  const posiciones = objetos.map((objeto, i) => {
    const posicion = cuerpo.length;
    cuerpo += `${i + 1} 0 obj\n${objeto}\nendobj\n`;
    return posicion;
  });
  const xref = cuerpo.length;
  cuerpo += `xref\n0 ${objetos.length + 1}\n0000000000 65535 f \n`;
  cuerpo += posiciones.map((p) => `${String(p).padStart(10, "0")} 00000 n \n`).join("");
  cuerpo += `trailer\n<< /Size ${objetos.length + 1} /Root 1 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  return { name: "acta-firmada-e2e.pdf", mimeType: "application/pdf", buffer: Buffer.from(cuerpo, "latin1") };
}
