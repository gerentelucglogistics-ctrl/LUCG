import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import { db } from "../db";
import { borrarBorrador, guardarBorrador, leerBorrador } from "./borrador";

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await db.borradores.clear();
});

describe("borrador", () => {
  it("conserva los datos, incluidas fotos como ArrayBuffer", async () => {
    const foto = new Uint8Array([1, 2, 3, 4]).buffer;
    await guardarBorrador("p1", { nombre: "Ana", fotos: [foto] });
    const leido = await leerBorrador<{ nombre: string; fotos: ArrayBuffer[] }>("p1");
    expect(leido?.nombre).toBe("Ana");
    expect(leido?.fotos[0].byteLength).toBe(4);
  });

  it("borrarBorrador lo elimina", async () => {
    await guardarBorrador("p1", { a: 1 });
    await borrarBorrador("p1");
    expect(await leerBorrador("p1")).toBeUndefined();
  });
});
