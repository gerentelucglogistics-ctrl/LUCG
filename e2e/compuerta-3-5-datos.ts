import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import type { Page } from "@playwright/test";
import { expect } from "./bypass";
import { apiConSesion, tokenDePagina } from "./consola";
import { fueraDelRepo } from "./fuera-del-repo";
import { escribir, hoyBogota } from "./recepcion-datos";
import {
  asegurarFicha,
  asignarPorApi,
  crearHojaPorApi,
  crearVehiculo,
  fechaBogota,
  nuevaCorridaRutas,
  subirRelacion,
  type CorridaRutas,
  type Credenciales,
} from "./rutas-datos";

// Datos de la compuerta H3 de la fase 3.5 (D-11..D-14; plan 16) contra dev, con el coordinador del simulacro y los
// repartidores PROPIOS del simulacro (A = Android, B = iPhone; llavero lucg-dev-simulacro-repartidor-a/-b). Todo por la
// API con la sesión del coordinador: una cuenta de simulacro SIN conector (DIRECTO) con su contrato (recaudo en efectivo
// permitido, foto y firma), y por repartidor una hoja de HOY con vehículo apto y 4 envíos en Urabá (D-12):
//   E1 Apartadó  1 bulto              entrega completa con firma
//   E2 Carepa    2 bultos             entrega parcial (uno vuelve a bodega)
//   E3 Chigorodó 1 bulto con recaudo  novedad con foto, fecha acordada y segunda visita con recaudo
//   E4 Turbo     1 bulto con recaudo  la entrega sin señal que choca con la hoja CERRADA (conflicto)
// Direcciones reales de esos municipios con destinatarios y teléfonos ficticios (T-3.5-55). El estado de la corrida va en
// `<salida>/corrida.json` (fuera del repo, 600): ids, guías, códigos sintéticos y conteos; nunca nombres reales, correos,
// claves ni coordenadas (T-3.5-54).

/** Prefijo de la cuenta y de los códigos de la corrida. */
export const PREFIJO_H3 = "SIM-H3";
export const ARCHIVO_CORRIDA = "corrida.json";
/** Recaudo en efectivo de E3 y E4 (pesos enteros). */
export const RECAUDO_H3 = 25_000;
/** Kilometraje del regreso del vehículo en `cerrar`. */
export const KM_REGRESO_H3 = 1_200;

export type Telefono = "A" | "B";
export const TELEFONOS: readonly Telefono[] = ["A", "B"];
/** Qué teléfono lleva cada repartidor del simulacro (D-13). */
export const SISTEMA: Record<Telefono, string> = { A: "Android", B: "iPhone" };
export const NOMBRES_FICHA: Record<Telefono, string> = { A: "Simulacro Repartidor A", B: "Simulacro Repartidor B" };

export type ClaveEnvio = "E1" | "E2" | "E3" | "E4";
export const ENVIOS: readonly ClaveEnvio[] = ["E1", "E2", "E3", "E4"];

/** Guion de cada envío (D-12): municipio, dirección real, bultos y recaudo. */
const GUION: Record<ClaveEnvio, { municipio: string; direccion: string; bultos: number; recaudo: number }> = {
  E1: { municipio: "Apartadó", direccion: "Carrera 100 # 103-31, Centro", bultos: 1, recaudo: 0 },
  E2: { municipio: "Carepa", direccion: "Carrera 77 # 75-56, Centro", bultos: 2, recaudo: 0 },
  E3: { municipio: "Chigorodó", direccion: "Carrera 100 # 97-50, Centro", bultos: 1, recaudo: RECAUDO_H3 },
  E4: { municipio: "Turbo", direccion: "Calle 101 # 12-20, Centro", bultos: 1, recaudo: RECAUDO_H3 },
};

