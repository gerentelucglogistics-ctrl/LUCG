import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db, type BultoRuta, type EstadoLocal, type EventoPendiente, type RutaGuardada } from "../db";
import { crearSincronizador } from "./sync";

type Item = { id: string; hora_dispositivo: string };
type Llamada = [string, { body: { lote_id: string; items: Item[] }; params: { header: Record<string, string> }; signal?: AbortSignal }];

function evento(n: number, extra: Partial<EventoPendiente> = {}): EventoPendiente {
  const hora = new Date(Date.UTC(2026, 11, 3, 12, 0, n)).toISOString();
  return { id: `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`, usuario_id: "U1", tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-03", seq: n, hora_dispositivo: hora, payload: { bulto_id: `b${n}` }, guia: "LUCG000000123", codigo_mostrado: "LUCG000000123-01", estado: "pendiente", intentos: 0, ...extra };
}

const bultoRuta = (bulto_id: string): BultoRuta => ({ bulto_id, fecha: "2026-12-03", envio_id: "E1", guia: "LUCG000000123", codigo_mostrado: "LUCG000000123-01", posicion: "1 de 1", estado: "ASIGNADO", estado_local: "recibido_pendiente" });

/** Cliente simulado con la forma de openapi-fetch: { data, error, response }. */
function clienteSimulado(responder?: (cuerpo: { lote_id: string; items: Item[] }) => { status: number; items?: { id: string; resultado: string; motivo?: string; conflicto?: boolean }[]; error?: unknown } | Error) {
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
  await Promise.all([db.eventos_pendientes.clear(), db.eventos_enviados.clear(), db.meta.clear(), db.bultos_ruta.clear(), db.rutas.clear()]);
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

  it("una recepción aceptada no revierte un bulto que ya está en_ruta_pendiente (D-18)", async () => {
    await db.eventos_pendientes.add(evento(1));
    await db.bultos_ruta.add({ ...bultoRuta("b1"), estado_local: "en_ruta_pendiente" });
    await crear(clienteSimulado()).s.sincronizar();
    expect((await db.bultos_ruta.get("b1"))?.estado_local).toBe("en_ruta_pendiente");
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
    [500, undefined],
    [503, undefined],
    [408, undefined],
    [429, undefined],
    [422, { title: "LOTE_FUERA_DE_ORDEN", status: 422 }],
    [422, { detail: [{ msg: "El payload supera 8192 bytes" }] }],
    [403, { title: "requiere_permiso", status: 403 }],
    [404, { detail: "Not Found" }],
    [409, { title: "CONFLICTO", status: 409 }],
    [413, { detail: "Payload Too Large" }],
  ])("%i del lote entero (WR-05): nada queda rechazado; el lote vuelve a pendiente con su lote_id y la cola se detiene", async (status, error) => {
    await db.eventos_pendientes.bulkAdd(Array.from({ length: 51 }, (_, i) => evento(i + 1)));
    await db.bultos_ruta.add(bultoRuta("b1"));
    let primera = true;
    const c = clienteSimulado(() => {
      if (!primera) return { status: 200 };
      primera = false;
      return { status, error };
    });
    const { s } = crear(c);
    const r = await s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(1);
    expect(r).toMatchObject({ enviados: 0, rechazados: 0 });
    const filas = await db.eventos_pendientes.toArray();
    expect(filas).toHaveLength(51);
    expect(filas.every((f) => f.estado === "pendiente" && f.motivo === undefined && f.visto === undefined)).toBe(true);
    expect((await db.bultos_ruta.get("b1"))?.estado_local).toBe("recibido_pendiente");
    // El siguiente disparo reintenta con la misma clave y sube todo.
    const lote = llamadasEventos(c)[0][1].body.lote_id;
    const r2 = await s.sincronizar();
    expect(llamadasEventos(c)[1][1].body.lote_id).toBe(lote);
    expect(r2).toMatchObject({ aceptados: 51, rechazados: 0 });
    expect(await db.eventos_pendientes.count()).toBe(0);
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

  it("reenviarUltimos solo manda los enviados del usuario de la sesión", async () => {
    await db.eventos_enviados.bulkAdd([1, 2, 3].map((i) => ({ ...evento(i, { usuario_id: i === 2 ? "U2" : "U1" }), estado: "aceptado" as const, enviado_en: "2026-12-03T19:00:00Z" })));
    await db.meta.put({ clave: "usuario_id", valor: "U2" });
    const c = clienteSimulado((cuerpo) => ({ status: 200, items: cuerpo.items.map((i) => ({ id: i.id, resultado: "duplicado" })) }));
    await crear(c).s.reenviarUltimos(10);
    expect(llamadasEventos(c)[0][1].body.items.map((i) => i.id)).toEqual([evento(2).id]);
  });
});

/** Responde a cada ítem del lote con el resultado que diga `porId` (aceptado si no lo nombra). */
const respondiendo = (porId: Record<string, string>) =>
  clienteSimulado((cuerpo) => ({ status: 200, items: cuerpo.items.map((i) => ({ id: i.id, resultado: porId[i.id] ?? "aceptado", motivo: porId[i.id] === "rechazado" ? "NO_EN_TU_HOJA" : undefined })) }));

const conBulto = (bulto_id: string, estado_local: EstadoLocal, estado: BultoRuta["estado"]): BultoRuta => ({ ...bultoRuta(bulto_id), estado_local, estado });
const iniciada = (n: number, bulto_id: string) => evento(n, { tipo: "RUTA_INICIADA", payload: { bulto_id } });
const entrega = (n: number, bultos: string[], extra: Record<string, unknown> = {}) => evento(n, { tipo: "ENTREGA", payload: { envio_id: "E1", bultos, ...extra } });
const estados = async () => Object.fromEntries((await db.bultos_ruta.toArray()).map((b) => [b.bulto_id, b.estado_local]));

describe("estados locales tras el lote (WR-02 generalizado)", () => {
  it("RUTA_INICIADA aceptada deja el bulto en_ruta", async () => {
    await db.eventos_pendientes.add(iniciada(1, "b1"));
    await db.bultos_ruta.add(conBulto("b1", "en_ruta_pendiente", "EN_PODER_REPARTIDOR"));
    await crear(clienteSimulado()).s.sincronizar();
    expect(await estados()).toEqual({ b1: "en_ruta" });
  });

  it.each(["aceptado", "duplicado"])("ENTREGA %s deja todos sus bultos entregado", async (resultado) => {
    await db.eventos_pendientes.add(entrega(1, ["b1", "b2"]));
    await db.bultos_ruta.bulkAdd([conBulto("b1", "entregado_pendiente", "EN_RUTA"), conBulto("b2", "entregado_pendiente", "EN_RUTA")]);
    await crear(respondiendo({ [evento(1).id]: resultado })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "entregado", b2: "entregado" });
  });

  it("RUTA_INICIADA rechazada devuelve el bulto al estado del servidor", async () => {
    await db.eventos_pendientes.add(iniciada(1, "b1"));
    await db.bultos_ruta.add(conBulto("b1", "en_ruta_pendiente", "EN_PODER_REPARTIDOR"));
    await crear(respondiendo({ [evento(1).id]: "rechazado" })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "recibido" });
  });

  it("ENTREGA rechazada devuelve sus bultos al estado del servidor", async () => {
    await db.eventos_pendientes.add(entrega(1, ["b1", "b2"]));
    await db.bultos_ruta.bulkAdd([conBulto("b1", "entregado_pendiente", "EN_RUTA"), conBulto("b2", "entregado_pendiente", "EN_PODER_REPARTIDOR")]);
    await crear(respondiendo({ [evento(1).id]: "rechazado" })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "en_ruta", b2: "recibido" });
  });

  it("en el mismo lote, RUTA_INICIADA aceptada y ENTREGA rechazada dejan el bulto en_ruta", async () => {
    await db.eventos_pendientes.bulkAdd([iniciada(1, "b1"), entrega(2, ["b1"])]);
    await db.bultos_ruta.add(conBulto("b1", "entregado_pendiente", "EN_PODER_REPARTIDOR"));
    await crear(respondiendo({ [evento(2).id]: "rechazado" })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "en_ruta" });
  });

  it("en lotes distintos: recepción e inicio aceptados y después la ENTREGA rechazada dejan el bulto en_ruta, no «por recibir» (WR-07)", async () => {
    const recepcion = evento(1, { payload: { bulto_id: "b1" } });
    await db.eventos_pendientes.bulkAdd([recepcion, iniciada(2, "b1"), entrega(3, ["b1"])]);
    // La ruta de la mañana tenía el bulto ASIGNADO; todo se registró sin red.
    await db.bultos_ruta.add(conBulto("b1", "entregado_pendiente", "ASIGNADO"));
    // Primer envío: el servidor responde por la recepción y el inicio; la entrega queda por subir.
    const primero = clienteSimulado(() => ({ status: 200, items: [{ id: evento(1).id, resultado: "aceptado" }, { id: evento(2).id, resultado: "aceptado" }] }));
    await crear(primero).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado: "EN_RUTA", estado_local: "entregado_pendiente" });
    // Segundo envío: la entrega se rechaza.
    await crear(respondiendo({ [evento(3).id]: "rechazado" })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "en_ruta" });
  });

  it("confirmar nunca hace retroceder el estado del servidor guardado (WR-07)", async () => {
    await db.eventos_pendientes.add(iniciada(1, "b1"));
    await db.bultos_ruta.add(conBulto("b1", "entregado", "ENTREGADO"));
    await crear(respondiendo({ [evento(1).id]: "duplicado" })).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado: "ENTREGADO", estado_local: "entregado" });
  });

  it("una RUTA_INICIADA aceptada no revierte un bulto que ya está entregado_pendiente", async () => {
    await db.eventos_pendientes.bulkAdd([iniciada(1, "b1"), entrega(2, ["b1"])]);
    await db.bultos_ruta.add(conBulto("b1", "entregado_pendiente", "EN_PODER_REPARTIDOR"));
    // El servidor solo respondió por la RUTA_INICIADA: la ENTREGA sigue por subir.
    await crear(clienteSimulado(() => ({ status: 200, items: [{ id: evento(1).id, resultado: "aceptado" }] }))).s.sincronizar();
    expect(await estados()).toEqual({ b1: "entregado_pendiente" });
  });
});

