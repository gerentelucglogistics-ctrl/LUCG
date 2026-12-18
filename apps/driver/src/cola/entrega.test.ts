import "fake-indexeddb/auto";
import { createHash } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db, type BultoRuta, type EstadoLocal, type EventoPendiente, type RutaGuardada } from "../db";

const sincronizar = vi.fn(async () => ({}));
vi.mock("./sync", () => ({ sincronizar: () => sincronizar() }));
const subirEvidencias = vi.fn(async () => ({ subidas: 0, pendientes: 0, errores: 0 }));
vi.mock("./evidencias", () => ({ subirEvidencias: () => subirEvidencias() }));

import { claveBorradorEntrega, cobraRecaudo, iniciarRuta, registrarEntrega, type DatosEntrega } from "./entrega";
import { registrarRecepcion } from "./eventos";

const HOY = "2026-12-17";
type Parada = RutaGuardada["paradas"][number];

function parada(envio_id: string, extra: Partial<Parada> = {}): Parada {
  return {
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
    recaudo: null,
    estado_recaudo: "NO_APLICA",
    reglas_entrega: { evidencias_requeridas: ["foto"], receptores: [{ codigo: "DESTINATARIO", nombre: "Destinatario" }], firma_requerida: false, recaudo_permitido: false },
    mapa: null,
    intentos_usados: 0,
    intentos_maximo: 3,
    intentos_agotados: false,
    fecha_acordada: null,
    bultos: [],
    ...extra,
  };
}

async function guardarRuta(estado: "ABIERTA" | "EN_CURSO", paradas: Parada[] = [parada("E1"), parada("E2")]) {
  await db.rutas.put({ fecha: HOY, version: "v1", generada_en: "g", descargada_en: "d", hoja: { id: "h1", numero: 7, estado, vehiculo_placa: "ABC123" }, paradas });
}

const bulto = (bulto_id: string, estado_local: EstadoLocal, envio_id = "E1"): BultoRuta => ({
  bulto_id,
  fecha: HOY,
  envio_id,
  guia: `G-${envio_id}`,
  codigo_mostrado: `G-${envio_id}-${bulto_id}`,
  posicion: "1 de 2",
  estado: "EN_PODER_REPARTIDOR",
  estado_local,
});

const jpeg = (n: number, relleno = 1) => new Uint8Array(n).fill(relleno).buffer;
const sha = (b: ArrayBuffer) => createHash("sha256").update(new Uint8Array(b)).digest("hex");

const RECEPTOR = { tipo: "DESTINATARIO", nombre: "Ana Pérez", documento_tipo: "CC", documento: "12345678" };
const datos = (extra: Partial<DatosEntrega> = {}): DatosEntrega => ({
  envio_id: "E1",
  bultos: ["B1", "B2"],
  receptor: RECEPTOR,
  observaciones: null,
  fotos: [jpeg(100, 1), jpeg(200, 2)],
  firma: jpeg(50, 3),
  ubicacion: { lat: 7.88, lon: -76.63, precision_m: 12, hora: `${HOY}T15:00:00.000Z` },
  recaudo: false,
  ...extra,
});

const cola = async () => (await db.eventos_pendientes.orderBy("seq").toArray()) as EventoPendiente[];
const estados = async () => Object.fromEntries((await db.bultos_ruta.toArray()).map((b) => [b.bulto_id, b.estado_local]));

function enLinea(v: boolean) {
  Object.defineProperty(navigator, "onLine", { value: v, configurable: true });
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear(), db.bultos_ruta.clear(), db.rutas.clear(), db.borradores.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
  sincronizar.mockClear();
  subirEvidencias.mockClear();
  enLinea(true);
});
afterEach(() => vi.restoreAllMocks());

