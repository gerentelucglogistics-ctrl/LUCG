// Novedad y reprogramación en la cola local, sin red (3.4, ADR-033 §3-4; D-01, D-03, D-08, D-17). Molde de
// `registrarEntrega`: el ítem NOVEDAD, sus fotos, el REPROGRAMADO que lo sigue y el estado local de los bultos se
// guardan en una sola transacción Dexie o no se guarda nada. La causa activa y la evidencia que exige la decide la
// pantalla con la ruta descargada y la revalida la API; la cola no aplica reglas de negocio (regla 5).
import { db, type FotoPendiente } from "../db";
import { conReintento, escribirFoto } from "./almacen";
import { encolarRutaIniciadaPrevia, nuevoItem, sha256Hex, sonAtendibles, subirConEvidencias, usuarioQueRegistra } from "./entrega";
import type { ResultadoGps } from "./gps";
import { siguienteSeq } from "./seq";

export interface DatosNovedad {
  envio_id: string;
  bultos: string[];
  causa: string; // código estable de la causa (catálogo de la ruta descargada)
  nota?: string | null;
  fotos: ArrayBuffer[]; // JPEG ya comprimidos con marca de agua (cola/fotos.ts), 0..3
  ubicacion: ResultadoGps; // punto del intento o la falta (D-04 de 3.3)
  fecha_acordada?: string; // YYYY-MM-DD acordada con el destinatario (D-08)
  reprogramar?: boolean; // «Acordé otra fecha» sin fecha: REPROGRAMADO sin fecha_acordada
}

/**
 * Encola la NOVEDAD (payload de ADR-033 §3, sin bytes), escribe sus fotos en `fotos_pendientes` con `entrega_id` = id
 * del ítem y marca los bultos `novedad_pendiente`. Con `fecha_acordada` o `reprogramar` encola enseguida un
 * REPROGRAMADO {envio_id, bultos, fecha_acordada?, novedad_id} con el `seq` siguiente (D-08). Un bulto reprogramado
 * recibe antes su RUTA_INICIADA (D-03). Lanza SIN_USUARIO, TELEFONO_DESACTIVADO, BULTO_NO_EN_RUTA o FOTO_NO_GUARDADA.
 * Devuelve el id de la NOVEDAD.
 */
export async function registrarNovedad(d: DatosNovedad): Promise<string> {
  const id = crypto.randomUUID();
  const ids = [...new Set(d.bultos)];
  // Dexie no admite esperas ajenas dentro de la transacción: el sha256 va antes.
  const evidencias = await Promise.all(
    d.fotos.map(async (datos) => ({ id: crypto.randomUUID(), clase: "FOTO" as const, sha256: await sha256Hex(datos), bytes: datos.byteLength, datos })),
  );
  const nota = d.nota?.trim();
  const reprograma = d.fecha_acordada !== undefined || d.reprogramar === true;

  await conReintento(() =>
    db.transaction("rw", [db.eventos_pendientes, db.fotos_pendientes, db.bultos_ruta, db.meta], async () => {
      const usuario = await usuarioQueRegistra();
      const bultos = await db.bultos_ruta.bulkGet(ids);
      if (!sonAtendibles(bultos, d.envio_id)) throw new Error("BULTO_NO_EN_RUTA");
      const [primero] = bultos;
      const hora_dispositivo = new Date().toISOString();
      const base = {
        usuario_id: usuario,
        fecha: primero.fecha,
        hora_dispositivo,
        guia: primero.guia,
        codigo_mostrado: bultos.map((b) => b.codigo_mostrado).join(", "),
      };
      await encolarRutaIniciadaPrevia(usuario, bultos, hora_dispositivo);
      await db.eventos_pendientes.add(
        nuevoItem({
          ...base,
          id,
          tipo: "NOVEDAD",
          seq: await siguienteSeq(),
          payload: {
            envio_id: d.envio_id,
            bultos: ids,
            causa: d.causa,
            ...(nota ? { nota } : {}),
            evidencias: evidencias.map(({ id, clase, sha256, bytes }) => ({ id, clase, sha256, bytes })),
            ...("falta" in d.ubicacion ? { ubicacion_falta: d.ubicacion.falta } : { ubicacion: d.ubicacion }),
          },
        }),
      );
      for (const e of evidencias) {
        const fila: FotoPendiente = { ...e, usuario_id: usuario, entrega_id: id, tipo: "image/jpeg", estado: "pendiente", guia: primero.guia };
        await escribirFoto(fila);
      }
      if (reprograma) {
        await db.eventos_pendientes.add(
          nuevoItem({
            ...base,
            id: crypto.randomUUID(),
            tipo: "REPROGRAMADO",
            seq: await siguienteSeq(),
            payload: { envio_id: d.envio_id, bultos: ids, ...(d.fecha_acordada ? { fecha_acordada: d.fecha_acordada } : {}), novedad_id: id },
          }),
        );
      }
      await db.bultos_ruta.bulkUpdate(ids.map((key) => ({ key, changes: { estado_local: "novedad_pendiente" as const } })));
    }),
  );
  subirConEvidencias();
  return id;
}