describe("recaudo cobrado local (D-15, D-24)", () => {
  type Parada = RutaGuardada["paradas"][number];
  const parada = (envio_id: string): Parada => ({
    envio_id,
    guia_lucg: `G-${envio_id}`,
    cuenta: "IMILE",
    destinatario: null,
    telefono: null,
    whatsapp: null,
    direccion: null,
    municipio: null,
    zona: null,
    indicaciones: null,
    recaudo: "25000.00",
    estado_recaudo: "PENDIENTE",
    reglas_entrega: { evidencias_requeridas: ["foto"], receptores: [{ codigo: "DESTINATARIO", nombre: "Destinatario" }], firma_requerida: false, recaudo_permitido: true },
    mapa: null,
    intentos_usados: 0,
    intentos_maximo: 3,
    intentos_agotados: false,
    fecha_acordada: null,
    bultos: [],
  });
  async function preparar(payloadExtra: Record<string, unknown>) {
    await db.rutas.put({ fecha: "2026-12-03", version: "v1", generada_en: "g", descargada_en: "d", hoja: null, paradas: [parada("E1"), parada("E2")] });
    await db.eventos_pendientes.add(entrega(1, ["b1"], payloadExtra));
  }
  const recaudos = async () => (await db.rutas.get("2026-12-03"))?.paradas.map((p) => [p.envio_id, p.estado_recaudo]);

  it.each(["aceptado", "duplicado"])("recaudo cobrado local: ENTREGA con recaudo %s deja COBRADO solo la parada de su envío", async (resultado) => {
    await preparar({ recaudo: "25000.00" });
    await crear(respondiendo({ [evento(1).id]: resultado })).s.sincronizar();
    expect(await recaudos()).toEqual([["E1", "COBRADO"], ["E2", "PENDIENTE"]]);
  });

  it("recaudo cobrado local: ENTREGA con recaudo rechazada deja la parada PENDIENTE", async () => {
    await preparar({ recaudo: "25000.00" });
    await crear(respondiendo({ [evento(1).id]: "rechazado" })).s.sincronizar();
    expect(await recaudos()).toEqual([["E1", "PENDIENTE"], ["E2", "PENDIENTE"]]);
  });

  it("recaudo cobrado local: ENTREGA sin recaudo aceptada no toca la parada", async () => {
    await preparar({});
    await crear(clienteSimulado()).s.sincronizar();
    expect(await recaudos()).toEqual([["E1", "PENDIENTE"], ["E2", "PENDIENTE"]]);
  });

  it("recaudo cobrado local: sin ruta guardada que contenga el envío no falla ni cambia nada", async () => {
    await db.eventos_pendientes.add(entrega(1, ["b1"], { envio_id: "E9", recaudo: "1000.00" }));
    await db.rutas.put({ fecha: "2026-12-03", version: "v1", generada_en: "g", descargada_en: "d", hoja: null, paradas: [parada("E1")] });
    const r = await crear(clienteSimulado()).s.sincronizar();
    expect(r.aceptados).toBe(1);
    expect(await recaudos()).toEqual([["E1", "PENDIENTE"]]);
  });
});

