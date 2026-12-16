import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";
import { consultarTelefono, leerTelefono } from "./telefono";

const autorizacion = { estado: "ACEPTADA", texto_codigo: "AUTORIZACION_REPARTIDOR", version: "1" } as const;

function cliente(respuesta: unknown | Error) {
  const GET = vi.fn(async () => {
    if (respuesta instanceof Error) throw respuesta;
    return respuesta;
  });
  return { api: { GET } as never, GET };
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await db.meta.clear();
});

describe("consultarTelefono (D-17)", () => {
  it("ACTIVO: guarda telefono y autorizacion en meta", async () => {
    const c = cliente({ data: { estado: "ACTIVO", motivo_revocacion: null, autorizacion }, response: { status: 200 } });
    expect(await consultarTelefono(c.api)).toBe("ACTIVO");
    expect(c.GET).toHaveBeenCalledWith("/api/v1/dispositivos/mio");
    expect(await leerTelefono()).toEqual({ estado: "ACTIVO", motivo_revocacion: null, autorizacion });
  });

  it("REVOCADO por REEMPLAZADO: guarda el motivo; al volver a ACTIVO se borra", async () => {
    await consultarTelefono(cliente({ data: { estado: "REVOCADO", motivo_revocacion: "REEMPLAZADO", autorizacion } }).api);
    expect(await leerTelefono()).toMatchObject({ estado: "REVOCADO", motivo_revocacion: "REEMPLAZADO" });
    await consultarTelefono(cliente({ data: { estado: "ACTIVO", motivo_revocacion: null, autorizacion } }).api);
    expect((await leerTelefono()).motivo_revocacion).toBeNull();
  });

  it("sin red no cambia lo guardado y devuelve el estado guardado", async () => {
    await db.meta.put({ clave: "telefono", valor: "REVOCADO" });
    expect(await consultarTelefono(cliente(new TypeError("Failed to fetch")).api)).toBe("REVOCADO");
    expect((await db.meta.get("telefono"))?.valor).toBe("REVOCADO");
  });

  it("con error HTTP no cambia lo guardado; sin nada guardado es DESCONOCIDO", async () => {
    expect(await consultarTelefono(cliente({ error: { title: "X" }, response: { status: 500 } }).api)).toBe("DESCONOCIDO");
    expect(await db.meta.get("telefono")).toBeUndefined();
  });
});