describe("iniciarRuta (D-01, D-02, D-18)", () => {
  it("con la hoja guardada ABIERTA encola igual: el servidor decide (WR-03, D-02)", async () => {
    await guardarRuta("ABIERTA");
    await db.bultos_ruta.bulkPut([bulto("B1", "recibido")]);
    expect(await iniciarRuta(HOY)).toBe(1);
    expect((await cola()).map((e) => [e.tipo, e.payload.bulto_id])).toEqual([["RUTA_INICIADA", "B1"]]);
    expect((await estados()).B1).toBe("en_ruta_pendiente");
  });

  it("con la hoja CERRADA lanza HOJA_CERRADA y no encola", async () => {
    await db.rutas.put({ fecha: HOY, version: "v1", generada_en: "g", descargada_en: "d", hoja: { id: "h1", numero: 7, estado: "CERRADA", vehiculo_placa: "ABC123" }, paradas: [] });
    await db.bultos_ruta.bulkPut([bulto("B1", "recibido")]);
    await expect(iniciarRuta(HOY)).rejects.toThrow("HOJA_CERRADA");
    expect(await db.eventos_pendientes.count()).toBe(0);
  });

  it("sin ruta guardada lanza HOJA_SIN_SALIDA", async () => {
    await expect(iniciarRuta(HOY)).rejects.toThrow("HOJA_SIN_SALIDA");
  });

  it("hoja EN_CURSO con 3 recibidos: 3 RUTA_INICIADA con seq consecutivos y bultos en_ruta_pendiente", async () => {
    await guardarRuta("EN_CURSO");
    await db.meta.put({ clave: "seq", valor: 4 });
    await db.bultos_ruta.bulkPut([bulto("B1", "recibido"), bulto("B2", "recibido"), bulto("B3", "recibido", "E2"), bulto("B4", "por_recibir", "E2")]);
    expect(await iniciarRuta(HOY)).toBe(3);
    const items = await cola();
    expect(items.map((e) => e.seq)).toEqual([5, 6, 7]);
    expect(items.every((e) => e.tipo === "RUTA_INICIADA" && e.usuario_id === "U1" && e.fecha === HOY && e.estado === "pendiente")).toBe(true);
    expect(items.map((e) => e.payload).sort((a, b) => String(a.bulto_id).localeCompare(String(b.bulto_id)))).toEqual([
      { bulto_id: "B1" },
      { bulto_id: "B2" },
      { bulto_id: "B3" },
    ]);
    expect(await estados()).toEqual({ B1: "en_ruta_pendiente", B2: "en_ruta_pendiente", B3: "en_ruta_pendiente", B4: "por_recibir" });
    expect(sincronizar).toHaveBeenCalledTimes(1);
  });

  it("un segundo toque tras recibir un bulto nuevo solo encola ese bulto (recarga)", async () => {
    await guardarRuta("EN_CURSO");
    await db.bultos_ruta.bulkPut([bulto("B1", "recibido"), bulto("B2", "por_recibir")]);
    await iniciarRuta(HOY);
    await db.bultos_ruta.update("B2", { estado_local: "recibido" });
    expect(await iniciarRuta(HOY)).toBe(1);
    expect((await cola()).map((e) => e.payload.bulto_id)).toEqual(["B1", "B2"]);
  });

  it("sin bultos por iniciar no encola nada ni dispara", async () => {
    await guardarRuta("EN_CURSO");
    await db.bultos_ruta.bulkPut([bulto("B1", "en_ruta"), bulto("B2", "por_recibir")]);
    expect(await iniciarRuta(HOY)).toBe(0);
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(sincronizar).not.toHaveBeenCalled();
  });

  it("un bulto recibido_pendiente se incluye y su RUTA_INICIADA va después de su recepción", async () => {
    await guardarRuta("EN_CURSO");
    await db.bultos_ruta.bulkPut([bulto("B1", "por_recibir")]);
    const recepcion = await registrarRecepcion({ bulto_id: "B1", codigo_leido: "G-E1-B1", leido_por: "camara" });
    await iniciarRuta(HOY);
    const [c, r] = await cola();
    expect(c.id).toBe(recepcion);
    expect(r).toMatchObject({ tipo: "RUTA_INICIADA", payload: { bulto_id: "B1" } });
    expect(r.seq).toBeGreaterThan(c.seq);
    expect((await estados()).B1).toBe("en_ruta_pendiente");
  });

  it.each(["REVOCADO", "SESION_REVOCADA"])("teléfono %s → TELEFONO_DESACTIVADO sin encolar", async (estado) => {
    await guardarRuta("EN_CURSO");
    await db.bultos_ruta.bulkPut([bulto("B1", "recibido")]);
    await db.meta.put({ clave: "telefono", valor: estado });
    await expect(iniciarRuta(HOY)).rejects.toThrow("TELEFONO_DESACTIVADO");
    expect(await db.eventos_pendientes.count()).toBe(0);
  });
});

