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

describe("migración v1 a v2", () => {
  it("conserva la fila de v1 y crea las tablas nuevas", async () => {
    db.close();
    await Dexie.delete("lucg-driver");
    const v1 = new Dexie("lucg-driver");
    v1.version(1).stores({ ruta: "id, version", eventos_pendientes: "id, estado, hora_dispositivo", fotos_pendientes: "id, evento_id, estado" });
    await v1.open();
    await v1.table("eventos_pendientes").add({ id: "e1", tipo: "X", envio_ref: "LUCG-PRUEBA-01", hora_dispositivo: "h", payload: {}, estado: "pendiente", intentos: 0 });
    v1.close();
    await db.open();
    expect(await db.eventos_pendientes.get("e1")).toBeDefined();
    expect(db.tables.map((t) => t.name)).toEqual(expect.arrayContaining(["bultos", "borradores", "pasos_prueba", "eventos_enviados"]));
  });
});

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
    await guardarEvento({ id: "e2", tipo: "ENTREGA", envio_ref: "LUCG-PRUEBA-01", hora_dispositivo: "h", payload: {} });
    const f = await db.eventos_pendientes.get("e2");
    expect(f?.estado).toBe("pendiente");
    expect(f?.intentos).toBe(0);
  });
});
