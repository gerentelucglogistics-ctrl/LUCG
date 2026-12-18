// Iniciar ruta y registrar entrega en la cola local, sin red (D-01, D-02, D-08, D-15, D-18, D-20; ADR-031). Cada
// operación es una sola transacción Dexie: el ítem, sus fotos y el estado local de los bultos se guardan juntos o no
// se guarda nada. La API sigue decidiendo (regla 5): el teléfono solo evita mandar lo que el servidor rechazaría.
import { bultosDelItem, db, type BultoRuta, type EstadoLocal, type EventoPendiente, type FotoPendiente } from "../db";
import { conReintento, escribirFoto } from "./almacen";
import { claveBorradorEntrega } from "./borrador";
import { disparar } from "./eventos";
import type { ResultadoGps } from "./gps";
import { siguienteSeq } from "./seq";
import { sincronizar } from "./sync";

type Receptor = { tipo: string; nombre: string; documento_tipo: string; documento: string };

export interface DatosEntrega {
  envio_id: string;
  bultos: string[];
  receptor: Receptor;
  observaciones?: string | null;
  fotos: ArrayBuffer[]; // JPEG ya comprimidos con marca de agua (cola/fotos.ts)
  firma: ArrayBuffer | null; // JPEG sobre fondo blanco
  ubicacion: ResultadoGps; // punto de la entrega o la falta (D-04)
  recaudo: boolean; // el repartidor marcó «Recibí $X en efectivo» (D-14): el valor lo pone la ruta, nunca la pantalla
}

/** Clave del borrador de la entrega (lleva el documento: se borra al guardar, T-3.3-51; dueño y vigencia, CR-01). */
export { claveBorradorEntrega };

const ACTIVO_EN_COLA = (e: EventoPendiente) => e.estado === "pendiente" || e.estado === "enviando";

/** Guardias comunes (molde de `registrarRecepcion`): usuario de la sesión y teléfono que puede registrar (D-02). */
export async function usuarioQueRegistra(): Promise<string> {
  const usuario = (await db.meta.get("usuario_id"))?.valor;
  if (typeof usuario !== "string") throw new Error("SIN_USUARIO");
  const telefono = (await db.meta.get("telefono"))?.valor;
  if (telefono === "REVOCADO" || telefono === "SESION_REVOCADA") throw new Error("TELEFONO_DESACTIVADO");
  return usuario;
}

export function nuevoItem(base: Pick<EventoPendiente, "id" | "usuario_id" | "tipo" | "fecha" | "seq" | "hora_dispositivo" | "payload" | "guia" | "codigo_mostrado">): EventoPendiente {
  return { ...base, estado: "pendiente", intentos: 0 };
}

/**
 * Encola un RUTA_INICIADA {bulto_id} por bulto recibido que aún no está en ruta (D-01), con `seq` consecutivos en una
 * sola transacción, y los marca `en_ruta_pendiente`. Incluye los `recibido_pendiente`: su RUTA_INICIADA lleva un `seq`
 * mayor que su CUSTODIA_REPARTIDOR y la cola sube por `seq` (D-18); si la recepción se rechaza, el servidor rechaza
 * también este ítem (NO_LO_TIENES) y aparece en «No se pudo subir». Un nuevo toque solo inicia los bultos nuevos
 * (recarga). Con la hoja guardada ABIERTA también encola (WR-03): la copia puede ser de antes de que bodega registrara
 * la salida y el repartidor ya salió sin señal; el servidor decide (D-02, regla 5) y, si de verdad falta la salida,
 * rechaza HOJA_SIN_SALIDA y el ítem aparece en «No se pudo subir». Lanza HOJA_SIN_SALIDA sin hoja guardada y
 * HOJA_CERRADA con la hoja cerrada. Devuelve cuántos ítems encoló.
 */
export async function iniciarRuta(fecha: string): Promise<number> {
  const n = await conReintento(() =>
    db.transaction("rw", [db.eventos_pendientes, db.bultos_ruta, db.meta, db.rutas], async () => {
      const usuario = await usuarioQueRegistra();
      const hoja = (await db.rutas.get(fecha))?.hoja;
      if (!hoja) throw new Error("HOJA_SIN_SALIDA");
      if (hoja.estado === "CERRADA") throw new Error("HOJA_CERRADA");
      const porIniciar = (await db.bultos_ruta.where("fecha").equals(fecha).toArray())
        .filter((b) => b.estado_local === "recibido" || b.estado_local === "recibido_pendiente")
        .sort((a, b) => a.codigo_mostrado.localeCompare(b.codigo_mostrado));
      if (!porIniciar.length) return 0;
      const hora_dispositivo = new Date().toISOString();
      const items: EventoPendiente[] = [];
      for (const b of porIniciar) {
        items.push(
          nuevoItem({
            id: crypto.randomUUID(),
            usuario_id: usuario,
            tipo: "RUTA_INICIADA",
            fecha,
            seq: await siguienteSeq(),
            hora_dispositivo,
            payload: { bulto_id: b.bulto_id },
            guia: b.guia,
            codigo_mostrado: b.codigo_mostrado,
          }),
        );
      }
      await db.eventos_pendientes.bulkAdd(items);
      await db.bultos_ruta.bulkUpdate(porIniciar.map((b) => ({ key: b.bulto_id, changes: { estado_local: "en_ruta_pendiente" as const } })));
      return items.length;
    }),
  );
  if (n) disparar();
  return n;
}

