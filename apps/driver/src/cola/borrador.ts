// Borradores de pantalla: se guardan antes de abrir la cámara porque Android puede recargar la página (Pitfall 4).
// El de la entrega lleva el documento, el nombre, la firma y las fotos de un tercero (D-10): cada fila tiene dueño
// (`usuario_id` de la sesión) y vence a las BORRADOR_VIGENCIA_MS. Solo su dueño la lee dentro de ese plazo; las demás
// se borran al leerlas, al cambiar de usuario, al salir y al descargar la ruta (CR-01).
import { db, type Borrador } from "../db";
import { conReintento } from "./almacen";

/** Vigencia de un borrador: una entrega abandonada no conserva el documento del receptor más de esto (CR-01). */
export const BORRADOR_VIGENCIA_MS = 12 * 60 * 60 * 1000;

const PREFIJO_ENTREGA = "entrega:";

/**
 * Clave del borrador de la pantalla de entrega de un envío en la ruta de `fecha`: un borrador de otro día no se
 * restaura y se borra al descargar la ruta siguiente (CR-01).
 */
export const claveBorradorEntrega = (fecha: string, envio_id: string) => `${PREFIJO_ENTREGA}${fecha}:${envio_id}`;

async function usuarioDeLaSesion(): Promise<string | undefined> {
  const u = (await db.meta.get("usuario_id"))?.valor;
  return typeof u === "string" ? u : undefined;
}

/** ¿La fila ya no le sirve a `usuario` a la hora `ahora`? Sin dueño, de otro, vencida o con hora ilegible. */
function caducado(fila: Borrador, usuario: string | undefined, ahora: number): boolean {
  const hora = Date.parse(fila.actualizado_en);
  return !usuario || fila.usuario_id !== usuario || !Number.isFinite(hora) || ahora - hora > BORRADOR_VIGENCIA_MS || hora - ahora > BORRADOR_VIGENCIA_MS;
}

/** Guarda el borrador a nombre del usuario de la sesión. Sin usuario no guarda nada (no habría dueño). */
export async function guardarBorrador(id: string, datos: unknown): Promise<void> {
  await conReintento(() =>
    db.transaction("rw", [db.borradores, db.meta], async () => {
      const usuario_id = await usuarioDeLaSesion();
      if (!usuario_id) return;
      await db.borradores.put({ id, usuario_id, actualizado_en: new Date().toISOString(), datos });
    }),
  );
}

/** Lee el borrador solo si es del usuario de la sesión y está vigente; si no, lo borra y devuelve undefined. */
export async function leerBorrador<T = unknown>(id: string): Promise<T | undefined> {
  return conReintento(() =>
    db.transaction("rw", [db.borradores, db.meta], async () => {
      const fila = await db.borradores.get(id);
      if (!fila) return undefined;
      if (caducado(fila, await usuarioDeLaSesion(), Date.now())) {
        await db.borradores.delete(id);
        return undefined;
      }
      return fila.datos as T;
    }),
  );
}

export async function borrarBorrador(id: string): Promise<void> {
  await conReintento(() => db.borradores.delete(id));
}

/**
 * Borra los borradores que ya no sirven: sin dueño, de otro usuario, vencidos y los de entrega de una ruta anterior a
 * `fechaRuta`. Debe correr dentro de una transacción sobre `borradores` y `meta` (CR-01).
 */
export async function purgarBorradores(fechaRuta?: string): Promise<void> {
  const usuario = await usuarioDeLaSesion();
  const ahora = Date.now();
  const deOtraRuta = (id: string) => {
    if (!fechaRuta || !id.startsWith(PREFIJO_ENTREGA)) return false;
    return id.slice(PREFIJO_ENTREGA.length).split(":")[0] < fechaRuta;
  };
  const sobran = (await db.borradores.toArray()).filter((f) => caducado(f, usuario, ahora) || deOtraRuta(f.id)).map((f) => f.id);
  if (sobran.length) await db.borradores.bulkDelete(sobran);
}