describe("registrarEntrega (D-08, D-20)", () => {
  beforeEach(async () => {
    await guardarRuta("EN_CURSO");
    await db.bultos_ruta.bulkPut([bulto("B1", "recibido"), bulto("B2", "recibido"), bulto("B3", "por_recibir", "E2")]);
  });

  it("encola una ENTREGA después de sus RUTA_INICIADA, con fotos y firma verificables y sin bytes en el payload", async () => {
    await iniciarRuta(HOY);
    await db.borradores.put({ id: claveBorradorEntrega(HOY, "E1"), actualizado_en: "h", datos: { documento: "12345678" } });
    const d = datos({ observaciones: "  portería  " });
    const id = await registrarEntrega(d);
    const items = await cola();
    const entrega = items.at(-1)!;
    expect(entrega).toMatchObject({ id, tipo: "ENTREGA", usuario_id: "U1", fecha: HOY, guia: "G-E1", estado: "pendiente" });
    expect(entrega.seq).toBeGreaterThan(Math.max(...items.filter((e) => e.tipo === "RUTA_INICIADA").map((e) => e.seq)));

    const fotos = await db.fotos_pendientes.where("entrega_id").equals(id).toArray();
    expect(fotos).toHaveLength(3);
    const archivos = [...d.fotos, d.firma!];
    for (const f of fotos) {
      expect(f).toMatchObject({ usuario_id: "U1", tipo: "image/jpeg", estado: "pendiente" });
      expect(f.datos.byteLength).toBe(f.bytes);
    }
    expect(fotos.map((f) => f.clase).sort()).toEqual(["FIRMA", "FOTO", "FOTO"]);

    const p = entrega.payload as Record<string, unknown> & { evidencias: { id: string; clase: string; sha256: string; bytes: number }[] };
    expect(Object.keys(p).sort()).toEqual(["bultos", "envio_id", "evidencias", "observaciones", "receptor", "ubicacion"]);
    expect(p).toMatchObject({ envio_id: "E1", bultos: ["B1", "B2"], receptor: RECEPTOR, observaciones: "portería", ubicacion: d.ubicacion });
    expect(p.evidencias.map((e) => [e.clase, e.sha256, e.bytes])).toEqual(archivos.map((a, i) => [i < 2 ? "FOTO" : "FIRMA", sha(a), a.byteLength]));
    expect(p.evidencias.map((e) => e.id).sort()).toEqual(fotos.map((f) => f.id).sort());
    for (const f of fotos) expect(f.sha256).toBe(p.evidencias.find((e) => e.id === f.id)?.sha256);
    expect(JSON.stringify(p)).not.toContain("datos");

    expect(await estados()).toMatchObject({ B1: "entregado_pendiente", B2: "entregado_pendiente" });
    expect(await db.borradores.get(claveBorradorEntrega(HOY, "E1"))).toBeUndefined();
    expect(sincronizar).toHaveBeenCalled();
    // Con señal, las fotos y la firma suben enseguida tras la entrega (D-20), sin esperar otro disparador del ciclo.
    await vi.waitFor(() => expect(subirEvidencias).toHaveBeenCalledTimes(1));
    expect(sincronizar.mock.invocationCallOrder.at(-1)!).toBeLessThan(subirEvidencias.mock.invocationCallOrder[0]!);
  });

  it("sin posición declara ubicacion_falta y sin firma solo guarda las fotos", async () => {
    await iniciarRuta(HOY);
    const id = await registrarEntrega(datos({ ubicacion: { falta: "SIN_PERMISO" }, firma: null, fotos: [jpeg(10)] }));
    const p = (await db.eventos_pendientes.get(id))!.payload;
    expect(p.ubicacion_falta).toBe("SIN_PERMISO");
    expect(p).not.toHaveProperty("ubicacion");
    expect(p).not.toHaveProperty("observaciones");
    expect(await db.fotos_pendientes.where("entrega_id").equals(id).count()).toBe(1);
  });

  it("un bulto por recibir → BULTO_NO_EN_RUTA sin escribir nada", async () => {
    await iniciarRuta(HOY);
    await db.bultos_ruta.update("B3", { envio_id: "E1" });
    const antes = await db.eventos_pendientes.count();
    await expect(registrarEntrega(datos({ bultos: ["B1", "B3"] }))).rejects.toThrow("BULTO_NO_EN_RUTA");
    expect(await db.eventos_pendientes.count()).toBe(antes);
    expect(await db.fotos_pendientes.count()).toBe(0);
    expect((await estados()).B1).toBe("en_ruta_pendiente");
  });

  it("un bulto de otro envío → BULTO_NO_EN_RUTA", async () => {
    await db.bultos_ruta.update("B3", { estado_local: "en_ruta" });
    await iniciarRuta(HOY);
    await expect(registrarEntrega(datos({ bultos: ["B1", "B3"] }))).rejects.toThrow("BULTO_NO_EN_RUTA");
  });

  it("si una foto no se relee bien, la transacción se revierte: 0 ítems ENTREGA, 0 fotos, bultos en ruta", async () => {
    await iniciarRuta(HOY);
    const antes = await db.eventos_pendientes.count();
    const seq = (await db.meta.get("seq"))?.valor;
    vi.spyOn(db.fotos_pendientes, "get").mockResolvedValueOnce(undefined);
    await expect(registrarEntrega(datos())).rejects.toThrow("FOTO_NO_GUARDADA");
    expect(await db.eventos_pendientes.count()).toBe(antes);
    expect(await db.fotos_pendientes.count()).toBe(0);
    expect((await db.meta.get("seq"))?.valor).toBe(seq);
    expect(await estados()).toMatchObject({ B1: "en_ruta_pendiente", B2: "en_ruta_pendiente" });
  });

  it("teléfono revocado → TELEFONO_DESACTIVADO sin escribir", async () => {
    await iniciarRuta(HOY);
    await db.meta.put({ clave: "telefono", valor: "REVOCADO" });
    await expect(registrarEntrega(datos())).rejects.toThrow("TELEFONO_DESACTIVADO");
    expect(await db.fotos_pendientes.count()).toBe(0);
  });
});