/**
 * Valor del recaudo que debe viajar con una entrega nueva del envío (texto decimal de la ruta), o null. Solo cobra
 * la primera entrega (D-15): parada PENDIENTE con recaudo > 0, ningún bulto del envío `entregado` o
 * `entregado_pendiente` (una entrega anterior ya llevó el cobro aunque la ruta guardada diga PENDIENTE) y ninguna
 * otra ENTREGA del envío con recaudo por subir. Lee `bultos_ruta`, `rutas` y `eventos_pendientes`.
 */
async function recaudoPorCobrar(envio_id: string): Promise<string | null> {
  const bultos = await db.bultos_ruta.where("envio_id").equals(envio_id).toArray();
  if (!bultos.length || bultos.some((b) => b.estado_local === "entregado" || b.estado_local === "entregado_pendiente")) return null;
  const parada = (await db.rutas.get(bultos[0].fecha))?.paradas.find((p) => p.envio_id === envio_id);
  if (parada?.estado_recaudo !== "PENDIENTE" || !parada.recaudo || !(Number(parada.recaudo) > 0)) return null;
  const otraConCobro = (await db.eventos_pendientes.filter((e) => ACTIVO_EN_COLA(e) && e.tipo === "ENTREGA").toArray()).some(
    (e) => e.payload.envio_id === envio_id && e.payload.recaudo != null,
  );
  return otraConCobro ? null : parada.recaudo;
}

/**
 * ¿La próxima entrega de este envío lleva el cobro? Única regla para la pantalla (casilla «Recibí $X», plan 16) y
 * para `registrarEntrega`: así pantalla y cola nunca difieren (D-15, T-3.3-53b).
 */
export async function cobraRecaudo(envio_id: string): Promise<boolean> {
  return (await conReintento(() => db.transaction("r", [db.bultos_ruta, db.rutas, db.eventos_pendientes], () => recaudoPorCobrar(envio_id)))) !== null;
}

export async function sha256Hex(datos: ArrayBuffer): Promise<string> {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", datos));
  return Array.from(hash, (b) => b.toString(16).padStart(2, "0")).join("");
}

/**
 * Estados en que el repartidor puede entregar o reportar novedad (D-03): en ruta, o con una novedad o reprogramación
 * (segunda visita). Un bulto reprogramado recibe antes su RUTA_INICIADA (`encolarRutaIniciadaPrevia`).
 */
const ATENDIBLE: ReadonlySet<EstadoLocal> = new Set(["en_ruta", "en_ruta_pendiente", "novedad_pendiente", "con_novedad", "reprogramado"]);

/** ¿Todos los bultos existen, son del envío y se pueden atender (D-03)? */
export function sonAtendibles(bultos: (BultoRuta | undefined)[], envio_id: string): bultos is BultoRuta[] {
  return bultos.length > 0 && bultos.every((b) => b !== undefined && ATENDIBLE.has(b.estado_local) && b.envio_id === envio_id);
}

/**
 * ¿El bulto necesita un RUTA_INICIADA antes de volver a intentarlo hoy (D-03, ADR-033 §4)? Sí si, de los ítems por
 * subir que lo nombran, el último REPROGRAMADO o RUTA_INICIADA es un REPROGRAMADO; sin ninguno en la cola, si su estado
 * local es `reprogramado`. `cola` son los ítems pendientes o enviando.
 */
export function necesitaRutaIniciada(bulto: BultoRuta, cola: EventoPendiente[]): boolean {
  const ultimo = cola
    .filter((e) => (e.tipo === "REPROGRAMADO" || e.tipo === "RUTA_INICIADA") && bultosDelItem(e).includes(bulto.bulto_id))
    .reduce<EventoPendiente | undefined>((u, e) => (!u || e.seq > u.seq ? e : u), undefined);
  return ultimo ? ultimo.tipo === "REPROGRAMADO" : bulto.estado_local === "reprogramado";
}

/**
 * Encola un RUTA_INICIADA por cada bulto que lo necesita (`necesitaRutaIniciada`), con `seq` menor que el del ítem que
 * sigue. Corre dentro de la transacción de ese ítem, sobre `eventos_pendientes` y `meta`.
 */
