import "fake-indexeddb/auto";
import { createHash } from "node:crypto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db, type BultoRuta, type EstadoLocal, type EventoPendiente } from "../db";

const sincronizar = vi.fn(async () => ({}));
vi.mock("./sync", () => ({ sincronizar: () => sincronizar() }));
const subirEvidencias = vi.fn(async () => ({ subidas: 0, pendientes: 0, errores: 0 }));
vi.mock("./evidencias", () => ({ subirEvidencias: () => subirEvidencias() }));

import { registrarNovedad, type DatosNovedad } from "./novedad";

const HOY = "2026-12-18";

const bulto = (bulto_id: string, estado_local: EstadoLocal, envio_id = "E1"): BultoRuta => ({
  bulto_id,
  fecha: HOY,
  envio_id,
  guia: `G-${envio_id}`,
  codigo_mostrado: `G-${envio_id}-${bulto_id}`,
  posicion: "1 de 2",
  estado: "EN_RUTA",
  estado_local,
});

const jpeg = (n: number, relleno = 1) => new Uint8Array(n).fill(relleno).buffer;
const sha = (b: ArrayBuffer) => createHash("sha256").update(new Uint8Array(b)).digest("hex");

const datos = (extra: Partial<DatosNovedad> = {}): DatosNovedad => ({
  envio_id: "E1",
  bultos: ["B1"],
  causa: "AUSENTE",
  nota: "  timbré dos veces  ",
  fotos: [jpeg(120, 7)],
  ubicacion: { lat: 7.88, lon: -76.63, precision_m: 9, hora: `${HOY}T16:00:00.000Z` },
  ...extra,
});

const cola = async () => (await db.eventos_pendientes.orderBy("seq").toArray()) as EventoPendiente[];
const estados = async () => Object.fromEntries((await db.bultos_ruta.toArray()).map((b) => [b.bulto_id, b.estado_local]));

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear(), db.bultos_ruta.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
  await db.bultos_ruta.bulkPut([bulto("B1", "en_ruta"), bulto("B2", "en_ruta_pendiente"), bulto("B3", "en_ruta", "E2")]);
  sincronizar.mockClear();
  subirEvidencias.mockClear();
  Object.defineProperty(navigator, "onLine", { value: true, configurable: true });
});
afterEach(() => vi.restoreAllMocks());

describe("registrarNovedad (D-01, D-17)", () => {
  it("encola una NOVEDAD con sus fotos verificables, sin bytes en el payload, y deja los bultos novedad_pendiente", async () => {
    const d = datos();
    const id = await registrarNovedad(d);
    const [item] = await cola();
    expect(item).toMatchObject({ id, tipo: "NOVEDAD", usuario_id: "U1", fecha: HOY, guia: "G-E1", codigo_mostrado: "G-E1-B1", estado: "pendiente" });
    const p = item.payload as Record<string, unknown> & { evidencias: { id: string; clase: string; sha256: string; bytes: number }[] };
    expect(Object.keys(p).sort()).toEqual(["bultos", "causa", "envio_id", "evidencias", "nota", "ubicacion"]);
    expect(p).toMatchObject({ envio_id: "E1", bultos: ["B1"], causa: "AUSENTE", nota: "timbré dos veces", ubicacion: d.ubicacion });
    expect(p.evidencias).toEqual([{ id: expect.any(String), clase: "FOTO", sha256: sha(d.fotos[0]), bytes: 120 }]);
    expect(JSON.stringify(p)).not.toContain("datos");

    const fotos = await db.fotos_pendientes.where("entrega_id").equals(id).toArray();
    expect(fotos).toHaveLength(1);
    expect(fotos[0]).toMatchObject({ id: p.evidencias[0].id, usuario_id: "U1", clase: "FOTO", sha256: sha(d.fotos[0]), bytes: 120, estado: "pendiente", guia: "G-E1" });
    expect(fotos[0].datos.byteLength).toBe(120);
    expect((await estados()).B1).toBe("novedad_pendiente");
  });

  it("sin nota ni fotos y sin posición declara ubicacion_falta y no lleva nota", async () => {
    const id = await registrarNovedad(datos({ nota: "   ", fotos: [], ubicacion: { falta: "SIN_POSICION" } }));
    const p = (await db.eventos_pendientes.get(id))!.payload;
    expect(p).toMatchObject({ ubicacion_falta: "SIN_POSICION", evidencias: [] });
    expect(p).not.toHaveProperty("ubicacion");
    expect(p).not.toHaveProperty("nota");
    expect(await db.fotos_pendientes.count()).toBe(0);
  });

  it("varios bultos del envío (en_ruta y en_ruta_pendiente) van en un solo ítem", async () => {
    await registrarNovedad(datos({ bultos: ["B1", "B2", "B1"] }));
    const items = await cola();
    expect(items).toHaveLength(1);
    expect(items[0].payload.bultos).toEqual(["B1", "B2"]);
    expect(await estados()).toMatchObject({ B1: "novedad_pendiente", B2: "novedad_pendiente", B3: "en_ruta" });
  });

  it.each(["con_novedad", "novedad_pendiente"] as const)("un bulto %s admite otra novedad sin RUTA_INICIADA (D-03)", async (estado) => {
    await db.bultos_ruta.update("B1", { estado_local: estado });
    await registrarNovedad(datos());
    expect((await cola()).map((e) => e.tipo)).toEqual(["NOVEDAD"]);
  });

  it.each([
    ["por recibir", () => db.bultos_ruta.update("B1", { estado_local: "por_recibir" })],
    ["recibido", () => db.bultos_ruta.update("B1", { estado_local: "recibido" })],
    ["entregado_pendiente", () => db.bultos_ruta.update("B1", { estado_local: "entregado_pendiente" })],
    ["de otro envío", () => db.bultos_ruta.update("B1", { envio_id: "E2" })],
    ["inexistente", () => db.bultos_ruta.delete("B1")],
  ])("un bulto %s → BULTO_NO_EN_RUTA y nada escrito", async (_caso, preparar) => {
    await preparar();
    await expect(registrarNovedad(datos({ fecha_acordada: "2026-12-19" }))).rejects.toThrow("BULTO_NO_EN_RUTA");
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await db.fotos_pendientes.count()).toBe(0);
    expect((await db.meta.get("seq"))?.valor).toBeUndefined();
  });

  it("si una foto no se relee bien, la transacción se revierte: 0 ítems, 0 fotos, seq y bultos intactos", async () => {
    await db.meta.put({ clave: "seq", valor: 9 });
    vi.spyOn(db.fotos_pendientes, "get").mockResolvedValueOnce(undefined);
    await expect(registrarNovedad(datos({ fecha_acordada: "2026-12-19" }))).rejects.toThrow("FOTO_NO_GUARDADA");
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await db.fotos_pendientes.count()).toBe(0);
    expect((await db.meta.get("seq"))?.valor).toBe(9);
    expect((await estados()).B1).toBe("en_ruta");
  });

  it.each(["REVOCADO", "SESION_REVOCADA"])("teléfono %s → TELEFONO_DESACTIVADO sin encolar", async (telefono) => {
    await db.meta.put({ clave: "telefono", valor: telefono });
    await expect(registrarNovedad(datos())).rejects.toThrow("TELEFONO_DESACTIVADO");
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect(await db.fotos_pendientes.count()).toBe(0);
  });

  it("sin usuario de sesión → SIN_USUARIO sin encolar", async () => {
    await db.meta.delete("usuario_id");
    await expect(registrarNovedad(datos())).rejects.toThrow("SIN_USUARIO");
    expect(await db.eventos_pendientes.count()).toBe(0);
  });

  it("con señal sube la novedad y enseguida sus fotos", async () => {
    await registrarNovedad(datos());
    await vi.waitFor(() => expect(subirEvidencias).toHaveBeenCalledTimes(1));
    expect(sincronizar.mock.invocationCallOrder[0]!).toBeLessThan(subirEvidencias.mock.invocationCallOrder[0]!);
  });

  it("sin señal no intenta subir; lo guardado espera en la cola", async () => {
    Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
    await registrarNovedad(datos());
    expect(sincronizar).not.toHaveBeenCalled();
    expect(await db.eventos_pendientes.count()).toBe(1);
  });
});

