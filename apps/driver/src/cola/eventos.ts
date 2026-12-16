// Registro de eventos de campo en la cola local (D-12). El evento se guarda primero; la sincronización es un efecto
// posterior que nunca bloquea ni borra lo guardado. La app no calcula estados (regla 5): `recibido_pendiente` solo
// dice que el teléfono ya lo leyó; el estado real lo deriva el servidor.
import { db, type EventoPendiente } from "../db";
import { conReintento } from "./almacen";
import { sincronizar } from "./sync";

export type LeidoPor = "camara" | "teclado";

/** Dispara la sincronización si hay red; un fallo aquí no afecta lo ya guardado. */
export function disparar(): void {
  if (typeof navigator !== "undefined" && navigator.onLine) void sincronizar().catch(() => {});
}

/**
 * Encola CUSTODIA_REPARTIDOR del bulto y lo marca `recibido_pendiente` en una sola transacción con el `seq`: nunca
 * queda el ítem sin el bulto marcado ni al revés. Lanza SIN_USUARIO sin sesión fijada, TELEFONO_DESACTIVADO si el
 * teléfono quedó revocado y BULTO_NO_EN_RUTA si el bulto no está en la ruta guardada. Nunca lleva hoja ni vehículo: el servidor los resuelve (D-13).
 */
export async function registrarRecepcion(d: { bulto_id: string; codigo_leido: string; leido_por: LeidoPor }): Promise<string> {
  const id = crypto.randomUUID();
  await conReintento(() =>
    db.transaction("rw", db.eventos_pendientes, db.bultos_ruta, db.meta, async () => {
      const usuario = await db.meta.get("usuario_id");
      if (typeof usuario?.valor !== "string") throw new Error("SIN_USUARIO");
      // D-02: un teléfono desactivado sigue subiendo lo que ya tenía, pero no registra nada nuevo (T-3.2-52).
      const telefono = (await db.meta.get("telefono"))?.valor;
      if (telefono === "REVOCADO" || telefono === "SESION_REVOCADA") throw new Error("TELEFONO_DESACTIVADO");
      const bulto = await db.bultos_ruta.get(d.bulto_id);
      if (!bulto) throw new Error("BULTO_NO_EN_RUTA");
      const previo = (await db.meta.get("seq"))?.valor;
      const seq = (typeof previo === "number" ? previo : 0) + 1;
      const item: EventoPendiente = {
        id,
        usuario_id: usuario.valor,
        tipo: "CUSTODIA_REPARTIDOR",
        fecha: bulto.fecha,
        seq,
        hora_dispositivo: new Date().toISOString(),
        payload: { bulto_id: d.bulto_id, codigo_leido: d.codigo_leido, leido_por: d.leido_por },
        guia: bulto.guia,
        codigo_mostrado: bulto.codigo_mostrado,
        estado: "pendiente",
        intentos: 0,
      };
      await db.meta.put({ clave: "seq", valor: seq });
      await db.eventos_pendientes.add(item);
      await db.bultos_ruta.update(d.bulto_id, { estado_local: "recibido_pendiente" });
    }),
  );
  disparar();
  return id;
}
