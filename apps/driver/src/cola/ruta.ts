// Ruta del día descargada (D-07, D-08, D-09): se guarda en Dexie y se muestra siempre desde Dexie. La API ya resolvió
// lo que significa cada código (`lecturas`) y el estado de cada bulto; el teléfono solo lo guarda (regla 5).
import type { paths } from "@lucg/api-client";
import {
  bultosDelItem,
  db,
  estadoLocalDelServidor,
  type BultoRuta,
  type CambiosPendientes,
  type EstadoLocal,
  type EventoPendiente,
  type Lectura,
  type RutaGuardada,
} from "../db";
import { api } from "../lib";
import { conReintento } from "./almacen";
import { purgarBorradores } from "./borrador";

export type RutaDescargada = paths["/api/v1/hojas-ruta/mia/descarga"]["get"]["responses"]["200"]["content"]["application/json"];
export interface CambiosRuta {
  quitados: number;
  nuevos: number;
}

/** Ítem que aún no termina: impide borrar la ruta de su fecha y los datos locales (D-04, D-09). */
const esBloqueante = (e: EventoPendiente) => e.estado === "pendiente" || e.estado === "enviando" || (e.estado === "rechazado" && !e.visto);
/** Rechazo que el repartidor ya vio: ya no se muestra y se borra con los datos de su día o al salir (IN-03). */
const esRechazoVisto = (e: EventoPendiente) => e.estado === "rechazado" && e.visto === true;
/**
 * Rechazo visto cuyas fotos nunca subirán: el técnico. Las de uno con `conflicto` están declaradas en el servidor y
 * suben aunque el ítem ya no esté (D-09, Pitfall 12): no se borran y, mientras sigan por subir, impiden salir.
 */
const esRechazoVistoSinFotosPorSubir = (e: EventoPendiente) => esRechazoVisto(e) && e.conflicto !== true;

/** Estado local que deja en el bulto cada tipo de ítem mientras sigue por subir (Pitfall 9). */
const PENDIENTE_POR_TIPO: Record<string, EstadoLocal> = {
  CUSTODIA_REPARTIDOR: "recibido_pendiente",
  RUTA_INICIADA: "en_ruta_pendiente",
  ENTREGA: "entregado_pendiente",
  NOVEDAD: "novedad_pendiente",
  REPROGRAMADO: "novedad_pendiente",
};

export { bultosDelItem };

/**
 * `bulto_id → estado local pendiente` de los ítems que siguen por subir (pendiente o enviando). La descarga no revierte
 * lo que el teléfono ya registró: el ítem de `seq` mayor de cada bulto es el que manda (D-18).
 */
function pendientesPorBulto(cola: EventoPendiente[]): Map<string, EstadoLocal> {
  const mapa = new Map<string, EstadoLocal>();
  const porSubir = cola.filter((e) => (e.estado === "pendiente" || e.estado === "enviando") && Object.hasOwn(PENDIENTE_POR_TIPO, e.tipo));
  for (const e of porSubir.sort((a, b) => a.seq - b.seq)) for (const b of bultosDelItem(e)) mapa.set(b, PENDIENTE_POR_TIPO[e.tipo]);
  return mapa;
}

/** Tipos de ítem que llevan fotos en `fotos_pendientes` (`entrega_id` = id del ítem). */
const CON_FOTOS = new Set(["ENTREGA", "NOVEDAD"]);

/**
 * Borra rechazados ya vistos y las fotos y firma de los que son ENTREGA o NOVEDAD sin `conflicto` (IN-03, Pitfall 8):
 * esas evidencias nunca se subirán. Las de un rechazado con conflicto (D-09, Pitfall 12) y las de un ítem aceptado (que
 * ya salió de la cola) no se tocan. Corre dentro de una transacción sobre `eventos_pendientes` y `fotos_pendientes`.
 */
async function borrarRechazosVistos(vistos: EventoPendiente[]): Promise<void> {
  if (!vistos.length) return;
  await db.eventos_pendientes.bulkDelete(vistos.map((e) => e.id));
  const conFotos = vistos.filter((e) => CON_FOTOS.has(e.tipo) && esRechazoVistoSinFotosPorSubir(e)).map((e) => e.id);
  if (conFotos.length) await db.fotos_pendientes.where("entrega_id").anyOf(conFotos).delete();
}

