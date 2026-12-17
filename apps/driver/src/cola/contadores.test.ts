import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { db, type EventoPendiente, type FotoPendiente } from "../db";
import { DOS_HORAS_MS, leerContadores } from "./contadores";

const AHORA = Date.parse("2026-12-16T15:00:00.000Z");
const hace = (ms: number) => new Date(AHORA - ms).toISOString();

function item(n: number, extra: Partial<EventoPendiente> = {}): EventoPendiente {
  return { id: `e${n}`, usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-16", seq: n, hora_dispositivo: hace(60_000), payload: {}, guia: "G", codigo_mostrado: "G-01", estado: "pendiente", intentos: 0, ...extra };
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

describe("leerContadores (D-17)", () => {
  it("cuenta por usuario: por sincronizar, rechazados no vistos y pendientes de otro usuario", async () => {
    await db.eventos_pendientes.bulkAdd([
      item(1),
      item(2),
      item(3, { estado: "enviando" }),
      item(4, { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: false }),
      item(5, { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: true }),
      item(6, { usuario_id: "U2" }),
      item(7, { usuario_id: "U2" }),
      item(8, { usuario_id: "U2", estado: "rechazado", motivo: "TELEFONO_DESACTIVADO", visto: false }),
      item(9, { usuario_id: "U2", estado: "rechazado", motivo: "TELEFONO_DESACTIVADO", visto: true }),
    ]);
    // De otro usuario cuentan los por subir y los rechazados sin ver (CR-01), no los ya vistos.
    expect(await leerContadores(AHORA)).toMatchObject({ porSincronizar: 3, rechazados: 2, rechazadosNoVistos: 1, deOtroUsuario: 3 });
  });

  it("masAntiguo es la hora del pendiente más viejo del usuario y la alerta salta pasadas 2 h", async () => {
    const viejo = hace(DOS_HORAS_MS + 60_000);
    await db.eventos_pendientes.bulkAdd([item(1), item(2, { hora_dispositivo: viejo }), item(3, { usuario_id: "U2", hora_dispositivo: hace(5 * DOS_HORAS_MS) })]);
    expect(await leerContadores(AHORA)).toMatchObject({ masAntiguo: viejo, alertaDosHoras: true });
  });

  it("con el más viejo de hace 1 h 59 min no hay alerta", async () => {
    await db.eventos_pendientes.add(item(1, { hora_dispositivo: hace(DOS_HORAS_MS - 60_000) }));
    expect((await leerContadores(AHORA)).alertaDosHoras).toBe(false);
  });

  it("los rechazados no cuentan para la alerta ni para masAntiguo", async () => {
    await db.eventos_pendientes.add(item(1, { estado: "rechazado", hora_dispositivo: hace(3 * DOS_HORAS_MS) }));
    expect(await leerContadores(AHORA)).toMatchObject({ porSincronizar: 0, masAntiguo: null, alertaDosHoras: false });
  });
});

describe("fotos por subir (Pitfall 8)", () => {
  const foto = (id: string, usuario_id = "U1"): FotoPendiente => ({ id, usuario_id, entrega_id: "x", clase: "FOTO", sha256: "ab", bytes: 1, datos: new Uint8Array([1]).buffer, tipo: "image/jpeg", estado: "pendiente" });

  it("cuenta las fotos y firmas pendientes del usuario de la sesión, no las de otro", async () => {
    await db.fotos_pendientes.bulkAdd([foto("f1"), foto("f2"), foto("f3", "U2")]);
    expect((await leerContadores(AHORA)).fotos).toBe(2);
  });

  it("las rechazadas no son «por subir»: van en fotosRechazadas, solo las del usuario (WR-04)", async () => {
    const rechazada = (id: string, usuario_id = "U1"): FotoPendiente => ({ ...foto(id, usuario_id), estado: "rechazada", motivo: "EVIDENCIA_DISTINTA" });
    await db.fotos_pendientes.bulkAdd([foto("f1"), rechazada("f2"), rechazada("f3"), rechazada("f4", "U2")]);
    expect(await leerContadores(AHORA)).toMatchObject({ fotos: 1, fotosRechazadas: 2 });
  });

  it("fotosDeOtroUsuario cuenta las por subir y rechazadas de otro usuario (WR-05)", async () => {
    await db.fotos_pendientes.bulkAdd([foto("f1"), foto("f2", "U2"), { ...foto("f3", "U2"), estado: "rechazada" }, { ...foto("f4", "U2"), estado: "subida" }]);
    expect(await leerContadores(AHORA)).toMatchObject({ fotos: 1, fotosDeOtroUsuario: 2 });
  });

  it("sin fotos o sin usuario de sesión es 0", async () => {
    expect((await leerContadores(AHORA)).fotos).toBe(0);
    await db.fotos_pendientes.add(foto("f1"));
    await db.meta.clear();
    expect((await leerContadores(AHORA)).fotos).toBe(0);
  });
});
