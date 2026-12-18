import type { Page } from "@playwright/test";
import { test } from "./bypass";
import { apiConSesion } from "./consola";
import type { RutaSinRed } from "./driver-sin-red-datos";
import { escribir, hoyBogota } from "./recepcion-datos";
import {
  asignarPorApi,
  crearHojaPorApi,
  credencialesRepartidor,
  fechaBogota,
  nuevaCorridaRutas,
  prepararRutas,
  type CorridaRutas,
  type Credenciales,
} from "./rutas-datos";

// Datos y ayudas de la compuerta de novedad sin red de 3.4 (R43, R44, D-01..D-03, D-08; plan 18). Todo por API con la
// sesión del administrador de e2e. Un repartidor por proyecto (Pitfall 8): _7 en Chromium y _8 en WebKit, distintos de
// los de 3.2 (_3, _4) y 3.3 (_5, _6), así las compuertas corren en paralelo sin revocarse el teléfono ni compartir hoja.
// Las reglas del contrato se fijan SOLO en una cuenta DIRECTO que crea la corrida, con prefijo E2E-NOV y su propio
// contrato vigente: nunca en la cuenta IMILE ni en cuentas compartidas (T-3.4-64). Ningún token ni correo se imprime.

/** Prefijo de las cuentas y códigos de la corrida de novedad. */
export const PREFIJO_NOVEDAD = "E2E-NOV";

/** Reglas del contrato de la cuenta de la corrida: la entrega posterior pide una foto y solo recibe el destinatario. */
const REGLAS_NOVEDAD = { evidencias_requeridas: ["foto"], receptores_permitidos: ["DESTINATARIO"] } as const;

function exigir(condicion: boolean, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

/** Repartidor de e2e de la compuerta de novedad: _8 en los proyectos de WebKit, _7 en los de Chromium. */
export function sufijoNovedad(): "_7" | "_8" {
  return test.info().project.name.includes("webkit") ? "_8" : "_7";
}

/** Credenciales del repartidor de novedad del proyecto; si faltan variables la prueba se salta con el motivo. */
export function credencialesNovedad(): Credenciales {
  const sufijo = sufijoNovedad();
  const cred = credencialesRepartidor(sufijo);
  const faltan =
    !cred ||
    !process.env.E2E_USER_ADMIN ||
    !process.env.E2E_PASS_ADMIN ||
    !process.env.E2E_SUPABASE_URL ||
    !process.env.E2E_SUPABASE_PUBLISHABLE_KEY ||
    !process.env.BASE_URL_API;
  test.skip(
    faltan,
    `faltan E2E_USER_REPARTIDOR${sufijo}/E2E_PASS_REPARTIDOR${sufijo}, E2E_USER_ADMIN/E2E_PASS_ADMIN, E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY o BASE_URL_API`,
  );
  return cred!;
}

/** Corrida E2E-NOV-<marca> con UN bulto: la cuenta se llama igual que el prefijo, así la guarda puede comprobarlo. */
function corridaNovedad(): CorridaRutas {
  const base = nuevaCorridaRutas();
  const marca = base.prefijo.replace("E2E-RUT-", "");
  const prefijo = `${PREFIJO_NOVEDAD}-${marca}`;
  return { ...base, prefijo, nombreCuenta: prefijo, codigos: [`${prefijo}-1`] };
}

type CuentaCreada = { id: string; nombre: string; tipo: string };

/**
 * Cuenta DIRECTO de la corrida SIN contrato; la guarda comprueba que es la recién creada (no la de IMILE, tipo DIRECTO,
 * nombre con el prefijo de la corrida) y solo entonces le publica su contrato vigente desde hoy.
 */
async function crearCuentaNovedad(page: Page, c: CorridaRutas): Promise<string> {
  const cuenta = await escribir<CuentaCreada>(page, "POST", "/api/v1/cuentas", { tipo: "DIRECTO", nombre: c.nombreCuenta });
  exigir(cuenta.id !== process.env.E2E_CUENTA_IMILE, "las reglas del contrato nunca se fijan en la cuenta IMILE");
  exigir(cuenta.tipo === "DIRECTO", "la cuenta de la corrida de novedad debe ser DIRECTO");
  exigir(cuenta.nombre.startsWith(`${PREFIJO_NOVEDAD}-`) && cuenta.nombre === c.prefijo, "la cuenta no es la de esta corrida (E2E-NOV)");
  await escribir(page, "POST", `/api/v1/cuentas/${cuenta.id}/contratos`, {
    vigente_desde: hoyBogota(),
    // Subcontratista con el operador sintético de los demás e2e (ver crearCuenta en recepcion-datos.ts, D-21).
    modalidad_legal: "SUBCONTRATISTA",
    operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    reglas: REGLAS_NOVEDAD,
  });
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: c.correos });
  return cuenta.id;
}

