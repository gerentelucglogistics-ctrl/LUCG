import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion } from "./consola";
import { escribir, hoyBogota } from "./recepcion-datos";
import { nuevaCorridaRutas, subirRelacion, type CorridaRutas } from "./rutas-datos";

// Datos sintéticos del e2e del reporte diario y los facturables (plan 04.2-21). Por API, con la sesión del e2e: una cuenta
// DIRECTO nueva por corrida, con el reporte diario encendido desde hoy y 3 envíos de un bulto recibidos en bodega. El único
// destinatario es la dirección de prueba del proveedor, que acepta el correo y no lo entrega a nadie (T-4.2-52), y cada
// cuenta se apaga desde mañana, así recibe como máximo un reporte (T-4.2-53). El prefijo «E2E Reporte » es el que
// `reportes.cli encendidas` reconoce como de prueba.

const CORREO_PRUEBA_PROVEEDOR = "delivered@resend.dev";

/** Un código de bulto por envío en `prepararReporte`. */
export const TOTAL_ENVIOS = 3;

// Subcontratista con el operador sintético de los demás e2e: el servicio propio exige la habilitación postal de LUCG.
const MODALIDAD = {
  modalidad_legal: "SUBCONTRATISTA",
  operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
};

export type Reporte = {
  cuentaId: string;
  nombreCuenta: string;
  guias: string[];
  /** Día de Bogotá (AAAA-MM-DD), tomado una sola vez al inicio: es el que cubre el reporte. */
  dia: string;
};

export function diaSiguiente(dia: string): string {
  const d = new Date(`${dia}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + 1);
  return d.toISOString().slice(0, 10);
}

/** Cuentas creadas por la prueba en curso que aún pueden quedar enviando: las apaga `apagarPendientes`. */
const porApagar = new Set<string>();

/**
 * Contrato nuevo desde mañana (la fecha de Bogotá de este momento, no la del inicio de la prueba) con el reporte apagado
 * (D-19). Si el contrato abierto ya lo tiene apagado no crea otro: sirve para reintentar.
 */
export async function apagarDesdeManana(page: Page, cuentaId: string): Promise<void> {
  const ruta = `/api/v1/cuentas/${cuentaId}/contratos`;
  const contratos = await apiConSesion<{ vigente_hasta: string | null; formato_reporte: { envio_diario?: boolean } }[]>(
    page,
    "GET",
    ruta,
  );
  if (contratos.find((c) => c.vigente_hasta === null)?.formato_reporte.envio_diario !== false) {
    await escribir(page, "POST", ruta, {
      ...MODALIDAD,
      vigente_desde: diaSiguiente(hoyBogota()),
      formato_reporte: { envio_diario: false },
    });
  }
  porApagar.delete(cuentaId);
}

/** Para `afterEach`: ninguna cuenta de la prueba queda enviando (T-4.2-53). Si alguna no se pudo apagar, lanza. */
export async function apagarPendientes(page: Page): Promise<void> {
  let fallo: unknown;
  for (const cuentaId of [...porApagar]) {
    for (let intento = 1; porApagar.has(cuentaId); intento++) {
      try {
        // La prueba pudo dejar la página en otra parte: la sesión se lee de la consola.
        await page.goto("/consola");
        await apagarDesdeManana(page, cuentaId);
      } catch (error) {
        if (intento < 3) await new Promise((r) => setTimeout(r, 2_000 * intento));
        else {
          fallo = error;
          porApagar.delete(cuentaId);
          console.error(`la cuenta de prueba ${cuentaId} quedó con el reporte encendido`);
        }
      }
    }
  }
  if (fallo) throw fallo;
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`): un envío de un bulto por código, en Apartadó. */
function csvRelacion(c: CorridaRutas): Buffer {
  const filas = [
    "referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones",
    ...c.codigos.map((codigo, i) => {
      const n = i + 1;
      return `${codigo};1;${codigo};Destinatario Reporte ${n};300000003${n};Calle ${n} # 3-${n};Apartadó;10000;0;`;
    }),
  ];
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

/** Relación, recepción de los bultos en bodega y las guías que les tocaron. */
async function recibirEnvios(page: Page, c: CorridaRutas, cuentaId: string): Promise<string[]> {
  const relacionId = await subirRelacion(page, c, cuentaId, csvRelacion(c));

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

  const guias: string[] = [];
  for (const codigo of c.codigos) {
    const lectura = await escribir<{ resultado: string }>(page, "POST", `/api/v1/relaciones/${relacionId}/lecturas`, {
      codigo,
      hora_dispositivo: new Date().toISOString(),
    });
    expect(lectura.resultado).toBe("RECIBIDO");
    const r = await apiConSesion<{ candidatos: { envio_id: string }[] }>(
      page,
      "GET",
      `/api/v1/envios/resolver?ref=${encodeURIComponent(codigo)}`,
    );
    const envio = await apiConSesion<{ guia_lucg: string }>(page, "GET", `/api/v1/envios/${r.candidatos[0]!.envio_id}`);
    guias.push(envio.guia_lucg);
  }
  return guias;
}

/**
 * Cuenta con el reporte encendido y sus envíos recibidos hoy. La página ya debe tener la sesión. La cuenta queda anotada
 * para `apagarPendientes` apenas se crea.
 */
export async function prepararReporte(page: Page): Promise<Reporte> {
  const dia = hoyBogota();
  const base = nuevaCorridaRutas();
  const marca = base.prefijo.replace("E2E-RUT-", "");
  const prefijo = `E2E-RPT-${marca}`;
  const c: CorridaRutas = {
    ...base,
    prefijo,
    nombreCuenta: `E2E Reporte ${marca}`,
    codigos: [`${prefijo}-1`, `${prefijo}-2`, `${prefijo}-3`],
  };
  const { id: cuentaId } = await escribir<{ id: string }>(page, "POST", "/api/v1/cuentas", {
    tipo: "DIRECTO",
    nombre: c.nombreCuenta,
    contrato_inicial: { ...MODALIDAD, vigente_desde: dia, formato_reporte: { envio_diario: true } },
  });
  porApagar.add(cuentaId);
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuentaId}`, { correos_notificacion: [CORREO_PRUEBA_PROVEEDOR] });
  const guias = await recibirEnvios(page, c, cuentaId);
  return { cuentaId, nombreCuenta: c.nombreCuenta, guias, dia };
}
