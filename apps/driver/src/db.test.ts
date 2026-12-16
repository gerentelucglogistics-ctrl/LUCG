import "fake-indexeddb/auto";
import Dexie from "dexie";
import { describe, expect, it } from "vitest";
import { db } from "./db";

/** Base `lucg-driver` v2 literal (la del prototipo de 0.3) con datos. */
async function crearV2() {
  db.close();
  await Dexie.delete("lucg-driver");
  const v2 = new Dexie("lucg-driver");
  v2.version(2).stores({
    ruta: "id, version",
    bultos: "bulto_ref, envio_ref, estado_local",
    eventos_pendientes: "id, estado, hora_dispositivo, lote_id",
    fotos_pendientes: "id, evento_id, estado",
    borradores: "id",
    pasos_prueba: "id, paso",
    eventos_enviados: "id, enviado_en",
  });
  await v2.open();
  await v2.table("ruta").add({ id: "r1", version: 1, fecha: "2026-12-03", datos: {} });
  await v2.table("bultos").add({ bulto_ref: "B1", envio_ref: "LUCG-PRUEBA-01", estado_local: "por_recibir" });
  await v2.table("eventos_pendientes").bulkAdd([
    { id: "e1", tipo: "RECEPCION", envio_ref: "LUCG-PRUEBA-01", hora_dispositivo: "h1", payload: {}, estado: "pendiente", intentos: 0 },
    { id: "e2", tipo: "ENTREGA", envio_ref: "LUCG-PRUEBA-01", hora_dispositivo: "h2", payload: {}, estado: "rechazado", intentos: 1 },
  ]);
  await v2.table("fotos_pendientes").add({ id: "f1", evento_id: "e2", clase: "foto", datos: new ArrayBuffer(4), tipo: "image/jpeg", bytes: 4, estado: "pendiente" });
  await v2.table("eventos_enviados").add({ id: "e0", tipo: "RECEPCION", hora_dispositivo: "h0", payload: {}, estado: "aceptado", enviado_en: "h0" });
  await v2.table("borradores").add({ id: "b1", actualizado_en: "h", datos: { x: 1 } });
  await v2.table("pasos_prueba").add({ id: "p1", paso: "modo_avion", hecho_en: "h", datos: {} });
  v2.close();
}

describe("migración v2 a v3", () => {
  it("borra ruta y bultos, crea las tablas nuevas, vacía la cola del prototipo y conserva borradores y pasos", async () => {
    await crearV2();
    await db.open();
    const nombres = db.backendDB().objectStoreNames;
    expect([...nombres]).toEqual(expect.arrayContaining(["rutas", "bultos_ruta", "lecturas", "meta"]));
    expect(nombres.contains("ruta")).toBe(false);
    expect(nombres.contains("bultos")).toBe(false);
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await db.fotos_pendientes.count()).toBe(0);
    expect(await db.eventos_enviados.count()).toBe(0);
    expect(await db.borradores.get("b1")).toMatchObject({ datos: { x: 1 } });
    expect(await db.pasos_prueba.get("p1")).toMatchObject({ paso: "modo_avion" });
  });

  it("los índices nuevos responden: cola por usuario, seq y fecha; lecturas por [fecha+codigo]", async () => {
    if (!db.isOpen()) await db.open();
    await db.lecturas.put({ fecha: "2026-12-03", codigo: "LUCG000000123-01", resultado: "BULTO", bulto_id: "b" });
    expect(await db.lecturas.get(["2026-12-03", "LUCG000000123-01"])).toMatchObject({ bulto_id: "b" });
    const indices = db.eventos_pendientes.schema.indexes.map((i) => i.name);
    expect(indices).toEqual(expect.arrayContaining(["estado", "hora_dispositivo", "lote_id", "seq", "fecha", "usuario_id"]));
    await db.lecturas.clear();
  });
});