describe("novedad y reprogramación en la cola (3.4, D-03, D-08)", () => {
  const novedad = (n: number, bultos: string[]) => evento(n, { tipo: "NOVEDAD", payload: { envio_id: "E1", bultos, causa: "AUSENTE", evidencias: [] } });
  const reprogramado = (n: number, bultos: string[]) => evento(n, { tipo: "REPROGRAMADO", payload: { envio_id: "E1", bultos } });

  it.each(["aceptado", "duplicado"])("NOVEDAD %s deja sus bultos con_novedad y el servidor en CON_NOVEDAD", async (resultado) => {
    await db.eventos_pendientes.add(novedad(1, ["b1", "b2"]));
    await db.bultos_ruta.bulkAdd([conBulto("b1", "novedad_pendiente", "EN_RUTA"), conBulto("b2", "novedad_pendiente", "EN_RUTA")]);
    await crear(respondiendo({ [evento(1).id]: resultado })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "con_novedad", b2: "con_novedad" });
    expect((await db.bultos_ruta.get("b1"))?.estado).toBe("CON_NOVEDAD");
  });

  it("NOVEDAD y REPROGRAMADO aceptados en el mismo lote dejan el bulto reprogramado", async () => {
    await db.eventos_pendientes.bulkAdd([novedad(1, ["b1"]), reprogramado(2, ["b1"])]);
    await db.bultos_ruta.add(conBulto("b1", "novedad_pendiente", "EN_RUTA"));
    await crear(clienteSimulado()).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado_local: "reprogramado", estado: "REPROGRAMADO" });
  });

  it("RUTA_INICIADA del reintento seguida de una NOVEDAD: el bulto termina con_novedad, no en_ruta", async () => {
    await db.eventos_pendientes.bulkAdd([iniciada(1, "b1"), novedad(2, ["b1"])]);
    await db.bultos_ruta.add(conBulto("b1", "novedad_pendiente", "REPROGRAMADO"));
    await crear(clienteSimulado()).s.sincronizar();
    expect(await estados()).toEqual({ b1: "con_novedad" });
  });

  it("una ENTREGA aceptada después de la novedad deja el bulto entregado", async () => {
    await db.eventos_pendientes.add(entrega(1, ["b1"]));
    await db.bultos_ruta.add(conBulto("b1", "entregado_pendiente", "CON_NOVEDAD"));
    await crear(clienteSimulado()).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado_local: "entregado", estado: "ENTREGADO" });
  });

  it("una NOVEDAD confirmada tarde no hace retroceder un bulto ya entregado", async () => {
    await db.eventos_pendientes.add(novedad(1, ["b1"]));
    await db.bultos_ruta.add(conBulto("b1", "entregado", "ENTREGADO"));
    await crear(respondiendo({ [evento(1).id]: "duplicado" })).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado_local: "entregado", estado: "ENTREGADO" });
  });

  it("NOVEDAD rechazada devuelve sus bultos al estado del servidor", async () => {
    await db.eventos_pendientes.add(novedad(1, ["b1", "b2"]));
    await db.bultos_ruta.bulkAdd([conBulto("b1", "novedad_pendiente", "EN_RUTA"), conBulto("b2", "novedad_pendiente", "CON_NOVEDAD")]);
    await crear(respondiendo({ [evento(1).id]: "rechazado" })).s.sincronizar();
    expect(await estados()).toEqual({ b1: "en_ruta", b2: "con_novedad" });
  });
});