/** Contrato de la cuenta del simulacro: 3 intentos (E3 tiene novedad y segunda visita), recaudo, foto y firma. */
const REGLAS_H3 = {
  intentos_max: 3,
  recaudo_permitido: true,
  evidencias_requeridas: ["foto", "firma"],
  receptores_permitidos: ["DESTINATARIO"],
} as const;

export function exigir(condicion: unknown, mensaje: string): asserts condicion {
  if (!condicion) throw new Error(mensaje);
}

// --- estado de la corrida ------------------------------------------------------------------------------------

export type BultoH3 = { id: string; codigo: string };
export type EnvioH3 = { envio_id: string; guia: string; bultos: BultoH3[]; recaudo: number };
export type GpsTelefono = { eventos: number; con_gps: number; cumplen: number; mayor_desfase_s: number | null };
export type TelefonoH3 = {
  sistema: string;
  usuario_id: string;
  repartidor_id: string;
  vehiculo_id: string;
  hoja_id: string;
  hoja_numero: number;
  envios: Record<ClaveEnvio, EnvioH3>;
  gps?: GpsTelefono;
};

export type Corrida = {
  fecha: string;
  cuenta_id: string;
  prefijo: string;
  coordinador_id: string;
  telefonos: Record<Telefono, TelefonoH3>;
  pasos: string[];
};

/** Carpeta de salida privada: existe y está fuera del repo (ids y códigos nunca se versionan). */
export function salida(): string {
  const carpeta = process.env.SIMULACRO_SALIDA?.trim();
  exigir(carpeta, "falta SIMULACRO_SALIDA");
  exigir(fueraDelRepo(carpeta), "SIMULACRO_SALIDA debe estar fuera del repo");
  fs.mkdirSync(carpeta, { recursive: true, mode: 0o700 });
  return carpeta;
}

export const escribirPrivado = (carpeta: string, nombre: string, contenido: string | Buffer) =>
  fs.writeFileSync(path.join(carpeta, nombre), contenido, { mode: 0o600 });

export function leerCorrida(carpeta: string): Corrida {
  const ruta = path.join(carpeta, ARCHIVO_CORRIDA);
  exigir(fs.existsSync(ruta), `falta ${ARCHIVO_CORRIDA} en la salida (¿corrió preparar?)`);
  return JSON.parse(fs.readFileSync(ruta, "utf8")) as Corrida;
}

export const guardarCorrida = (carpeta: string, c: Corrida) =>
  escribirPrivado(carpeta, ARCHIVO_CORRIDA, JSON.stringify(c, null, 2) + "\n");

/** Marca el paso como hecho con una línea sin datos personales. */
export function anotar(carpeta: string, c: Corrida, linea: string): Corrida {
  const nueva = { ...c, pasos: [...c.pasos, `${new Date().toISOString()} ${linea}`] };
  guardarCorrida(carpeta, nueva);
  return nueva;
}

/** ¿Ya se hizo el paso? (cada paso del agente se apoya en el anterior). */
export const hecho = (c: Corrida, paso: string) => c.pasos.some((p) => p.includes(` ${paso}: OK`));

/** La hoja es de HOY: si el día cambió en Bogotá, la compuerta se repite desde preparar con otra salida. */
export function mismoDia(c: Corrida) {
  exigir(c.fecha === hoyBogota(), `la corrida es del ${c.fecha}: en otro día se repite desde preparar con otra salida`);
}

/** Todos los bultos de un teléfono, con su envío. */
export const bultosDe = (t: TelefonoH3) =>
  ENVIOS.flatMap((k) => t.envios[k].bultos.map((b) => ({ ...b, clave: k, envio_id: t.envios[k].envio_id })));

// --- siembra -------------------------------------------------------------------------------------------------

