import type { Page } from "@playwright/test";
import { expect, test } from "./bypass";
import { repartidorLibre, type RepartidorCierre } from "./cierre-ruta-datos";
import { apiConSesion } from "./consola";
import type { RutaSinRed } from "./driver-sin-red-datos";
import { escribir, hoyBogota } from "./recepcion-datos";
import {
  asignarPorApi,
  crearHojaPorApi,
  fechaBogota,
  nuevaCorridaRutas,
  prepararRutas,
  type CorridaRutas,
  type SufijoRepartidor,
} from "./rutas-datos";

// Datos y ayudas de la compuerta del conflicto sin red de 3.5 (R43, D-02, D-09, D-10; plan 15). Todo por API con la
// sesión del administrador de e2e. Cada corrida CIERRA la hoja de hoy del repartidor (FALTANTE y regreso), y la hoja es
// una por repartidor y día (Pitfall 9): por eso el conflicto tiene su propio grupo _12, _13 y _14 y usa el primero con
// credenciales y sin hoja CERRADA hoy (regla de WR-09). Chromium lo recorre en orden y WebKit al revés, así los dos
// proyectos locales que corren en paralelo no toman el mismo repartidor ni se revocan el teléfono. Las reglas del
// contrato (foto y firma, solo el destinatario) se fijan SOLO en una cuenta DIRECTO que crea la corrida, con prefijo
// E2E-CONF: nunca en la cuenta IMILE ni en cuentas compartidas (T-3.5-52). Ningún token ni correo se imprime.

/** Prefijo de las cuentas y códigos de la corrida del conflicto. */
export const PREFIJO_CONFLICTO = "E2E-CONF";

/** Grupo del conflicto (Pitfall 9): cada corrida cierra la hoja de hoy de uno. */
const GRUPO: readonly SufijoRepartidor[] = ["_12", "_13", "_14"];

/** Reglas del contrato de la cuenta de la corrida: la entrega pide foto y firma y solo recibe el destinatario. */
const REGLAS_CONFLICTO = { evidencias_requeridas: ["foto", "firma"], receptores_permitidos: ["DESTINATARIO"] } as const;

/** Kilometraje del regreso (la salida de la prueba no lleva km, así que cualquiera vale). */
const KM_REGRESO = 1_234;

function exigir(condicion: boolean, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

/**
 * Variables de la API y del administrador: sin ellas la prueba se salta en local y falla en `dev-*` (WR-09). Va antes
 * de abrir la sesión del administrador.
 */
export function variablesDelConflicto(): void {
  const faltan =
    !process.env.E2E_USER_ADMIN ||
    !process.env.E2E_PASS_ADMIN ||
    !process.env.E2E_SUPABASE_URL ||
    !process.env.E2E_SUPABASE_PUBLISHABLE_KEY ||
    !process.env.BASE_URL_API;
  const motivo = "faltan E2E_USER_ADMIN/E2E_PASS_ADMIN, E2E_SUPABASE_URL/E2E_SUPABASE_PUBLISHABLE_KEY o BASE_URL_API";
  if (test.info().project.name.startsWith("dev")) expect(faltan, motivo).toBe(false);
  test.skip(faltan, motivo);
}

/**
 * El repartidor libre del grupo del conflicto. Sin repartidor libre (credenciales que faltan o los tres ya cerraron
 * hoy): en `dev-*` falla con ese motivo, en local se omite con el mismo motivo (WR-09: en dev la compuerta nunca queda
 * en verde sin correr).
 */
export async function repartidorDelConflicto(admin: Page): Promise<RepartidorCierre> {
  const proyecto = test.info().project.name;
  const grupo = proyecto.includes("webkit") ? [...GRUPO].reverse() : GRUPO;
  const eleccion = await repartidorLibre(admin, grupo, "del conflicto");
  if (proyecto.startsWith("dev")) expect(eleccion.repartidor, eleccion.motivo).toBeTruthy();
  test.skip(!eleccion.repartidor, eleccion.motivo ?? "");
  return eleccion.repartidor!;
}

/** Corrida E2E-CONF-<marca> con UN bulto: la cuenta se llama igual que el prefijo, así la guarda puede comprobarlo. */
function corridaConflicto(): CorridaRutas {
  const base = nuevaCorridaRutas();
  const marca = base.prefijo.replace("E2E-RUT-", "");
  const prefijo = `${PREFIJO_CONFLICTO}-${marca}`;
  return { ...base, prefijo, nombreCuenta: prefijo, codigos: [`${prefijo}-1`] };
}

type CuentaCreada = { id: string; nombre: string; tipo: string };

/**
 * Cuenta DIRECTO de la corrida SIN contrato; la guarda comprueba que es la recién creada (no la de IMILE, tipo DIRECTO,
 * nombre con el prefijo de la corrida) y solo entonces le publica su contrato vigente desde hoy.
 */
async function crearCuentaConflicto(page: Page, c: CorridaRutas): Promise<string> {
  const cuenta = await escribir<CuentaCreada>(page, "POST", "/api/v1/cuentas", { tipo: "DIRECTO", nombre: c.nombreCuenta });
  exigir(cuenta.id !== process.env.E2E_CUENTA_IMILE, "las reglas del contrato nunca se fijan en la cuenta IMILE");
  exigir(cuenta.tipo === "DIRECTO", "la cuenta de la corrida del conflicto debe ser DIRECTO");
  exigir(cuenta.nombre.startsWith(`${PREFIJO_CONFLICTO}-`) && cuenta.nombre === c.prefijo, "la cuenta no es la de esta corrida (E2E-CONF)");
  await escribir(page, "POST", `/api/v1/cuentas/${cuenta.id}/contratos`, {
    vigente_desde: hoyBogota(),
    // Subcontratista con el operador sintético de los demás e2e (ver crearCuenta en recepcion-datos.ts, D-21).
    modalidad_legal: "SUBCONTRATISTA",
    operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    reglas: REGLAS_CONFLICTO,
  });
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: c.correos });
  return cuenta.id;
}