describe("X-Cola-Restante (D-11)", () => {
  const restantes = (c: ReturnType<typeof clienteSimulado>) => llamadasEventos(c).map((l) => String(l[1].params.header["X-Cola-Restante"]));

  it("cuenta solo los ítems propios que aún pueden subir: ni rechazados (vistos o no) ni los de otro usuario (WR-07)", async () => {
    await db.eventos_pendientes.bulkAdd([
      ...Array.from({ length: 52 }, (_, i) => evento(i + 1)),
      evento(60, { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: false }),
      evento(61, { estado: "rechazado", motivo: "NO_EN_TU_HOJA", visto: true }),
      evento(62, { usuario_id: "U2" }),
    ]);
    const c = clienteSimulado();
    await crear(c).s.sincronizar();
    // Primer lote (50): quedan 2 pendientes. Segundo lote (2): no queda nada que pueda subir.
    expect(restantes(c)).toEqual(["2", "0"]);
  });

  it("un rechazo sin ver no deja el aviso del cierre pegado: el lote siguiente reporta 0 (WR-07)", async () => {
    await db.eventos_pendientes.add(evento(1, { tipo: "NOVEDAD", payload: { envio_id: "E1", bultos: ["b1"], causa: "X", evidencias: [] } }));
    await crear(respondiendo({ [evento(1).id]: "rechazado" })).s.sincronizar();
    expect(await db.eventos_pendientes.get(evento(1).id)).toMatchObject({ estado: "rechazado", visto: false });
    await db.eventos_pendientes.add(evento(2));
    const c = clienteSimulado();
    await crear(c).s.sincronizar();
    expect(restantes(c)).toEqual(["0"]);
  });

  it("un lote que vacía la cola manda 0", async () => {
    await db.eventos_pendientes.add(evento(1));
    const c = clienteSimulado();
    await crear(c).s.sincronizar();
    expect(restantes(c)).toEqual(["0"]);
  });
});