/** Corrida SIM-H3-<marca>: la cuenta se llama igual que el prefijo, así la guarda puede comprobarlo. */
function corridaH3(): CorridaRutas & { codigosDe: Record<Telefono, Record<ClaveEnvio, string[]>> } {
  const base = nuevaCorridaRutas();
  const marca = base.prefijo.replace("E2E-RUT-", "");
  const prefijo = `${PREFIJO_H3}-${marca}`;
  const codigosDe = Object.fromEntries(
    TELEFONOS.map((t) => [
      t,
      Object.fromEntries(
        ENVIOS.map((k) => [k, Array.from({ length: GUION[k].bultos }, (_, i) => `${prefijo}-${t}${k.slice(1)}-${i + 1}`)]),
      ),
    ]),
  ) as Record<Telefono, Record<ClaveEnvio, string[]>>;
  const codigos = TELEFONOS.flatMap((t) => ENVIOS.flatMap((k) => codigosDe[t][k])) as [string, ...string[]];
  return { ...base, prefijo, nombreCuenta: prefijo, codigos, codigosDe };
}

/** Relación .csv como la guarda Excel es-CO (BOM, `;`): 8 envíos (4 por teléfono) con destinatarios ficticios. */
function csvH3(c: ReturnType<typeof corridaH3>): Buffer {
  const filas = ["referencia;bultos;codigos_bulto;destinatario;telefono;direccion;municipio;valor_declarado;recaudo;observaciones"];
  for (const [i, t] of TELEFONOS.entries()) {
    for (const [j, k] of ENVIOS.entries()) {
      const g = GUION[k];
      const codigos = c.codigosDe[t][k];
      const lista = codigos.length > 1 ? `"${codigos.join(";")}"` : codigos[0];
      filas.push(
        `${c.prefijo}-${t}${k};${g.bultos};${lista};Destinatario Simulacro ${t}${k.slice(1)};30000005${i}${j};${g.direccion};${g.municipio};30000;${g.recaudo};Simulacro H3`,
      );
    }
  }
  return Buffer.from(`﻿${filas.join("\r\n")}\r\n`, "utf8");
}

type CuentaCreada = { id: string; nombre: string; tipo: string };

/**
 * Cuenta DIRECTO (sin conector) del simulacro; la guarda comprueba que es la recién creada (no la de IMILE, DIRECTO,
 * nombre = prefijo) y solo entonces le publica su contrato vigente desde hoy con las reglas de H3.
 */
async function crearCuentaH3(page: Page, c: CorridaRutas): Promise<string> {
  const cuenta = await escribir<CuentaCreada>(page, "POST", "/api/v1/cuentas", { tipo: "DIRECTO", nombre: c.nombreCuenta });
  exigir(cuenta.id !== process.env.E2E_CUENTA_IMILE, "las reglas del contrato nunca se fijan en la cuenta IMILE");
  exigir(cuenta.tipo === "DIRECTO", "la cuenta del simulacro debe ser DIRECTO (sin conector)");
  exigir(cuenta.nombre.startsWith(`${PREFIJO_H3}-`) && cuenta.nombre === c.prefijo, "la cuenta no es la de esta corrida (SIM-H3)");
  await escribir(page, "POST", `/api/v1/cuentas/${cuenta.id}/contratos`, {
    vigente_desde: hoyBogota(),
    // Subcontratista con el operador sintético de los demás simulacros (D-21 de 2.3).
    modalidad_legal: "SUBCONTRATISTA",
    operador_responsable: { razon_social: "E2E Operador", nit: "900000000-1" },
    reglas: REGLAS_H3,
  });
  await escribir(page, "PATCH", `/api/v1/cuentas/${cuenta.id}`, { correos_notificacion: c.correos });
  return cuenta.id;
}

type Zona = { id: string; municipio_codigo: string };
type EnvioApi = { guia_lucg: string; municipio_codigo: string | null; bultos: { id: string; codigo: string }[] };

