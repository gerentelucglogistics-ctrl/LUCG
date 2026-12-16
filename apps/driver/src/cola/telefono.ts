// Estado de este teléfono con la sesión actual (D-02, ADR-030). Se guarda en `meta` para mostrarlo sin red.
import { db } from "../db";
import { conReintento } from "./almacen";

export type EstadoTelefono = "ACTIVO" | "REVOCADO" | "NO_REGISTRADO" | "SESION_REVOCADA" | "DESCONOCIDO";

export async function guardarEstadoTelefono(estado: EstadoTelefono): Promise<void> {
  await conReintento(() => db.meta.put({ clave: "telefono", valor: estado }));
}