describe("entrega en la segunda visita (D-03)", () => {
  beforeEach(async () => {
    await guardarRuta("EN_CURSO");
  });

  it.each(["con_novedad", "novedad_pendiente"] as const)("un bulto %s se puede entregar sin RUTA_INICIADA previa", async (estado) => {
    await db.bultos_ruta.bulkPut([bulto("B1", estado), bulto("B2", "en_ruta")]);
    const id = await registrarEntrega(datos());
    expect((await cola()).map((e) => [e.id === id, e.tipo])).toEqual([[true, "ENTREGA"]]);
    expect(await estados()).toMatchObject({ B1: "entregado_pendiente", B2: "entregado_pendiente" });
  });

  it("un bulto reprogramado recibe antes su RUTA_INICIADA con seq menor que la ENTREGA", async () => {
    await db.bultos_ruta.bulkPut([bulto("B1", "reprogramado"), bulto("B2", "con_novedad")]);
    const id = await registrarEntrega(datos());
    const items = await cola();
    expect(items.map((e) => [e.tipo, e.payload.bulto_id ?? null])).toEqual([["RUTA_INICIADA", "B1"], ["ENTREGA", null]]);
    expect(items[1].id).toBe(id);
    expect(items[0].seq).toBeLessThan(items[1].seq);
  });

  it("con un REPROGRAMADO del bulto aún en la cola también encola RUTA_INICIADA antes de la ENTREGA", async () => {
    await db.bultos_ruta.bulkPut([bulto("B1", "novedad_pendiente"), bulto("B2", "novedad_pendiente")]);
    await db.eventos_pendientes.add({
      id: "R0",
      usuario_id: "U1",
      tipo: "REPROGRAMADO",
      fecha: HOY,
      seq: 1,
      hora_dispositivo: `${HOY}T14:00:00.000Z`,
      payload: { envio_id: "E1", bultos: ["B1"], novedad_id: "N0" },
      guia: "G-E1",
      codigo_mostrado: "G-E1-B1",
      estado: "pendiente",
      intentos: 0,
    });
    await registrarEntrega(datos());
    expect((await cola()).map((e) => [e.tipo, e.payload.bulto_id ?? null])).toEqual([["REPROGRAMADO", null], ["RUTA_INICIADA", "B1"], ["ENTREGA", null]]);
  });

  it("un bulto reprogramado de la entrega que falla al guardar la foto no deja su RUTA_INICIADA", async () => {
    await db.bultos_ruta.bulkPut([bulto("B1", "reprogramado"), bulto("B2", "en_ruta")]);
    vi.spyOn(db.fotos_pendientes, "get").mockResolvedValueOnce(undefined);
    await expect(registrarEntrega(datos())).rejects.toThrow("FOTO_NO_GUARDADA");
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect((await estados()).B1).toBe("reprogramado");
  });
});