/**
 * Borra rutas, bultos y lecturas de las fechas dadas y los rechazados ya vistos de esas fechas con sus fotos (IN-03).
 * Nunca borra pendientes, enviando ni rechazados sin ver. Debe correr dentro de una transacción sobre esas tablas,
 * `eventos_pendientes` y `fotos_pendientes`.
 */
async function borrarFechas(fechas: string[]): Promise<void> {
  if (!fechas.length) return;
  await db.rutas.bulkDelete(fechas);
  await db.bultos_ruta.where("fecha").anyOf(fechas).delete();
  await db.lecturas.where("fecha").anyOf(fechas).delete();
  await borrarRechazosVistos(await db.eventos_pendientes.where("fecha").anyOf(fechas).filter(esRechazoVisto).toArray());
}

/**
 * Descarga la ruta de hoy y reemplaza la copia local de esa fecha en una transacción. Devuelve la diferencia de bultos
 * contra la copia anterior (aviso «2 bultos ya no están en tu hoja»). Con la misma versión no reescribe la ruta.
 * Sin red o con error HTTP lanza RUTA_NO_DESCARGADA y la copia local no cambia.
 */
export async function descargarRuta(): Promise<{ ruta: RutaGuardada; cambios: CambiosRuta }> {
  let data: RutaDescargada | undefined;
  try {
    data = (await api.GET("/api/v1/hojas-ruta/mia/descarga")).data;
  } catch {
    data = undefined;
  }
  if (!data) throw new Error("RUTA_NO_DESCARGADA");
  const r = data;
  const descargada_en = new Date().toISOString();

  return conReintento(() =>
    db.transaction("rw", [db.rutas, db.bultos_ruta, db.lecturas, db.eventos_pendientes, db.fotos_pendientes, db.borradores, db.meta], async () => {
      // CR-01: borradores de entrega de días anteriores, vencidos o de otro usuario no se conservan.
      await purgarBorradores(r.fecha);
      const cola = await db.eventos_pendientes.toArray();
      // D-09: fechas anteriores sin ítems por terminar se borran; con pendientes se conservan.
      const conPendientes = new Set(cola.filter(esBloqueante).map((e) => e.fecha));
      const anteriores = new Set([
        ...(await db.rutas.where("fecha").below(r.fecha).primaryKeys()),
        ...((await db.bultos_ruta.where("fecha").below(r.fecha).uniqueKeys()) as string[]),
        ...((await db.lecturas.where("fecha").below(r.fecha).uniqueKeys()) as string[]),
      ]);
      await borrarFechas([...anteriores].filter((f) => !conPendientes.has(f)));
      await db.meta.put({ clave: "ultima_descarga", valor: descargada_en });
      await guardarHoraServidor(r.generada_en);

      const anterior = await db.rutas.get(r.fecha);
      // Una copia guardada por una app anterior no trae las causas (3.3) o el plazo de cada parada (antes de 4.3): se reescribe
      // aunque la versión sea la misma. `null` es «sin plazo» y sí está completa.
      const completa = anterior?.causas && anterior.paradas.every((p) => p.fecha_limite !== undefined);
      if (anterior && anterior.version === r.version && completa) return { ruta: anterior, cambios: { quitados: 0, nuevos: 0 } };

      const previos = new Set((await db.bultos_ruta.where("fecha").equals(r.fecha).primaryKeys()) as string[]);
      const pendientes = pendientesPorBulto(cola);
      const bultos: BultoRuta[] = r.paradas.flatMap((p) =>
        p.bultos.map((b) => ({
          bulto_id: b.bulto_id,
          fecha: r.fecha,
          envio_id: p.envio_id,
          guia: p.guia_lucg,
          codigo_mostrado: b.codigo_mostrado,
          posicion: b.posicion,
          estado: b.estado,
          estado_local: pendientes.get(b.bulto_id) ?? estadoLocalDelServidor(b.estado),
        })),
      );
      const lecturas: Lectura[] = r.lecturas.map((l) => ({ fecha: r.fecha, codigo: l.codigo, resultado: l.resultado, bulto_id: l.bulto_id ?? null }));
      const ruta: RutaGuardada = { fecha: r.fecha, version: r.version, generada_en: r.generada_en, descargada_en, hoja: r.hoja, paradas: r.paradas, causas: r.causas };
      const nuevos = new Set(bultos.map((b) => b.bulto_id));

      await borrarFechas([r.fecha]);
      await db.rutas.put(ruta);
      await db.bultos_ruta.bulkPut(bultos);
      await db.lecturas.bulkPut(lecturas);
      const cambios = {
        quitados: [...previos].filter((id) => !nuevos.has(id)).length,
        nuevos: [...nuevos].filter((id) => !previos.has(id)).length,
      };
      // D-08: el aviso sobrevive a cerrar la app. La primera copia de un día no es un cambio: no se avisa.
      if (anterior) await acumularCambios(r.fecha, cambios);
      return { ruta, cambios };
    }),
  );
}

