import "fake-indexeddb/auto";
import Dexie from "dexie";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";
import { conReintento, guardarEvento, guardarFoto } from "./almacen";

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear()]);
});
afterEach(() => vi.restoreAllMocks());

describe("guardarFoto", () => {
  it("crea fila nueva con bytes y estado", async () => {
    const datos = new Uint8Array(1000).buffer;
    const id = await guardarFoto({ evento_id: "e1", clase: "foto", datos });
    const fila = await db.fotos_pendientes.get(id);
    expect(fila?.bytes).toBe(1000);
    expect(fila?.estado).toBe("pendiente");
  });
  it("dos llamadas con los mismos datos crean dos filas", async () => {
    const datos = new Uint8Array(10).buffer;
    const a = await guardarFoto({ evento_id: "e1", clase: "foto", datos });
    const b = await guardarFoto({ evento_id: "e1", clase: "foto", datos });
    expect(a).not.toBe(b);
    expect(await db.fotos_pendientes.count()).toBe(2);
  });
  it("lanza FOTO_NO_GUARDADA si la relectura difiere", async () => {
    vi.spyOn(db.fotos_pendientes, "get").mockResolvedValue({ datos: new ArrayBuffer(5) } as never);
    await expect(guardarFoto({ evento_id: "e1", clase: "foto", datos: new ArrayBuffer(1000) })).rejects.toThrow("FOTO_NO_GUARDADA");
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
