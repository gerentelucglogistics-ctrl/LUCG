import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db, type EventoPendiente, type FotoPendiente } from "../db";
import { crearSubidorEvidencias } from "./evidencias";

type Init = { params: { path: { evidencia_id: string }; header: Record<string, string> }; bodySerializer: () => FormData; signal?: AbortSignal };
type Respuesta = { status: number; title?: string } | Error;

function foto(id: string, extra: Partial<FotoPendiente> = {}): FotoPendiente {
  const datos = new Uint8Array([0xff, 0xd8, 0xff, 0x01]).buffer;
  return { id, usuario_id: "U1", entrega_id: "ENT1", clase: "FOTO", sha256: "ab", bytes: datos.byteLength, datos, tipo: "image/jpeg", estado: "pendiente", ...extra };
}

function entrega(id: string, estado: EventoPendiente["estado"], extra: Partial<EventoPendiente> = {}): EventoPendiente {
  return { id, usuario_id: "U1", tipo: "ENTREGA", fecha: "2026-12-17", seq: 1, hora_dispositivo: "2026-12-17T15:00:00Z", payload: {}, guia: "G", codigo_mostrado: "G-01", estado, intentos: 0, ...extra };
}

/** Cliente simulado con la forma de openapi-fetch; `responder` decide por id de evidencia. */
function cliente(responder: (id: string) => Respuesta = () => ({ status: 200 })) {
  const POST = vi.fn(async (_ruta: string, init: Init) => {
    const id = init.params.path.evidencia_id;
    const r = responder(id);
    if (r instanceof Error) throw r;
    return r.status === 200
      ? { data: { evidencia_id: id, subida_en: "2026-12-17T15:01:00Z" }, response: { status: 200 } }
      : { error: { title: r.title ?? `HTTP ${r.status}` }, response: { status: r.status } };
  });
  return { POST, s: crearSubidorEvidencias({ api: { POST } as never }) };
}

const llamadas = (POST: ReturnType<typeof cliente>["POST"]) => POST.mock.calls as unknown as [string, Init][];

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.fotos_pendientes.clear(), db.eventos_pendientes.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

describe("subirEvidencias (D-20)", () => {
  it.each(["pendiente", "enviando", "rechazado"] as const)("con la ENTREGA %s en la cola sus fotos no se suben", async (estado) => {
    await db.eventos_pendientes.add(entrega("ENT1", estado));
    await db.fotos_pendientes.add(foto("F1"));
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 1, errores: 0 });
    expect(c.POST).not.toHaveBeenCalled();
    expect(await db.fotos_pendientes.get("F1")).toBeDefined();
  });

  it("con la ENTREGA fuera de la cola sube cada foto con Idempotency-Key = id y archivo JPEG; con 200 la borra", async () => {
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2", { clase: "FIRMA" })]);
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 2, pendientes: 0, errores: 0 });
    const [[ruta, init]] = llamadas(c.POST);
    expect(ruta).toBe("/api/v1/evidencias/{evidencia_id}");
    expect(init.params.path.evidencia_id).toBe("F1");
    expect(init.params.header["Idempotency-Key"]).toBe("F1");
    expect(init.signal).toBeInstanceOf(AbortSignal);
    const archivo = init.bodySerializer().get("archivo") as Blob;
    expect(archivo).toBeInstanceOf(Blob);
    expect(archivo.type).toBe("image/jpeg");
    expect(new Uint8Array(await archivo.arrayBuffer())).toEqual(new Uint8Array([0xff, 0xd8, 0xff, 0x01]));
    expect(await db.fotos_pendientes.count()).toBe(0);
  });

  it.each([
    ["404 EVIDENCIA_NO_DECLARADA", { status: 404, title: "EVIDENCIA_NO_DECLARADA" }],
    ["503", { status: 503 }],
    ["401", { status: 401 }],
  ])("%s: la foto sigue pendiente con sus datos y no cuenta como error", async (_caso, r) => {
    await db.fotos_pendientes.add(foto("F1"));
    const c = cliente(() => r);
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 1, errores: 0 });
    const fila = await db.fotos_pendientes.get("F1");
    expect(fila?.estado).toBe("pendiente");
    expect(fila?.datos.byteLength).toBe(4);
  });

  it("sin red: la foto sigue y el resto espera al siguiente ciclo", async () => {
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2")]);
    const c = cliente(() => new TypeError("Failed to fetch"));
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 2, errores: 0 });
    expect(c.POST).toHaveBeenCalledTimes(1);
    expect(await db.fotos_pendientes.count()).toBe(2);
  });

  it.each([
    ["422 EVIDENCIA_DISTINTA", { status: 422, title: "EVIDENCIA_DISTINTA" }],
    ["403 EVIDENCIA_DE_OTRO", { status: 403, title: "EVIDENCIA_DE_OTRO" }],
    ["413", { status: 413 }],
  ])("%s: la foto queda rechazada con su motivo y no se vuelve a subir; las demás siguen (WR-04)", async (_caso, r) => {
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2")]);
    const c = cliente((id) => (id === "F1" ? r : { status: 200 }));
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 1, pendientes: 0, errores: 1 });
    const f1 = await db.fotos_pendientes.get("F1");
    expect(f1).toMatchObject({ estado: "rechazada", motivo: "title" in r && r.title ? r.title : `HTTP ${r.status}` });
    expect(f1?.datos.byteLength).toBe(4); // los bytes se quedan hasta que el repartidor lo vea
    expect(await db.fotos_pendientes.get("F2")).toBeUndefined();
    // El siguiente ciclo no la vuelve a mandar.
    c.POST.mockClear();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 0, errores: 0 });
    expect(c.POST).not.toHaveBeenCalled();
  });

  it("las fotos de otro usuario no se suben ni se cuentan", async () => {
    await db.fotos_pendientes.bulkAdd([foto("F1", { usuario_id: "U2" }), foto("F2")]);
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 1, pendientes: 0, errores: 0 });
    expect(llamadas(c.POST).map(([, i]) => i.params.path.evidencia_id)).toEqual(["F2"]);
    expect(await db.fotos_pendientes.get("F1")).toBeDefined();
  });

  it("sin usuario de sesión no sube nada", async () => {
    await db.meta.clear();
    await db.fotos_pendientes.add(foto("F1"));
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 0, errores: 0 });
    expect(c.POST).not.toHaveBeenCalled();
  });

  it("dos llamadas simultáneas suben cada foto una sola vez (single-flight)", async () => {
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2")]);
    const c = cliente();
    const [a, b] = await Promise.all([c.s.subirEvidencias(), c.s.subirEvidencias()]);
    expect(a).toBe(b);
    expect(c.POST).toHaveBeenCalledTimes(2);
    await c.s.subirEvidencias();
    expect(c.POST).toHaveBeenCalledTimes(2);
  });
});

