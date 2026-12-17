import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { db } from "../db";
import { BORRADOR_VIGENCIA_MS, borrarBorrador, claveBorradorEntrega, guardarBorrador, leerBorrador, purgarBorradores } from "./borrador";

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.borradores.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

const hace = (ms: number) => new Date(Date.now() - ms).toISOString();

describe("borrador", () => {
  it("conserva los datos, incluidas fotos como ArrayBuffer, a nombre del usuario de la sesión", async () => {
    const foto = new Uint8Array([1, 2, 3, 4]).buffer;
    await guardarBorrador("p1", { nombre: "Ana", fotos: [foto] });
    const leido = await leerBorrador<{ nombre: string; fotos: ArrayBuffer[] }>("p1");
    expect(leido?.nombre).toBe("Ana");
    expect(leido?.fotos[0].byteLength).toBe(4);
    expect((await db.borradores.get("p1"))?.usuario_id).toBe("U1");
  });

  it("borrarBorrador lo elimina", async () => {
    await guardarBorrador("p1", { a: 1 });
    await borrarBorrador("p1");
    expect(await leerBorrador("p1")).toBeUndefined();
  });

  it("la clave de la entrega lleva la fecha de la ruta y el envío", () => {
    expect(claveBorradorEntrega("2026-12-17", "E1")).toBe("entrega:2026-12-17:E1");
  });

  it("sin usuario de la sesión no guarda", async () => {
    await db.meta.clear();
    await guardarBorrador("p1", { a: 1 });
    expect(await db.borradores.count()).toBe(0);
  });
});

describe("dueño y vigencia (CR-01)", () => {
  it("el borrador de otro usuario no se lee y se borra", async () => {
    await guardarBorrador("p1", { documento: "12345678" });
    await db.meta.put({ clave: "usuario_id", valor: "U2" });
    expect(await leerBorrador("p1")).toBeUndefined();
    expect(await db.borradores.get("p1")).toBeUndefined();
  });

  it("una fila sin dueño (versión anterior) no se lee", async () => {
    await db.borradores.put({ id: "entrega:E1", actualizado_en: new Date().toISOString(), datos: { documento: "1" } });
    expect(await leerBorrador("entrega:E1")).toBeUndefined();
    expect(await db.borradores.count()).toBe(0);
  });

  it("un borrador vencido no se lee y se borra; uno vigente sí se lee", async () => {
    await db.borradores.bulkPut([
      { id: "viejo", usuario_id: "U1", actualizado_en: hace(BORRADOR_VIGENCIA_MS + 60_000), datos: { documento: "1" } },
      { id: "nuevo", usuario_id: "U1", actualizado_en: hace(BORRADOR_VIGENCIA_MS - 60_000), datos: { documento: "2" } },
    ]);
    expect(await leerBorrador("viejo")).toBeUndefined();
    expect(await db.borradores.get("viejo")).toBeUndefined();
    expect(await leerBorrador("nuevo")).toEqual({ documento: "2" });
  });

  it("purgarBorradores borra los de otro usuario, sin dueño, vencidos y los de entrega de rutas anteriores", async () => {
    const ahora = new Date().toISOString();
    await db.borradores.bulkPut([
      { id: claveBorradorEntrega("2026-12-17", "E1"), usuario_id: "U1", actualizado_en: ahora, datos: {} },
      { id: claveBorradorEntrega("2026-12-16", "E2"), usuario_id: "U1", actualizado_en: ahora, datos: {} },
      { id: claveBorradorEntrega("2026-12-17", "E3"), usuario_id: "U2", actualizado_en: ahora, datos: {} },
      { id: "entrega:E4", actualizado_en: ahora, datos: {} },
      { id: "otro", usuario_id: "U1", actualizado_en: hace(BORRADOR_VIGENCIA_MS + 1), datos: {} },
    ]);
    await db.transaction("rw", [db.borradores, db.meta], () => purgarBorradores("2026-12-17"));
    expect(await db.borradores.toCollection().primaryKeys()).toEqual([claveBorradorEntrega("2026-12-17", "E1")]);
  });
});
