import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db, type BultoRuta, type EventoPendiente } from "../db";
import { crearSincronizador } from "./sync";

type Item = { id: string; hora_dispositivo: string };
type Llamada = [string, { body: { lote_id: string; items: Item[] }; params: { header: Record<string, string> }; signal?: AbortSignal }];

function evento(n: number, extra: Partial<EventoPendiente> = {}): EventoPendiente {
  const hora = new Date(Date.UTC(2026, 11, 3, 12, 0, n)).toISOString();
  return { id: `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`, usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-03", seq: n, hora_dispositivo: hora, payload: { bulto_id: `b${n}` }, guia: "LUCG000000123", codigo_mostrado: "LUCG000000123-01", estado: "pendiente", intentos: 0, ...extra };
}

const bultoRuta = (bulto_id: string): BultoRuta => ({ bulto_id, fecha: "2026-12-03", envio_id: "E1", guia: "LUCG000000123", codigo_mostrado: "LUCG000000123-01", posicion: "1 de 1", estado: "ASIGNADO", estado_local: "recibido_pendiente" });

/** Cliente simulado con la forma de openapi-fetch: { data, error, response }. */
function clienteSimulado(responder?: (cuerpo: { lote_id: string; items: Item[] }) => { status: number; items?: { id: string; resultado: string; motivo?: string }[]; error?: unknown } | Error) {
  const POST = vi.fn(async (ruta: string, init: Llamada[1]) => {
    if (ruta !== "/api/v1/sync/eventos") return { data: { fotos: [] }, response: { status: 200, ok: true } };
    const r = responder ? responder(init.body) : { status: 200 };
    if (r instanceof Error) throw r;
    const items = r.items ?? init.body.items.map((i) => ({ id: i.id, resultado: "aceptado" }));
    return r.status === 200
      ? { data: { lote_id: init.body.lote_id, items }, response: { status: 200, ok: true } }
      : { error: r.error ?? { detail: "x" }, response: { status: r.status, ok: false } };
  });
  const PATCH = vi.fn();
  return { api: { POST, PATCH } as never, POST };
}

function crear(c: ReturnType<typeof clienteSimulado>, refrescarSesion = vi.fn(async () => {})) {
  return { refrescarSesion, s: crearSincronizador({ api: c.api, refrescarSesion, ahora: () => new Date("2026-12-03T20:00:00Z") }) };
}

function llamadasEventos(c: ReturnType<typeof clienteSimulado>): Llamada[] {
  return (c.POST.mock.calls as unknown as Llamada[]).filter((l) => l[0] === "/api/v1/sync/eventos");
}

beforeEach(async () => {
  const memoria = new Map<string, string>();
  vi.stubGlobal("localStorage", { getItem: (k: string) => memoria.get(k) ?? null, setItem: (k: string, v: string) => void memoria.set(k, v) });
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.eventos_enviados.clear(), db.meta.clear(), db.bultos_ruta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});

describe("contrato /sync/eventos (D-13)", () => {
  it("cuerpo {lote_id, items: [{id, tipo, hora_dispositivo, payload}]} con Idempotency-Key = lote_id y sin dispositivo ni usuario", async () => {
    await db.eventos_pendientes.add(evento(1));
    const c = clienteSimulado();
    await crear(c).s.sincronizar();
    const [[ruta, init]] = llamadasEventos(c);
    expect(ruta).toBe("/api/v1/sync/eventos");
    expect(Object.keys(init.body).sort()).toEqual(["items", "lote_id"]);
    expect(init.body.items).toEqual([{ id: evento(1).id, tipo: "CUSTODIA_REPARTIDOR", hora_dispositivo: evento(1).hora_dispositivo, payload: { bulto_id: "b1" } }]);
    expect(init.params.header["Idempotency-Key"]).toBe(init.body.lote_id);
  });
});

describe("cola por usuario (D-02, D-04)", () => {
  it("solo sube los ítems del usuario de la sesión; los de otro siguen pendientes sin lote_id", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2), evento(3, { usuario_id: "U2" })]);
    await db.meta.put({ clave: "usuario_id", valor: "U2" });
    const c = clienteSimulado();
    const r = await crear(c).s.sincronizar();
    const llamadas = llamadasEventos(c);
    expect(llamadas).toHaveLength(1);
    expect(llamadas[0][1].body.items.map((i) => i.id)).toEqual([evento(3).id]);
    expect(r.enviados).toBe(1);
    const quedan = await db.eventos_pendientes.toArray();
    expect(quedan.map((f) => f.id).sort()).toEqual([evento(1).id, evento(2).id]);
    expect(quedan.every((f) => f.usuario_id === "U1" && f.estado === "pendiente" && f.lote_id === undefined)).toBe(true);
  });

  it("sin usuario de sesión guardado no sube nada", async () => {
    await db.eventos_pendientes.add(evento(1));
    await db.meta.delete("usuario_id");
    const c = clienteSimulado();
    await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(0);
    expect((await db.eventos_pendientes.get(evento(1).id))?.estado).toBe("pendiente");
  });
});

