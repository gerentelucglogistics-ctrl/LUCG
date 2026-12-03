// Lista guiada de la prueba de campo (D-16): cada paso se guarda en el teléfono y viaja a dev como evento PASO_PRUEBA.
// El agente cuenta la evidencia en dev, no en el teléfono. Nunca se guarda texto de códigos leídos (D-17).
import { db } from "../db";
import { conReintento, guardarEvento, leerEventosLocales } from "./almacen";
import { datosDispositivo } from "./dispositivo";
import { disparar, nuevoEvento } from "./eventos";

export const PASOS = ["modo_avion", "escaneo_sin_red", "diez_entregas", "cierre_forzado", "reinicio", "espera_24h", "reconexion", "reenvio"] as const;
export type Paso = (typeof PASOS)[number];

export const CLAVE_MODELO = "lucg.modelo_escrito";

export interface ResumenLecturas { leidas: number; noLeidas: number; msPromedio: number | null; msMaximo: number | null }

/** Resumen de los escaneos registrados con `registrarLectura`: leyó sí/no y ms. */
export async function resumenLecturas(): Promise<ResumenLecturas> {
  const filas = await conReintento(() => db.pasos_prueba.where("paso").equals("lectura").toArray());
  const datos = filas.map((f) => f.datos as { leyo?: boolean; ms?: number | null });
  const leidas = datos.filter((d) => d.leyo).length;
  const tiempos = datos.map((d) => d.ms).filter((m): m is number => typeof m === "number");
  return {
    leidas,
    noLeidas: datos.length - leidas,
    msPromedio: tiempos.length ? Math.round(tiempos.reduce((a, b) => a + b, 0) / tiempos.length) : null,
    msMaximo: tiempos.length ? Math.max(...tiempos) : null,
  };
}

type EventoLocal = Awaited<ReturnType<typeof leerEventosLocales>>[number];

const esEntrega = (e: EventoLocal) => e.tipo === "ENTREGA" || e.tipo === "ENTREGA_PARCIAL";
const esRecepcionEscaner = (e: EventoLocal) => e.tipo === "RECEPCION" && e.payload.leido_por === "escaner";

/** Entregas creadas en este teléfono (pendientes + enviadas). Dato de apoyo: el criterio compara contra el protocolo. */
export const contarEntregas = async () => (await leerEventosLocales()).filter(esEntrega).length;
export const contarRecepcionesEscaner = async () => (await leerEventosLocales()).filter(esRecepcionEscaner).length;

async function datosBase(): Promise<Record<string, unknown>> {
  const d = await datosDispositivo();
  const persistente = (await navigator.storage?.persisted?.().catch(() => false)) ?? false;
  const estimado = await navigator.storage?.estimate?.().catch(() => undefined);
  const eventos = await leerEventosLocales();
  return {
    dispositivo: { modelo: d.modelo ?? localStorage.getItem(CLAVE_MODELO), sistema: d.sistema, navegador: d.navegador },
    app_version: __APP_VERSION__,
    persistente,
    espacio_usado: estimado?.usage ?? null,
    entregas_registradas: eventos.filter(esEntrega).length,
    recepciones_escaner: eventos.filter(esRecepcionEscaner).length,
    lecturas: await resumenLecturas(),
  };
}

async function registrar(paso: string, extra: Record<string, unknown>): Promise<void> {
  const evento = nuevoEvento("PASO_PRUEBA", "PRUEBA", {});
  const hecho_en = evento.hora_dispositivo;
  const payload = { paso, hecho_en, ...(await datosBase()), ...extra };
  await conReintento(() => db.pasos_prueba.add({ id: crypto.randomUUID(), paso, hecho_en, datos: extra }));
  await guardarEvento({ ...evento, payload });
  disparar();
}

export const marcarPaso = (paso: Paso, datos: Record<string, unknown> = {}) => registrar(paso, datos);

/** Respuesta a «¿Se lee bien al sol?» (D-17); viaja a dev igual que un paso. */
export const registrarSol = (si: boolean) => registrar("sol", { sol: si });

/** Hora del último registro de cada paso marcado (y de la respuesta del sol). */
export async function pasosHechos(): Promise<Record<string, string>> {
  const filas = await conReintento(() => db.pasos_prueba.toArray());
  const hechos: Record<string, string> = {};
  for (const f of filas.sort((a, b) => a.hecho_en.localeCompare(b.hecho_en))) {
    if ((PASOS as readonly string[]).includes(f.paso) || f.paso === "sol") hechos[f.paso] = f.hecho_en;
  }
  return hechos;
}