/** Zona propuesta del envío o, si el municipio no la propone, la primera zona activa de su municipio. */
async function zonaDe(page: Page, envioId: string, municipio: string | null, zonas: Zona[]): Promise<string> {
  const z = await apiConSesion<{ zona_propuesta: { id: string } | null }>(page, "GET", `/api/v1/bodega/envios/${envioId}/zona`);
  const id = z.zona_propuesta?.id ?? zonas.find((x) => x.municipio_codigo === municipio)?.id;
  exigir(id, "el municipio del envío no tiene zona activa en dev");
  return id;
}

/** Relación, recepción en bodega y clasificación de los 10 bultos; devuelve los envíos por teléfono. */
async function prepararEnvios(page: Page, c: ReturnType<typeof corridaH3>, cuentaId: string) {
  const relacionId = await subirRelacion(page, c, cuentaId, csvH3(c));
  await expect
    .poll(
      async () => {
        const r = await apiConSesion<{ estado: string; envios_creados: number }>(page, "GET", `/api/v1/relaciones/${relacionId}`);
        return `${r.estado}:${r.envios_creados}`;
      },
      { timeout: 90_000, intervals: [500, 1_000, 2_000] },
    )
    .toBe(`ABIERTA:${TELEFONOS.length * ENVIOS.length}`);
  const zonas = await apiConSesion<Zona[]>(page, "GET", "/api/v1/bodega/zonas");
  const envios = {} as Record<Telefono, Record<ClaveEnvio, EnvioH3>>;
  for (const t of TELEFONOS) {
    envios[t] = {} as Record<ClaveEnvio, EnvioH3>;
    for (const k of ENVIOS) {
      const codigos = c.codigosDe[t][k];
      for (const codigo of codigos) {
        const leido = await escribir<{ resultado: string }>(page, "POST", `/api/v1/relaciones/${relacionId}/lecturas`, {
          codigo,
          hora_dispositivo: new Date().toISOString(),
        });
        expect(leido.resultado, `recepción de ${codigo}`).toBe("RECIBIDO");
      }
      const resuelto = await apiConSesion<{ resultado: string; candidatos: { envio_id: string }[] }>(
        page,
        "GET",
        `/api/v1/envios/resolver?ref=${encodeURIComponent(codigos[0]!)}`,
      );
      expect(resuelto.resultado).toBe("ENCONTRADO");
      const envioId = resuelto.candidatos[0]!.envio_id;
      const envio = await apiConSesion<EnvioApi>(page, "GET", `/api/v1/envios/${envioId}`);
      const bultos = codigos.map((codigo) => ({ id: envio.bultos.find((b) => b.codigo === codigo)!.id, codigo }));
      const zona = await zonaDe(page, envioId, envio.municipio_codigo, zonas);
      for (const b of bultos) {
        await escribir(page, "POST", "/api/v1/bodega/clasificaciones", {
          bulto_id: b.id,
          zona_id: zona,
          hora_dispositivo: new Date().toISOString(),
        });
      }
      envios[t][k] = { envio_id: envioId, guia: envio.guia_lucg, bultos, recaudo: GUION[k].recaudo };
    }
  }
  return envios;
}

type Hoja = { id: string; numero: number; estado: string };

/**
 * Siembra la corrida H3 (D-12): cuenta y contrato, 8 envíos (10 bultos) recibidos y clasificados, ficha y vehículo apto
 * de A y B, la hoja de HOY de cada uno (obtener-o-crear; debe seguir ABIERTA: una hoja que ya salió o cerró hoy obliga a
 * correr la compuerta otro día) y sus 5 bultos asignados. La recepción en el teléfono, la salida y la ruta van después.
 */