describe("sincronizar", () => {
  it("120 pendientes desordenados salen en 3 lotes (50, 50, 20) cronológicos con lote_id guardado antes y como Idempotency-Key", async () => {
    const n = Array.from({ length: 120 }, (_, i) => i + 1).sort(() => 0.5 - Math.random());
    await db.eventos_pendientes.bulkAdd(n.map((i) => evento(i)));
    const c = clienteSimulado((cuerpo) => {
      // el lote_id ya está guardado en las filas antes del POST
      return { status: 200, items: cuerpo.items.map((i) => ({ id: i.id, resultado: "aceptado" })) };
    });
    let guardadoAntes = false;
    const original = c.POST.getMockImplementation()!;
    c.POST.mockImplementation(async (ruta, init) => {
      const fila = await db.eventos_pendientes.get(init.body.items[0].id);
      guardadoAntes = fila?.lote_id === init.body.lote_id && fila?.estado === "enviando";
      return original(ruta, init);
    });
    const { s } = crear(c);
    const r = await s.sincronizar();
    const llamadas = llamadasEventos(c);
    expect(llamadas.map((l) => l[1].body.items.length)).toEqual([50, 50, 20]);
    const horas = llamadas.flatMap((l) => l[1].body.items.map((i) => i.hora_dispositivo));
    expect(horas).toEqual([...horas].sort());
    for (const l of llamadas) {
      expect(l[1].params.header["Idempotency-Key"]).toBe(l[1].body.lote_id);
      expect(l[1].signal).toBeDefined();
    }
    expect(new Set(llamadas.map((l) => l[1].body.lote_id)).size).toBe(3);
    expect(guardadoAntes).toBe(true);
    expect(r).toMatchObject({ enviados: 120, aceptados: 120, sinRed: false });
    expect(await db.eventos_pendientes.count()).toBe(0);
  });

  it("respuesta mixta: aceptado y duplicado se borran y copian a enviados; rechazado queda con su motivo", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2), evento(3)]);
    await db.bultos_ruta.bulkAdd([1, 2, 3].map((n) => bultoRuta(`b${n}`)));
    const [a, b, d] = [evento(1).id, evento(2).id, evento(3).id];
    const c = clienteSimulado(() => ({ status: 200, items: [{ id: a, resultado: "aceptado" }, { id: b, resultado: "duplicado" }, { id: d, resultado: "rechazado", motivo: "NO_EN_TU_HOJA" }] }));
    const r = await crear(c).s.sincronizar();
    expect(r).toMatchObject({ aceptados: 1, duplicados: 1, rechazados: 1 });
    const quedan = await db.eventos_pendientes.toArray();
    expect(quedan).toHaveLength(1);
    expect(quedan[0]).toMatchObject({ id: d, estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: false });
    // WR-02: el rechazado vuelve al estado del servidor (ASIGNADO → por recibir): se puede volver a escanear.
    expect((await db.bultos_ruta.toArray()).map((b) => [b.bulto_id, b.estado_local])).toEqual([["b1", "recibido"], ["b2", "recibido"], ["b3", "por_recibir"]]);
    expect((await db.eventos_enviados.toArray()).map((e) => e.id).sort()).toEqual([a, b]);
    // un rechazado no se vuelve a enviar
    await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(1);
  });

  it("rechazo por ítem (WR-02): un bulto que el servidor ya tiene en poder del repartidor queda «recibido»", async () => {
    await db.eventos_pendientes.add(evento(1));
    await db.bultos_ruta.add({ ...bultoRuta("b1"), estado: "EN_PODER_REPARTIDOR" });
    const c = clienteSimulado((cuerpo) => ({ status: 200, items: cuerpo.items.map((i) => ({ id: i.id, resultado: "rechazado", motivo: "HOJA_CERRADA" })) }));
    await crear(c).s.sincronizar();
    expect((await db.bultos_ruta.get("b1"))?.estado_local).toBe("recibido");
  });

  it("rechazo por ítem (WR-02): si otra recepción del mismo bulto sigue por subir, el bulto sigue «recibido (pendiente)»", async () => {
    // e1 se rechaza; e2 (mismo bulto, de otro lote) sigue pendiente porque el servidor no respondió por él.
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2, { payload: { bulto_id: "b1" } })]);
    await db.bultos_ruta.add(bultoRuta("b1"));
    const c = clienteSimulado(() => ({ status: 200, items: [{ id: evento(1).id, resultado: "rechazado", motivo: "NO_EN_TU_HOJA" }] }));
    await crear(c).s.sincronizar();
    expect((await db.eventos_pendientes.get(evento(2).id))?.estado).toBe("pendiente");
    expect((await db.bultos_ruta.get("b1"))?.estado_local).toBe("recibido_pendiente");
  });

  it("error de red: vuelve a pendiente con el mismo lote_id y el siguiente intento reusa lote_id y clave", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2)]);
    let falla = true;
    const c = clienteSimulado(() => (falla ? new TypeError("Failed to fetch") : { status: 200 }));
    const { s } = crear(c);
    const r1 = await s.sincronizar();
    expect(r1.sinRed).toBe(true);
    const filas = await db.eventos_pendientes.toArray();
    expect(filas.every((f) => f.estado === "pendiente" && f.intentos === 1)).toBe(true);
    const lote = filas[0].lote_id;
    expect(lote).toBeTruthy();
    expect(new Set(filas.map((f) => f.lote_id)).size).toBe(1);
    falla = false;
    await s.sincronizar();
    const [primera, segunda] = llamadasEventos(c);
    expect(segunda[1].body.lote_id).toBe(lote);
    expect(segunda[1].params.header["Idempotency-Key"]).toBe(primera[1].params.header["Idempotency-Key"]);
    expect(await db.eventos_pendientes.count()).toBe(0);
  });

  it("401: refresca la sesión una vez, no borra nada y deja el lote pendiente", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2)]);
    const c = clienteSimulado(() => ({ status: 401 }));
    const { s, refrescarSesion } = crear(c);
    const r = await s.sincronizar();
    expect(refrescarSesion).toHaveBeenCalledTimes(1);
    expect(r.sinRed).toBe(false);
    const filas = await db.eventos_pendientes.toArray();
    expect(filas).toHaveLength(2);
    expect(filas.every((f) => f.estado === "pendiente")).toBe(true);
  });

  it.each([
    [422, { title: "LOTE_FUERA_DE_ORDEN", status: 422 }, "LOTE_FUERA_DE_ORDEN"],
    [422, { detail: [{ msg: "El payload supera 8192 bytes" }] }, "HTTP 422"],
    [403, { detail: "Forbidden" }, "HTTP 403"],
  ])("%i permanente: el lote queda rechazado con el código como motivo y la cola sigue con el siguiente lote", async (status, error, motivo) => {
    await db.eventos_pendientes.bulkAdd(Array.from({ length: 51 }, (_, i) => evento(i + 1)));
    let primera = true;
    const c = clienteSimulado(() => {
      if (!primera) return { status: 200 };
      primera = false;
      return { status, error };
    });
    const r = await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(2);
    expect(r).toMatchObject({ enviados: 51, rechazados: 50, aceptados: 1 });
    const filas = await db.eventos_pendientes.toArray();
    expect(filas).toHaveLength(50);
    expect(filas.every((f) => f.estado === "rechazado" && f.motivo === motivo)).toBe(true);
  });

  it.each([500, 503, 408, 429])("%i transitorio: el lote vuelve a pendiente y la cola se detiene", async (status) => {
    await db.eventos_pendientes.bulkAdd(Array.from({ length: 51 }, (_, i) => evento(i + 1)));
    const c = clienteSimulado(() => ({ status }));
    const r = await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(1);
    expect(r.rechazados).toBe(0);
    const filas = await db.eventos_pendientes.toArray();
    expect(filas.every((f) => f.estado === "pendiente")).toBe(true);
  });

  it("dos llamadas simultáneas producen un solo envío (single-flight)", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1)]);
    const c = clienteSimulado();
    const { s } = crear(c);
    const [r1, r2] = await Promise.all([s.sincronizar(), s.sincronizar()]);
    expect(llamadasEventos(c)).toHaveLength(1);
    expect(r1).toEqual(r2);
  });

  it("eventos_enviados conserva como máximo 50 (los más recientes)", async () => {
    await db.eventos_pendientes.bulkAdd(Array.from({ length: 60 }, (_, i) => evento(i + 1)));
    await crear(clienteSimulado()).s.sincronizar();
    const enviados = await db.eventos_enviados.toArray();
    expect(enviados).toHaveLength(50);
    const horas = enviados.map((e) => e.hora_dispositivo).sort();
    expect(horas[0]).toBe(evento(11).hora_dispositivo);
  });
});

