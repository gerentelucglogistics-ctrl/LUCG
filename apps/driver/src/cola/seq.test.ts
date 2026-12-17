import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { db, type EventoPendiente } from "../db";
import { siguienteSeq } from "./seq";

const item = (id: string, seq: number, usuario_id = "U2"): EventoPendiente => ({
  id,
  usuario_id,
  tipo: "CUSTODIA_REPARTIDOR",
  fecha: "2026-12-16",
  seq,
  hora_dispositivo: "2026-12-16T12:00:00.000Z",
  payload: {},
  guia: "LUCG000000123",
  codigo_mostrado: "LUCG000000123-01",
  estado: "pendiente",
  intentos: 0,
});

const enTransaccion = <T>(f: () => Promise<T>) => db.transaction("rw", db.eventos_pendientes, db.meta, f);

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.meta.clear()]);
});

describe("siguienteSeq (D-18)", () => {
  it("cola vacía y sin meta.seq: 1", async () => {
    expect(await enTransaccion(siguienteSeq)).toBe(1);
    expect((await db.meta.get("seq"))?.valor).toBe(1);
  });

  it("meta.seq 5 y un ítem de otro usuario con seq 9: 10", async () => {
    await db.meta.put({ clave: "seq", valor: 5 });
    await db.eventos_pendientes.add(item("A", 9));
    expect(await enTransaccion(siguienteSeq)).toBe(10);
    expect((await db.meta.get("seq"))?.valor).toBe(10);
  });

  it("meta.seq 12 y cola vacía: 13", async () => {
    await db.meta.put({ clave: "seq", valor: 12 });
    expect(await enTransaccion(siguienteSeq)).toBe(13);
  });

  it("dos llamadas en una transacción dan valores consecutivos y meta.seq queda en el último", async () => {
    await db.eventos_pendientes.add(item("A", 3));
    const pares = await enTransaccion(async () => [await siguienteSeq(), await siguienteSeq()]);
    expect(pares).toEqual([4, 5]);
    expect((await db.meta.get("seq"))?.valor).toBe(5);
  });

  it("fuera de una transacción que incluya meta y eventos_pendientes, Dexie lanza", async () => {
    await expect(db.transaction("rw", db.meta, siguienteSeq)).rejects.toThrow();
  });
});