export async function encolarRutaIniciadaPrevia(usuario: string, bultos: BultoRuta[], hora_dispositivo: string): Promise<void> {
  const cola = await db.eventos_pendientes.filter(ACTIVO_EN_COLA).toArray();
  for (const b of bultos.filter((x) => necesitaRutaIniciada(x, cola))) {
    await db.eventos_pendientes.add(
      nuevoItem({
        id: crypto.randomUUID(),
        usuario_id: usuario,
        tipo: "RUTA_INICIADA",
        fecha: b.fecha,
        seq: await siguienteSeq(),
        hora_dispositivo,
        payload: { bulto_id: b.bulto_id },
        guia: b.guia,
        codigo_mostrado: b.codigo_mostrado,
      }),
    );
  }
}

/**
 * Encola el ítem ENTREGA (payload de ADR-031 §2, sin bytes), escribe sus fotos y firma en `fotos_pendientes`, marca
 * los bultos `entregado_pendiente` y borra el borrador de la pantalla, todo en una transacción (D-08, D-20). El
 * sha256 de cada JPEG se calcula antes de abrirla (Dexie no admite esperas ajenas dentro). Lanza SIN_USUARIO,
 * TELEFONO_DESACTIVADO, BULTO_NO_EN_RUTA (algún bulto no es del envío o no está en ruta ni con novedad) o
 * FOTO_NO_GUARDADA. Un bulto reprogramado recibe antes su RUTA_INICIADA (D-03).
 * Devuelve el id del ítem (= `entrega_id` de sus fotos).
 */
export async function registrarEntrega(d: DatosEntrega): Promise<string> {
  const id = crypto.randomUUID();
  const ids = [...new Set(d.bultos)];
  const archivos = [...d.fotos.map((datos) => ({ clase: "FOTO" as const, datos })), ...(d.firma ? [{ clase: "FIRMA" as const, datos: d.firma }] : [])];
  const evidencias = await Promise.all(
    archivos.map(async (a) => ({ id: crypto.randomUUID(), clase: a.clase, sha256: await sha256Hex(a.datos), bytes: a.datos.byteLength, datos: a.datos })),
  );

  await conReintento(() =>
    db.transaction("rw", [db.eventos_pendientes, db.fotos_pendientes, db.bultos_ruta, db.meta, db.borradores, db.rutas], async () => {
      const usuario = await usuarioQueRegistra();
      const enRuta = await db.bultos_ruta.bulkGet(ids);
      if (!sonAtendibles(enRuta, d.envio_id)) throw new Error("BULTO_NO_EN_RUTA");
      const hora_dispositivo = new Date().toISOString();
      await encolarRutaIniciadaPrevia(usuario, enRuta, hora_dispositivo);
      const recaudo = d.recaudo ? await recaudoPorCobrar(d.envio_id) : null;
      const observaciones = d.observaciones?.trim();
      const payload: Record<string, unknown> = {
        envio_id: d.envio_id,
        bultos: ids,
        receptor: d.receptor,
        ...(observaciones ? { observaciones } : {}),
        evidencias: evidencias.map(({ id, clase, sha256, bytes }) => ({ id, clase, sha256, bytes })),
        ...("falta" in d.ubicacion ? { ubicacion_falta: d.ubicacion.falta } : { ubicacion: d.ubicacion }),
        ...(recaudo !== null ? { recaudo } : {}),
      };
      await db.eventos_pendientes.add(
        nuevoItem({
          id,
          usuario_id: usuario,
          tipo: "ENTREGA",
          fecha: enRuta[0].fecha,
          seq: await siguienteSeq(),
          hora_dispositivo,
          payload,
          guia: enRuta[0].guia,
          codigo_mostrado: enRuta.map((b) => b.codigo_mostrado).join(", "),
        }),
      );
      for (const e of evidencias) {
        const fila: FotoPendiente = { ...e, usuario_id: usuario, entrega_id: id, tipo: "image/jpeg", estado: "pendiente", guia: enRuta[0].guia };
        await escribirFoto(fila);
      }
      await db.bultos_ruta.bulkUpdate(ids.map((key) => ({ key, changes: { estado_local: "entregado_pendiente" as const } })));
      await db.borradores.delete(claveBorradorEntrega(enRuta[0].fecha, d.envio_id));
    }),
  );
  subirConEvidencias();
  return id;
}

/**
 * Con señal, sube la entrega (o la novedad) y enseguida sus fotos y firma (D-20): sin esto esperarían al siguiente disparador del ciclo
 * (volver a la app, `online` o «Actualizar»), porque `disparar()` solo sube eventos. Un fallo no toca lo guardado.
 */
export function subirConEvidencias(): void {
  if (typeof navigator === "undefined" || !navigator.onLine) return;
  void sincronizar()
    .then(async () => (await import("./evidencias")).subirEvidencias())
    .catch(() => {});
}