describe("rechazo que fue a la bandeja del coordinador (3.5, D-09, Pitfall 12)", () => {
  it("conflicto: las fotos de una ENTREGA rechazada con conflicto suben y se borran con el 200", async () => {
    await db.eventos_pendientes.add(entrega("ENT1", "rechazado", { conflicto: true, visto: false }));
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2", { clase: "FIRMA" })]);
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 2, pendientes: 0, errores: 0 });
    expect(llamadas(c.POST).map(([, i]) => i.params.path.evidencia_id).sort()).toEqual(["F1", "F2"]);
    expect(await db.fotos_pendientes.count()).toBe(0);
    // El ítem sigue en la cola hasta que el repartidor lo vea: subir sus fotos no lo toca.
    expect(await db.eventos_pendientes.get("ENT1")).toMatchObject({ estado: "rechazado", conflicto: true });
  });

  it("conflicto: las fotos de una NOVEDAD rechazada con conflicto también suben", async () => {
    await db.eventos_pendientes.add(entrega("NOV1", "rechazado", { tipo: "NOVEDAD", conflicto: true }));
    await db.fotos_pendientes.add(foto("F1", { entrega_id: "NOV1" }));
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 1, pendientes: 0, errores: 0 });
  });

  it.each([
    ["rechazada sin conflicto", entrega("ENT1", "rechazado", { conflicto: false })],
    ["rechazada sin el campo (antes de 3.5)", entrega("ENT1", "rechazado")],
    ["pendiente", entrega("ENT1", "pendiente")],
    ["enviando", entrega("ENT1", "enviando")],
  ])("conflicto: con la ENTREGA %s sus fotos se retienen (T-3.3-55)", async (_caso, item) => {
    await db.eventos_pendientes.add(item);
    await db.fotos_pendientes.add(foto("F1"));
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 1, errores: 0 });
    expect(c.POST).not.toHaveBeenCalled();
  });

  it("conflicto: borrar de la cola el rechazado (visto) no borra sus fotos; suben en la siguiente pasada (Pitfall 12)", async () => {
    await db.eventos_pendientes.add(entrega("ENT1", "rechazado", { conflicto: true }));
    await db.fotos_pendientes.bulkAdd([foto("F1"), foto("F2")]);
    // Primera pasada sin red: nada sube.
    const sinRed = cliente(() => new TypeError("Failed to fetch"));
    expect(await sinRed.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 2, errores: 0 });
    // El repartidor lo vio y el ítem sale de la cola.
    await db.eventos_pendientes.update("ENT1", { visto: true });
    await db.eventos_pendientes.delete("ENT1");
    expect(await db.fotos_pendientes.count()).toBe(2);
    const c = cliente();
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 2, pendientes: 0, errores: 0 });
    expect(await db.fotos_pendientes.count()).toBe(0);
  });

  it("conflicto: un 422 al subir la foto de un rechazado con conflicto se comporta como en 3.3 (queda rechazada)", async () => {
    await db.eventos_pendientes.add(entrega("ENT1", "rechazado", { conflicto: true }));
    await db.fotos_pendientes.add(foto("F1"));
    const c = cliente(() => ({ status: 422, title: "EVIDENCIA_DISTINTA" }));
    expect(await c.s.subirEvidencias()).toEqual({ subidas: 0, pendientes: 0, errores: 1 });
    expect(await db.fotos_pendientes.get("F1")).toMatchObject({ estado: "rechazada", motivo: "EVIDENCIA_DISTINTA" });
  });
});
