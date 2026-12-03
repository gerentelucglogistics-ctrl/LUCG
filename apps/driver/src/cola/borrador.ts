// Borradores de pantalla: se guardan antes de abrir la cámara porque Android puede recargar la página (Pitfall 4).
import { db } from "../db";
import { conReintento } from "./almacen";

export async function guardarBorrador(id: string, datos: unknown): Promise<void> {
  await conReintento(() => db.borradores.put({ id, actualizado_en: new Date().toISOString(), datos }));
}

export async function leerBorrador<T = unknown>(id: string): Promise<T | undefined> {
  const fila = await conReintento(() => db.borradores.get(id));
  return fila?.datos as T | undefined;
}

export async function borrarBorrador(id: string): Promise<void> {
  await conReintento(() => db.borradores.delete(id));
}