describe("reenviarUltimos (D-14)", () => {
  it("con 15 enviados desordenados manda los 10 más recientes en orden ascendente con lote nuevo y no modifica la cola", async () => {
    const orden = Array.from({ length: 15 }, (_, i) => i + 1).sort(() => 0.5 - Math.random());
    await db.eventos_enviados.bulkAdd(orden.map((i) => ({ ...evento(i), estado: "aceptado" as const, enviado_en: "2026-12-03T19:00:00Z" })));
    const c = clienteSimulado((cuerpo) => ({ status: 200, items: cuerpo.items.map((i) => ({ id: i.id, resultado: "duplicado" })) }));
    const r = await crear(c).s.reenviarUltimos(10);
    expect(r).toEqual({ aceptado: 0, duplicado: 10, rechazado: 0 });
    const [llamada] = llamadasEventos(c);
    const ids = llamada[1].body.items.map((i) => i.id);
    expect(ids).toEqual(Array.from({ length: 10 }, (_, i) => evento(i + 6).id));
    expect(llamada[1].params.header["Idempotency-Key"]).toBe(llamada[1].body.lote_id);
    expect(await db.eventos_enviados.count()).toBe(15);
    expect(await db.eventos_pendientes.count()).toBe(0);
  });
});

describe("orden por creación y errores de lote (D-13, Pitfalls 4, 5, 7)", () => {
  it("arma el lote por seq aunque las horas del dispositivo estén desordenadas", async () => {
    await db.eventos_pendientes.bulkAdd([
      evento(3, { hora_dispositivo: "2026-12-03T08:00:00.000Z" }),
      evento(1, { hora_dispositivo: "2026-12-03T12:00:00.000Z" }),
      evento(2, { hora_dispositivo: "2026-12-03T06:00:00.000Z" }),
    ]);
    const c = clienteSimulado();
    await crear(c).s.sincronizar();
    expect(llamadasEventos(c)[0][1].body.items.map((i) => i.id)).toEqual([evento(1).id, evento(2).id, evento(3).id]);
  });

  it.each([
    [403, "DISPOSITIVO_REVOCADO", "REVOCADO"],
    [403, "DISPOSITIVO_NO_REGISTRADO", "NO_REGISTRADO"],
    [409, "SESION_REVOCADA", "SESION_REVOCADA"],
  ])("%i %s: la cola vuelve a pendiente intacta y meta.telefono = %s", async (status, title, estado) => {
    await db.eventos_pendientes.bulkAdd(Array.from({ length: 51 }, (_, i) => evento(i + 1)));
    const c = clienteSimulado(() => ({ status, error: { title, status } }));
    const r = await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(1);
    expect(r).toMatchObject({ enviados: 0, rechazados: 0 });
    const filas = await db.eventos_pendientes.toArray();
    expect(filas).toHaveLength(51);
    expect(filas.every((f) => f.estado === "pendiente" && f.motivo === undefined)).toBe(true);
    expect((await db.meta.get("telefono"))?.valor).toBe(estado);
  });

  it("422 IDEMPOTENCY_KEY_REUTILIZADA: reintenta una vez con otro lote_id y aplica la respuesta", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1, { lote_id: "lote-viejo" }), evento(2, { lote_id: "lote-viejo" })]);
    let primera = true;
    const c = clienteSimulado(() => {
      if (!primera) return { status: 200 };
      primera = false;
      return { status: 422, error: { title: "IDEMPOTENCY_KEY_REUTILIZADA", status: 422 } };
    });
    const r = await crear(c).s.sincronizar();
    const [l1, l2] = llamadasEventos(c);
    expect(l1[1].body.lote_id).toBe("lote-viejo");
    expect(l2[1].body.lote_id).not.toBe("lote-viejo");
    expect(l2[1].params.header["Idempotency-Key"]).toBe(l2[1].body.lote_id);
    expect(r).toMatchObject({ aceptados: 2, rechazados: 0 });
    expect(await db.eventos_pendientes.count()).toBe(0);
  });

  it("422 IDEMPOTENCY_KEY_REUTILIZADA repetido: reintenta una sola vez y nunca marca rechazado", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2)]);
    const c = clienteSimulado(() => ({ status: 422, error: { title: "IDEMPOTENCY_KEY_REUTILIZADA", status: 422 } }));
    const r = await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(2);
    expect(r.rechazados).toBe(0);
    const filas = await db.eventos_pendientes.toArray();
    expect(filas.every((f) => f.estado === "pendiente" && f.motivo === undefined)).toBe(true);
  });

  it("422 de validación del lote: los ítems quedan rechazados, no vistos, con el código como motivo", async () => {
    await db.eventos_pendientes.bulkAdd([evento(1), evento(2)]);
    await db.bultos_ruta.bulkAdd([bultoRuta("b1"), bultoRuta("b2")]);
    const c = clienteSimulado(() => ({ status: 422, error: { title: "LOTE_INVALIDO", status: 422 } }));
    await crear(c).s.sincronizar();
    const filas = await db.eventos_pendientes.toArray();
    expect(filas.every((f) => f.estado === "rechazado" && f.motivo === "LOTE_INVALIDO" && f.visto === false)).toBe(true);
    // WR-02: también en el rechazo del lote entero los bultos dejan de contar como recibidos.
    expect((await db.bultos_ruta.toArray()).map((b) => b.estado_local)).toEqual(["por_recibir", "por_recibir"]);
  });

  it("reenviarUltimos solo manda los enviados del usuario de la sesión", async () => {
    await db.eventos_enviados.bulkAdd([1, 2, 3].map((i) => ({ ...evento(i, { usuario_id: i === 2 ? "U2" : "U1" }), estado: "aceptado" as const, enviado_en: "2026-12-03T19:00:00Z" })));
    await db.meta.put({ clave: "usuario_id", valor: "U2" });
    const c = clienteSimulado((cuerpo) => ({ status: 200, items: cuerpo.items.map((i) => ({ id: i.id, resultado: "duplicado" })) }));
    await crear(c).s.reenviarUltimos(10);
    expect(llamadasEventos(c)[0][1].body.items.map((i) => i.id)).toEqual([evento(2).id]);
  });
});