describe("rechazo que fue a la bandeja del coordinador (3.5, D-10)", () => {
  it("conflicto: un rechazado con conflicto = true queda marcado y sin ver", async () => {
    await db.eventos_pendientes.add(evento(1));
    const c = clienteSimulado(() => ({ status: 200, items: [{ id: evento(1).id, resultado: "rechazado", motivo: "HOJA_CERRADA", conflicto: true }] }));
    await crear(c).s.sincronizar();
    expect(await db.eventos_pendientes.get(evento(1).id)).toMatchObject({ estado: "rechazado", motivo: "HOJA_CERRADA", conflicto: true, visto: false });
  });

  it("conflicto: una respuesta sin el campo (guardada antes de 3.5) se trata como conflicto = false", async () => {
    await db.eventos_pendientes.add(evento(1));
    const c = clienteSimulado(() => ({ status: 200, items: [{ id: evento(1).id, resultado: "rechazado", motivo: "NO_EN_TU_HOJA" }] }));
    await crear(c).s.sincronizar();
    expect(await db.eventos_pendientes.get(evento(1).id)).toMatchObject({ estado: "rechazado", conflicto: false, visto: false });
  });

  it("conflicto: un rechazado con conflicto tampoco se vuelve a enviar", async () => {
    await db.eventos_pendientes.add(evento(1));
    const c = clienteSimulado(() => ({ status: 200, items: [{ id: evento(1).id, resultado: "rechazado", motivo: "HOJA_CERRADA", conflicto: true }] }));
    await crear(c).s.sincronizar();
    await crear(c).s.sincronizar();
    expect(llamadasEventos(c)).toHaveLength(1);
  });

  it("IN-05: bulto REPROGRAMADO con [RUTA_INICIADA aceptada, NOVEDAD rechazada] queda en_ruta y el servidor EN_RUTA", async () => {
    const novedad = evento(2, { tipo: "NOVEDAD", payload: { envio_id: "E1", bultos: ["b1"], causa: "AUSENTE", evidencias: [] } });
    await db.eventos_pendientes.bulkAdd([iniciada(1, "b1"), novedad]);
    await db.bultos_ruta.add(conBulto("b1", "novedad_pendiente", "REPROGRAMADO"));
    await crear(respondiendo({ [novedad.id]: "rechazado" })).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado_local: "en_ruta", estado: "EN_RUTA" });
  });

  it("IN-05: el retorno REPROGRAMADO → EN_RUTA no abre otros retrocesos (un duplicado tardío no devuelve un ENTREGADO)", async () => {
    await db.eventos_pendientes.add(iniciada(1, "b1"));
    await db.bultos_ruta.add(conBulto("b1", "entregado", "ENTREGADO"));
    await crear(respondiendo({ [evento(1).id]: "duplicado" })).s.sincronizar();
    expect(await db.bultos_ruta.get("b1")).toMatchObject({ estado_local: "entregado", estado: "ENTREGADO" });
  });
});