/**
 * Guarda la hora del servidor de la última descarga, con la que el semáforo resiste un reloj atrasado (ADR-037 §8).
 * Nunca retrocede. Debe correr dentro de una transacción sobre `meta`.
 */
async function guardarHoraServidor(generada_en: string): Promise<void> {
  const previa = (await db.meta.get("hora_servidor"))?.valor;
  if (typeof previa === "string" && Date.parse(previa) >= Date.parse(generada_en)) return;
  await db.meta.put({ clave: "hora_servidor", valor: generada_en });
}

const CLAVE_CAMBIOS = "cambios_ruta";

/**
 * Suma los cambios de una descarga a los que el repartidor aún no vio (D-08), para el usuario de la sesión y el día de
 * la ruta. Con otro usuario u otro día, empieza de cero. Debe correr dentro de una transacción sobre `meta`.
 */
async function acumularCambios(fecha: string, c: CambiosRuta): Promise<void> {
  if (c.quitados === 0 && c.nuevos === 0) return;
  const usuario = (await db.meta.get("usuario_id"))?.valor;
  if (typeof usuario !== "string") return;
  const previo = (await db.meta.get(CLAVE_CAMBIOS))?.valor as CambiosPendientes | undefined;
  const mismo = previo?.usuario_id === usuario && previo.fecha === fecha;
  await db.meta.put({
    clave: CLAVE_CAMBIOS,
    valor: {
      usuario_id: usuario,
      fecha,
      quitados: (mismo ? previo.quitados : 0) + c.quitados,
      nuevos: (mismo ? previo.nuevos : 0) + c.nuevos,
    },
  });
}

/** Cambios sin ver del usuario de la sesión para la ruta de `fecha`, o null. */
export async function leerCambiosPendientes(fecha: string): Promise<CambiosRuta | null> {
  const [usuario, cambios] = await db.meta.bulkGet(["usuario_id", CLAVE_CAMBIOS]);
  const c = cambios?.valor as CambiosPendientes | undefined;
  if (!c || typeof c !== "object" || c.usuario_id !== usuario?.valor || c.fecha !== fecha) return null;
  return { quitados: c.quitados, nuevos: c.nuevos };
}

/** El repartidor cerró el aviso de cambios (D-08). */
export async function cerrarAvisoCambios(): Promise<void> {
  await conReintento(() => db.meta.delete(CLAVE_CAMBIOS));
}

/** Ruta guardada de la fecha más reciente, o undefined si nunca se descargó. */
export async function leerRutaActual(): Promise<RutaGuardada | undefined> {
  return conReintento(() => db.rutas.orderBy("fecha").last());
}

/**
 * `meta` que pertenece al usuario anterior y no se hereda al cambiar de usuario (WR-04). `dispositivo_id`, `seq` y
 * `persistente` son del teléfono y se conservan siempre, también en `borrarDatosLocales` (D-18, IN-04).
 */
const META_DEL_USUARIO = ["telefono", "motivo_revocacion", "autorizacion", CLAVE_CAMBIOS];

/**
 * Fija el usuario de la sesión. Si antes había otro (o ninguno), borra rutas, bultos y lecturas, los borradores de
 * pantalla y las copias enviadas (llevan el documento del receptor, CR-01) y el estado del teléfono, la autorización y
 * el aviso de cambios del anterior: nada de otra persona se queda a la vista (T-3.2-50, WR-04). Nunca toca la cola:
 * sus ítems esperan a su dueño. Si falla lanza el error: quien llama no debe mostrar la app hasta que esto termine bien.
 */
