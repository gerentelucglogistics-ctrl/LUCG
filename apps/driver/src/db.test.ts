import "fake-indexeddb/auto";
import Dexie from "dexie";
import { describe, expect, it } from "vitest";
import { db, estadoLocalDelServidor } from "./db";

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

/** Base `lucg-driver` v3 literal (la de 3.2) con cola, borrador, ruta y meta. */
async function crearV3() {
  db.close();
  await Dexie.delete("lucg-driver");
  const v3 = new Dexie("lucg-driver");
  v3.version(3).stores({
    rutas: "fecha",
    bultos_ruta: "bulto_id, fecha, envio_id, estado_local",
    lecturas: "[fecha+codigo], fecha",
    eventos_pendientes: "id, estado, hora_dispositivo, lote_id, seq, fecha, usuario_id",
    fotos_pendientes: "id, evento_id, estado",
    eventos_enviados: "id, enviado_en",
    borradores: "id",
    pasos_prueba: "id, paso",
    meta: "clave",
  });
  await v3.open();
  await v3.table("eventos_pendientes").bulkAdd([
    { id: "c1", usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-16", seq: 4, hora_dispositivo: "h", payload: { bulto_id: "B1" }, guia: "G", codigo_mostrado: "G-01", estado: "pendiente", intentos: 0 },
    { id: "c2", usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-16", seq: 5, hora_dispositivo: "h", payload: { bulto_id: "B2" }, guia: "G", codigo_mostrado: "G-02", estado: "rechazado", intentos: 1, motivo: "NO_EN_TU_HOJA" },
  ]);
  await v3.table("borradores").add({ id: "entrega:E1", actualizado_en: "h", datos: { nombre: "Ana" } });
  await v3.table("rutas").add({ fecha: "2026-12-16", version: "v1", generada_en: "g", descargada_en: "d", hoja: null, paradas: [] });
  await v3.table("bultos_ruta").add({ bulto_id: "B1", fecha: "2026-12-16", envio_id: "E1", guia: "G", codigo_mostrado: "G-01", posicion: "1 de 1", estado: "ASIGNADO", estado_local: "recibido_pendiente" });
  await v3.table("meta").bulkAdd([{ clave: "seq", valor: 5 }, { clave: "usuario_id", valor: "U1" }, { clave: "dispositivo_id", valor: "D1" }]);
  v3.close();
}

describe("migración v3 a v4", () => {
  it("conserva la cola, los borradores, la ruta y meta.seq", async () => {
    await crearV3();
    await db.open();
    expect(db.verno).toBe(4);
    expect((await db.eventos_pendientes.orderBy("seq").toArray()).map((e) => [e.id, e.estado])).toEqual([["c1", "pendiente"], ["c2", "rechazado"]]);
    expect(await db.borradores.get("entrega:E1")).toMatchObject({ datos: { nombre: "Ana" } });
    expect(await db.rutas.get("2026-12-16")).toMatchObject({ version: "v1" });
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("recibido_pendiente");
    expect((await db.meta.get("seq"))?.valor).toBe(5);
    expect((await db.meta.get("dispositivo_id"))?.valor).toBe("D1");
  });

  it("fotos_pendientes responde por usuario_id y entrega_id", async () => {
    if (!db.isOpen()) await db.open();
    const indices = db.fotos_pendientes.schema.indexes.map((i) => i.name);
    expect(indices).toEqual(expect.arrayContaining(["usuario_id", "entrega_id", "estado"]));
    await db.fotos_pendientes.add({ id: "f1", usuario_id: "U1", entrega_id: "I1", clase: "FIRMA", sha256: "a".repeat(64), bytes: 3, datos: new ArrayBuffer(3), tipo: "image/jpeg", estado: "pendiente" });
    expect(await db.fotos_pendientes.where("entrega_id").equals("I1").count()).toBe(1);
    expect(await db.fotos_pendientes.where("usuario_id").equals("U1").count()).toBe(1);
    await db.fotos_pendientes.clear();
  });
});

describe("estadoLocalDelServidor", () => {
  it.each([
    ["ASIGNADO", "por_recibir"],
    ["EN_PODER_REPARTIDOR", "recibido"],
    ["EN_RUTA", "en_ruta"],
    ["ENTREGADO", "entregado"],
    ["CON_NOVEDAD", "con_novedad"],
    ["REPROGRAMADO", "reprogramado"],
  ] as const)("%s → %s", (estado, local) => {
    expect(estadoLocalDelServidor(estado)).toBe(local);
  });
});

describe("sin versión nueva de Dexie en 3.4", () => {
  it("los estados de la novedad no cambian el esquema: sigue en v4", async () => {
    if (!db.isOpen()) await db.open();
    expect(db.verno).toBe(4);
  });
});
