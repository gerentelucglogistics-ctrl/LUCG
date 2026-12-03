import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";
import { subirFotos } from "./subir-fotos";

const EV_OK = "00000000-0000-4000-8000-000000000001";
const EV_PEND = "00000000-0000-4000-8000-000000000002";

async function foto(id: string, evento_id: string) {
  await db.fotos_pendientes.add({ id, evento_id, clase: "foto", datos: new Uint8Array([1, 2, 3, 4]).buffer, tipo: "image/jpeg", bytes: 4, estado: "pendiente" });
}

function simulados(opciones: { putOk?: boolean; putStatus?: number; patchEstado?: string } = {}) {
  const POST = vi.fn(async (_r: string, init: { body: { fotos: { id: string }[] } }) => ({
    data: { fotos: init.body.fotos.map((f) => ({ id: f.id, estado: "PENDIENTE", url: `https://storage.local/firmada/${f.id}` })) },
    response: { status: 200, ok: true },
  }));
  const PATCH = vi.fn(async () => ({ data: { estado: opciones.patchEstado ?? "SUBIDA" }, response: { status: 200, ok: true } }));
  const putStatus = opciones.putStatus ?? (opciones.putOk === false ? 500 : 200);
  const subir = vi.fn(async () => ({ ok: putStatus < 300, status: putStatus }));
  return { POST, PATCH, subir, deps: { api: { POST, PATCH } as never, subir: subir as never } };
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear()]);
  await db.eventos_pendientes.add({ id: EV_PEND, tipo: "ENTREGA", envio_ref: "LUCG-PRUEBA-01", hora_dispositivo: "2026-12-03T12:00:00Z", payload: {}, estado: "pendiente", intentos: 0 });
});

describe("subirFotos", () => {
  it("sube la foto de un evento ya aceptado: URL, PUT image/jpeg, PATCH y libera los datos", async () => {
    await foto("f1", EV_OK);
    const s = simulados();
    expect(await subirFotos(s.deps)).toBe(1);
    expect(s.POST).toHaveBeenCalledTimes(1);
    const [ruta, init] = s.POST.mock.calls[0] as unknown as [string, { body: { fotos: { id: string; evento_id: string; bytes: number }[] }; params: { header: Record<string, string> } }];
    expect(ruta).toBe("/api/v1/prueba-campo/fotos/urls");
    expect(init.body.fotos).toEqual([{ id: "f1", evento_id: EV_OK, bytes: 4 }]);
    expect(init.params.header["Idempotency-Key"]).toBeTruthy();
    const [url, put] = s.subir.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("https://storage.local/firmada/f1");
    expect(put.method).toBe("PUT");
    expect((put.headers as Record<string, string>)["Content-Type"]).toBe("image/jpeg");
    expect((put.body as ArrayBuffer).byteLength).toBe(4);
    expect(s.PATCH).toHaveBeenCalledTimes(1);
    const f = await db.fotos_pendientes.get("f1");
    expect(f?.estado).toBe("subida");
    expect(f?.datos.byteLength).toBe(0);
  });

  it("la foto de un evento que sigue pendiente no se sube ni se pide URL", async () => {
    await foto("f2", EV_PEND);
    const s = simulados();
    expect(await subirFotos(s.deps)).toBe(0);
    expect(s.POST).not.toHaveBeenCalled();
    expect((await db.fotos_pendientes.get("f2"))?.estado).toBe("pendiente");
  });

  it("si el PUT falla la foto sigue pendiente con sus datos y no se confirma", async () => {
    await foto("f3", EV_OK);
    const s = simulados({ putOk: false });
    expect(await subirFotos(s.deps)).toBe(0);
    expect(s.PATCH).not.toHaveBeenCalled();
    const f = await db.fotos_pendientes.get("f3");
    expect(f?.estado).toBe("pendiente");
    expect(f?.datos.byteLength).toBe(4);
  });

  it("si el PATCH no responde SUBIDA no se marca ni se liberan los datos", async () => {
    await foto("f4", EV_OK);
    const s = simulados({ patchEstado: "OTRO" });
    expect(await subirFotos(s.deps)).toBe(0);
    const f = await db.fotos_pendientes.get("f4");
    expect(f?.estado).toBe("pendiente");
    expect(f?.datos.byteLength).toBe(4);
  });

  it("un error de red en el PUT no lanza y deja la foto pendiente", async () => {
    await foto("f5", EV_OK);
    const s = simulados();
    s.subir.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await subirFotos(s.deps)).toBe(0);
    expect((await db.fotos_pendientes.get("f5"))?.datos.byteLength).toBe(4);
  });

  it.each([400, 409])("si Storage ya tiene el objeto (PUT %i, Duplicate) se confirma igual y la foto no queda bloqueada", async (status) => {
    await foto("f6", EV_OK);
    const s = simulados({ putStatus: status });
    expect(await subirFotos(s.deps)).toBe(1);
    expect(s.PATCH).toHaveBeenCalledTimes(1);
    expect((await db.fotos_pendientes.get("f6"))?.estado).toBe("subida");
  });

  it("si el objeto no estaba y el PATCH responde 409 FOTO_NO_SUBIDA la foto sigue pendiente con sus datos", async () => {
    await foto("f7", EV_OK);
    const s = simulados({ putStatus: 400 });
    s.PATCH.mockResolvedValueOnce({ data: undefined, response: { status: 409, ok: false } } as never);
    expect(await subirFotos(s.deps)).toBe(0);
    const f = await db.fotos_pendientes.get("f7");
    expect(f?.estado).toBe("pendiente");
    expect(f?.datos.byteLength).toBe(4);
  });
});