describe("recaudo (D-13..D-15)", () => {
  beforeEach(async () => {
    await guardarRuta("EN_CURSO", [parada("E1", { recaudo: "50000", estado_recaudo: "PENDIENTE" })]);
    await db.bultos_ruta.bulkPut([bulto("B1", "en_ruta"), bulto("B2", "en_ruta")]);
  });

  it("parada PENDIENTE con recaudo 50000: la primera entrega lleva recaudo «50000»", async () => {
    expect(await cobraRecaudo("E1")).toBe(true);
    const id = await registrarEntrega(datos({ bultos: ["B1"], recaudo: true }));
    expect((await db.eventos_pendientes.get(id))?.payload.recaudo).toBe("50000");
  });

  it("una segunda entrega del mismo envío con la primera aún en cola sale sin recaudo", async () => {
    await registrarEntrega(datos({ bultos: ["B1"], recaudo: true }));
    expect(await cobraRecaudo("E1")).toBe(false);
    const id = await registrarEntrega(datos({ bultos: ["B2"], recaudo: true }));
    expect((await db.eventos_pendientes.get(id))?.payload).not.toHaveProperty("recaudo");
  });

  it("sin la casilla marcada no manda el cobro", async () => {
    const id = await registrarEntrega(datos({ bultos: ["B1"], recaudo: false }));
    expect((await db.eventos_pendientes.get(id))?.payload).not.toHaveProperty("recaudo");
  });

  it.each([
    ["COBRADO", "50000"],
    ["NO_APLICA", null],
    ["PENDIENTE", "0"],
  ] as const)("parada %s con recaudo %s: sin cobro", async (estado_recaudo, recaudo) => {
    await guardarRuta("EN_CURSO", [parada("E1", { recaudo, estado_recaudo })]);
    expect(await cobraRecaudo("E1")).toBe(false);
  });

  it("recaudo viejo: con otro bulto del envío ya entregado (la entrega salió de la cola) sale sin recaudo", async () => {
    await db.bultos_ruta.update("B1", { estado_local: "entregado" });
    expect(await cobraRecaudo("E1")).toBe(false);
    const id = await registrarEntrega(datos({ bultos: ["B2"], recaudo: true }));
    expect((await db.eventos_pendientes.get(id))?.payload).not.toHaveProperty("recaudo");
  });

  it("recaudo viejo: con otro bulto entregado_pendiente cuya ENTREGA no está en la cola local sale sin recaudo", async () => {
    await db.bultos_ruta.update("B1", { estado_local: "entregado_pendiente" });
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await cobraRecaudo("E1")).toBe(false);
    const id = await registrarEntrega(datos({ bultos: ["B2"], recaudo: true }));
    expect((await db.eventos_pendientes.get(id))?.payload).not.toHaveProperty("recaudo");
  });

  it("un envío que no está en la ruta guardada no cobra", async () => {
    expect(await cobraRecaudo("OTRO")).toBe(false);
  });
});