describe("reprogramación (D-08)", () => {
  it("con fecha acordada encola un REPROGRAMADO con el seq siguiente y novedad_id", async () => {
    await db.meta.put({ clave: "seq", valor: 3 });
    const id = await registrarNovedad(datos({ bultos: ["B1", "B2"], fecha_acordada: "2026-12-19" }));
    const [novedad, reprog] = await cola();
    expect(novedad).toMatchObject({ id, tipo: "NOVEDAD", seq: 4 });
    expect(reprog).toMatchObject({ tipo: "REPROGRAMADO", seq: 5, usuario_id: "U1", fecha: HOY, guia: "G-E1", estado: "pendiente" });
    expect(reprog.payload).toEqual({ envio_id: "E1", bultos: ["B1", "B2"], fecha_acordada: "2026-12-19", novedad_id: id });
    expect(reprog.id).not.toBe(id);
    expect(await estados()).toMatchObject({ B1: "novedad_pendiente", B2: "novedad_pendiente" });
    // Las fotos son solo de la NOVEDAD.
    expect(await db.fotos_pendientes.where("entrega_id").equals(reprog.id).count()).toBe(0);
  });

  it("«Acordé otra fecha» sin fecha encola un REPROGRAMADO sin fecha_acordada", async () => {
    const id = await registrarNovedad(datos({ reprogramar: true }));
    const [, reprog] = await cola();
    expect(reprog.payload).toEqual({ envio_id: "E1", bultos: ["B1"], novedad_id: id });
  });

  it("sin fecha ni reprogramar solo encola la NOVEDAD", async () => {
    await registrarNovedad(datos({ reprogramar: false }));
    expect((await cola()).map((e) => e.tipo)).toEqual(["NOVEDAD"]);
  });
});

describe("reintento de un bulto reprogramado (D-03)", () => {
  it("un bulto reprogramado recibe antes un RUTA_INICIADA por bulto con seq menor", async () => {
    await db.bultos_ruta.bulkPut([bulto("B1", "reprogramado"), bulto("B2", "en_ruta")]);
    const id = await registrarNovedad(datos({ bultos: ["B1", "B2"] }));
    const items = await cola();
    expect(items.map((e) => [e.tipo, e.payload.bulto_id ?? null])).toEqual([["RUTA_INICIADA", "B1"], ["NOVEDAD", null]]);
    expect(items[0].seq).toBeLessThan(items[1].seq);
    expect(items[1].id).toBe(id);
    expect(await estados()).toMatchObject({ B1: "novedad_pendiente", B2: "novedad_pendiente" });
  });

  it("con un REPROGRAMADO del bulto aún en la cola, la segunda novedad lleva su RUTA_INICIADA; con un RUTA_INICIADA posterior, no", async () => {
    await registrarNovedad(datos({ fecha_acordada: "2026-12-19" }));
    await registrarNovedad(datos({ causa: "DIRECCION_ERRADA" }));
    await registrarNovedad(datos({ causa: "RECHAZA" }));
    expect((await cola()).map((e) => e.tipo)).toEqual(["NOVEDAD", "REPROGRAMADO", "RUTA_INICIADA", "NOVEDAD", "NOVEDAD"]);
  });
});