/**
 * Prepara el conflicto de una corrida: la cuenta E2E-CONF con su contrato, el envío de 1 bulto clasificado, la ficha y
 * un vehículo del repartidor, la hoja de HOY (obtener-o-crear, D-05) y el bulto asignado. Se llama ANTES de
 * `entrarConRuta`: el teléfono baja la ruta al ingresar. La recepción, la salida y el inicio van en la prueba.
 */
export async function prepararConflicto(admin: Page, r: RepartidorCierre): Promise<RutaSinRed> {
  const c = corridaConflicto();
  const d = await prepararRutas(admin, [r.cred], [`E2E Conflicto ${r.sufijo.slice(1)}`], {
    corrida: c,
    crearCuenta: crearCuentaConflicto,
  });
  const rep = d.repartidores[0]!;
  const hojaId = await crearHojaPorApi(admin, { repartidorId: rep.repartidorId, fecha: fechaBogota(0), vehiculoId: rep.vehiculoId });
  for (const bultoId of d.bultos) await asignarPorApi(admin, hojaId, bultoId);
  test.info().annotations.push(
    { type: "repartidor", description: r.sufijo },
    { type: "envio", description: d.envioId },
    { type: "hoja", description: hojaId },
  );
  return { ...d, hojaId, repartidorId: rep.repartidorId, asignados: [...c.codigos] };
}

type CierreApi = { sin_resolver: { bulto_id: string }[] };

/**
 * El coordinador cierra la hoja por la API mientras el teléfono sigue sin red: confirma FALTANTE del bulto de la prueba
 * (y de cualquier resto sin resolver de una corrida anterior de hoy que falló a medias) y registra el regreso con km.
 * La hoja queda CERRADA: lo que el teléfono suba después se rechaza HOJA_CERRADA.
 */
export async function cerrarConFaltante(admin: Page, hojaId: string, bultoId: string): Promise<void> {
  await escribir(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/faltantes`, {
    bulto_id: bultoId,
    observacion: "E2E conflicto: el bulto no volvió con el repartidor.",
  });
  const cierre = await apiConSesion<CierreApi>(admin, "GET", `/api/v1/hojas-ruta/${hojaId}/cierre`);
  for (const b of cierre.sin_resolver) {
    await escribir(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/faltantes`, {
      bulto_id: b.bulto_id,
      observacion: "Corrida e2e anterior sin terminar.",
    });
  }
  await escribir(admin, "POST", `/api/v1/hojas-ruta/${hojaId}/regreso`, { km: KM_REGRESO, hora_dispositivo: new Date().toISOString() });
  const hoja = await apiConSesion<{ estado: string }>(admin, "GET", `/api/v1/hojas-ruta/${hojaId}`);
  expect(hoja.estado, "la hoja queda CERRADA").toBe("CERRADA");
}

export type Conflicto = {
  id: string;
  tipo: string;
  motivo: string;
  envio_id: string;
  veces: number;
  estado: "ABIERTO" | "APLICADO" | "DESCARTADO";
  acciones_permitidas: string[];
};

export type ConflictoDetalle = Conflicto & {
  evidencias: { id: string; clase: string; subida: boolean }[];
  evidencias_pendientes: number;
};

const ESTADOS = ["ABIERTO", "APLICADO", "DESCARTADO"] as const;

/** Todos los conflictos del envío, en cualquier estado (la API filtra por un estado; ABIERTO por defecto). */
export async function conflictoDelEnvio(admin: Page, envioId: string): Promise<Conflicto[]> {
  const listas = await Promise.all(
    ESTADOS.map((estado) => apiConSesion<Conflicto[]>(admin, "GET", `/api/v1/conflictos?envio_id=${envioId}&estado=${estado}`)),
  );
  return listas.flat();
}

/** Detalle de un conflicto (fotos firmadas y cuántas faltan por subir). */
export const detalleConflicto = (admin: Page, conflictoId: string) =>
  apiConSesion<ConflictoDetalle>(admin, "GET", `/api/v1/conflictos/${conflictoId}`);