export async function asegurarUsuario(usuarioId: string): Promise<void> {
  await conReintento(() =>
    db.transaction("rw", [db.rutas, db.bultos_ruta, db.lecturas, db.borradores, db.eventos_enviados, db.meta], async () => {
      if ((await db.meta.get("usuario_id"))?.valor === usuarioId) return;
      await Promise.all([
        db.rutas.clear(),
        db.bultos_ruta.clear(),
        db.lecturas.clear(),
        db.borradores.clear(),
        db.eventos_enviados.clear(),
        db.meta.bulkDelete(META_DEL_USUARIO),
      ]);
      await db.meta.put({ clave: "usuario_id", valor: usuarioId });
    }),
  );
}

/**
 * Al salir o tras la revocación (D-04, D-09): borra rutas, bultos, lecturas, copias enviadas, borradores de pantalla
 * (con el documento del receptor, CR-01), los rechazados ya vistos
 * del usuario de la sesión con sus fotos (IN-03) y meta salvo `dispositivo_id`, `seq` y `persistente` (sin `seq` un ítem nuevo podría
 * quedar antes que los que siguen en la cola, D-18). Con ítems por terminar **del usuario de la sesión**
 * (`meta.usuario_id`), o con fotos y firmas suyas por subir o rechazadas sin ver (WR-05), lanza HAY_PENDIENTES y no
 * borra nada. Los ítems de otro usuario no bloquean ni se borran (CR-01):
 * cada uno lleva su guía y su código, y siguen en la cola hasta que su dueño ingrese aquí. Sin `meta.usuario_id` no se
 * sabe de quién es cada ítem y cualquiera bloquea. Tras la revocación (`conservarTelefono`) también quedan `telefono` y
 * `motivo_revocacion`: sin ellos la pantalla «Teléfono desactivado» desaparecería antes de que el repartidor toque
 * «Ingresar de nuevo» (el estado lo vuelve a dar la API al ingresar).
 */
export async function borrarDatosLocales({ conservarTelefono = false }: { conservarTelefono?: boolean } = {}): Promise<void> {
  const conservar = ["dispositivo_id", "seq", "persistente", ...(conservarTelefono ? ["telefono", "motivo_revocacion"] : [])];
  await conReintento(() =>
    db.transaction("rw", [db.rutas, db.bultos_ruta, db.lecturas, db.eventos_pendientes, db.eventos_enviados, db.fotos_pendientes, db.borradores, db.meta], async () => {
      const usuario = (await db.meta.get("usuario_id"))?.valor;
      const delUsuario = (e: EventoPendiente) => typeof usuario !== "string" || e.usuario_id === usuario;
      const propios = (await db.eventos_pendientes.toArray()).filter(delUsuario);
      if (propios.some(esBloqueante)) throw new Error("HAY_PENDIENTES");
      // WR-05: fotos y firmas por subir (o rechazadas sin ver) también bloquean. La ENTREGA ya salió de la cola, pero
      // mientras su evidencia no esté en el servidor la entrega no queda completa (D-20); con otro usuario nunca subiría.
      // Las de una ENTREGA rechazada y vista no cuentan: nunca subirán y se borran aquí abajo (IN-03). Las de un
      // rechazado con conflicto sí cuentan: suben (D-09).
      const deRechazosVistos = new Set(propios.filter(esRechazoVistoSinFotosPorSubir).map((e) => e.id));
      const fotoBloqueante = await db.fotos_pendientes
        .filter(
          (f) =>
            (typeof usuario !== "string" || f.usuario_id === usuario) &&
            (f.estado === "pendiente" || f.estado === "rechazada") &&
            !deRechazosVistos.has(f.entrega_id),
        )
        .count();
      if (fotoBloqueante > 0) throw new Error("HAY_PENDIENTES");
      await Promise.all([db.rutas.clear(), db.bultos_ruta.clear(), db.lecturas.clear(), db.eventos_enviados.clear(), db.borradores.clear()]);
      await borrarRechazosVistos(propios.filter(esRechazoVisto));
      await db.meta.where("clave").noneOf(conservar).delete();
    }),
  );
}
