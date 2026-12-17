import "fake-indexeddb/auto";
import Dexie from "dexie";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db, type FotoPendiente } from "../db";
import { conReintento, escribirFoto, guardarEvento } from "./almacen";

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear()]);
});
afterEach(() => vi.restoreAllMocks());

const foto = (id: string, datos: ArrayBuffer): FotoPendiente => ({
  id,
  usuario_id: "U1",
  entrega_id: "E1",
  clase: "FOTO",
  sha256: "0".repeat(64),
  bytes: datos.byteLength,
  datos,
  tipo: "image/jpeg",
  estado: "pendiente",
});

describe("escribirFoto", () => {
  it("crea la fila con sus bytes, usuario y entrega", async () => {
    await escribirFoto(foto("f1", new Uint8Array(1000).buffer));
    expect(await db.fotos_pendientes.get("f1")).toMatchObject({ bytes: 1000, usuario_id: "U1", entrega_id: "E1", estado: "pendiente" });
    expect((await db.fotos_pendientes.get("f1"))?.datos.byteLength).toBe(1000);
  });
  it("nunca sobrescribe: el mismo id otra vez falla", async () => {
    await escribirFoto(foto("f1", new ArrayBuffer(10)));
    await expect(escribirFoto(foto("f1", new ArrayBuffer(10)))).rejects.toThrow();
    expect(await db.fotos_pendientes.count()).toBe(1);
  });
  it("lanza FOTO_NO_GUARDADA si la relectura difiere", async () => {
    vi.spyOn(db.fotos_pendientes, "get").mockResolvedValue({ datos: new ArrayBuffer(5) } as never);
    await expect(escribirFoto(foto("f2", new ArrayBuffer(1000)))).rejects.toThrow("FOTO_NO_GUARDADA");
  });
});

describe("conReintento", () => {
  it("reintenta una vez ante DatabaseClosedError", async () => {
    const fn = vi.fn().mockRejectedValueOnce(new Dexie.DatabaseClosedError()).mockResolvedValueOnce("ok");
    await expect(conReintento(fn)).resolves.toBe("ok");
    expect(fn).toHaveBeenCalledTimes(2);
  });
  it("propaga otros errores sin reintentar", async () => {
    const fn = vi.fn().mockRejectedValue(new Error("otro"));
    await expect(conReintento(fn)).rejects.toThrow("otro");
    expect(fn).toHaveBeenCalledTimes(1);
  });
});

describe("guardarEvento", () => {
  it("crea la fila pendiente con intentos 0", async () => {
    await guardarEvento({ id: "e2", usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-16", seq: 1, hora_dispositivo: "h", payload: {}, guia: "G", codigo_mostrado: "C" });
    const f = await db.eventos_pendientes.get("e2");
    expect(f?.estado).toBe("pendiente");
    expect(f?.intentos).toBe(0);
  });
});