/**
 * Prepara la novedad de una corrida: la cuenta E2E-NOV con su contrato, el envío de 1 bulto clasificado, la ficha y un
 * vehículo del repartidor del proyecto, la hoja de HOY (obtener-o-crear, D-05) y el bulto asignado. Se llama ANTES de
 * `entrarConRuta`: el teléfono baja la ruta al ingresar. La recepción y la salida van después, en la prueba.
 */
export async function prepararNovedadSinRed(admin: Page, cred: Credenciales): Promise<RutaSinRed> {
  const c = corridaNovedad();
  const d = await prepararRutas(admin, [cred], [`E2E Novedad ${sufijoNovedad().slice(1)}`], {
    corrida: c,
    crearCuenta: crearCuentaNovedad,
  });
  const r = d.repartidores[0]!;
  const hojaId = await crearHojaPorApi(admin, { repartidorId: r.repartidorId, fecha: fechaBogota(0), vehiculoId: r.vehiculoId });
  for (const bultoId of d.bultos) await asignarPorApi(admin, hojaId, bultoId);
  test.info().annotations.push({ type: "envio", description: d.envioId }, { type: "hoja", description: hojaId });
  return { ...d, hojaId, repartidorId: r.repartidorId, asignados: [...c.codigos] };
}

export type PruebaNovedad = {
  novedad_id: string;
  bultos: string[];
  causa: string;
  nota: string | null;
  precision_m: number | null;
  evidencias: { id: string; clase: string; subida: boolean }[];
  evidencias_pendientes: number;
};

/** Pruebas de las novedades del envío (causa, fotos y cuántas faltan por subir), por la API. */
export const novedadesDelEnvio = (admin: Page, envioId: string) =>
  apiConSesion<PruebaNovedad[]>(admin, "GET", `/api/v1/envios/${envioId}/novedades`);

/** Estado de cada bulto del envío derivado por la API. */
export const estadosDeBultos = async (admin: Page, envioId: string) =>
  (await apiConSesion<{ bultos: { id: string; estado: string }[] }>(admin, "GET", `/api/v1/envios/${envioId}`)).bultos.map(
    (b) => b.estado,
  );

/** Ítems de la cola del teléfono (IndexedDB `lucg-driver`, tabla `eventos_pendientes`) de un tipo, sin importar su estado. */
export const itemsEnCola = (page: Page, tipo: string) =>
  page.evaluate(
    (t) =>
      new Promise<number>((ok, mal) => {
        const pedido = indexedDB.open("lucg-driver");
        pedido.onerror = () => mal(pedido.error);
        pedido.onsuccess = () => {
          const todas = pedido.result.transaction("eventos_pendientes").objectStore("eventos_pendientes").getAll();
          todas.onsuccess = () => {
            pedido.result.close();
            ok((todas.result as { tipo: string }[]).filter((i) => i.tipo === t).length);
          };
          todas.onerror = () => mal(todas.error);
        };
      }),
    tipo,
  );