export async function sembrarH3(page: Page, creds: Record<Telefono, Credenciales>, coordinadorId: string): Promise<Corrida> {
  const c = corridaH3();
  const cuentaId = await crearCuentaH3(page, c);
  const envios = await prepararEnvios(page, c, cuentaId);
  const telefonos = {} as Record<Telefono, TelefonoH3>;
  for (const t of TELEFONOS) {
    const ficha = await asegurarFicha(page, creds[t], NOMBRES_FICHA[t]);
    const vehiculo = await crearVehiculo(page, c, { conductor: ficha.repartidorId, soatVence: fechaBogota(730) });
    const hojaId = await crearHojaPorApi(page, { repartidorId: ficha.repartidorId, fecha: fechaBogota(0), vehiculoId: vehiculo.id });
    const hoja = await apiConSesion<Hoja>(page, "GET", `/api/v1/hojas-ruta/${hojaId}`);
    exigir(hoja.estado === "ABIERTA", `la hoja de hoy del repartidor ${t} está ${hoja.estado}: la compuerta se corre otro día`);
    const tel: TelefonoH3 = {
      sistema: SISTEMA[t],
      usuario_id: ficha.usuarioId,
      repartidor_id: ficha.repartidorId,
      vehiculo_id: vehiculo.id,
      hoja_id: hojaId,
      hoja_numero: hoja.numero,
      envios: envios[t],
    };
    for (const b of bultosDe(tel)) await asignarPorApi(page, hojaId, b.id);
    telefonos[t] = tel;
  }
  return { fecha: hoyBogota(), cuenta_id: cuentaId, prefijo: c.prefijo, coordinador_id: coordinadorId, telefonos, pasos: [] };
}

// --- lecturas de la API -------------------------------------------------------------------------------------

export type EventoApi = {
  id: string;
  tipo: string;
  actor_id: string | null;
  bulto_id: string | null;
  hora_servidor: string;
  hora_dispositivo: string | null;
  payload: Record<string, unknown>;
};
export type EnvioDetalle = {
  id: string;
  guia_lucg: string;
  estado_operativo: string;
  estado_recaudo: string;
  bultos: { id: string; codigo: string; estado: string; custodia_tipo: string; custodia_id: string | null }[];
  eventos: EventoApi[];
};
export type Evidencia = { id: string; clase: string; subida: boolean; url: string | null };
export type Prueba = { bultos: string[]; evidencias: Evidencia[]; evidencias_pendientes: number };
export type CierreApi = {
  hoja: { id: string; estado: string };
  sin_resolver: { bulto_id: string; envio_id: string; estado: string }[];
  recaudo: { envio_id: string; valor: string }[] | null;
  telefono: { pendientes_reportados: number | null; aviso: string | null } | null;
  puede_cerrar: boolean;
};

export const envioDetalle = (page: Page, id: string) => apiConSesion<EnvioDetalle>(page, "GET", `/api/v1/envios/${id}`);
export const pruebasEntrega = (page: Page, id: string) => apiConSesion<Prueba[]>(page, "GET", `/api/v1/envios/${id}/entregas`);
export const pruebasNovedad = (page: Page, id: string) => apiConSesion<Prueba[]>(page, "GET", `/api/v1/envios/${id}/novedades`);
export const cierreDe = (page: Page, hojaId: string) => apiConSesion<CierreApi>(page, "GET", `/api/v1/hojas-ruta/${hojaId}/cierre`);
export const hojaDe = (page: Page, hojaId: string) =>
  apiConSesion<{ id: string; numero: number; estado: string; salida_en: string | null }>(page, "GET", `/api/v1/hojas-ruta/${hojaId}`);

/** Escritura en la API que no falla: estado y código estable del error (para decidir sin imprimir el cuerpo). */
export async function intentar(page: Page, ruta: string, datos: unknown): Promise<{ status: number; titulo: string; cuerpo: unknown }> {
  const r = await page.request.fetch(`${process.env.BASE_URL_API ?? ""}${ruta}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${await tokenDePagina(page)}`, "Idempotency-Key": randomUUID() },
    data: datos,
  });
  const cuerpo = (await r.json().catch(() => ({}))) as { title?: string };
  return { status: r.status(), titulo: cuerpo.title ?? "", cuerpo };
}
