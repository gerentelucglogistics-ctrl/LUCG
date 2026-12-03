import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";

const sincronizar = vi.fn(async () => ({}));
vi.mock("./sync", () => ({ sincronizar: () => sincronizar() }));

import { registrarEntrega, registrarLectura, registrarNovedad, registrarRecepcion } from "./eventos";

const buf = (n: number) => new Uint8Array(n).fill(7).buffer;
const entrega = (entregados: string[]) => ({
  envio_ref: "LUCG-PRUEBA-01",
  bultos_entregados: entregados,
  bultos_total: 2,
  tipo_receptor: "TITULAR",
  nombre_receptor: "Ana",
  firma: buf(500),
  fotos: [buf(1000), buf(1200)],
  coordenadas: { lat: 7.88, lon: -76.63, precision: 12 },
  recaudo: { esperado: 85000, recibido: 85000 },
});

function enLinea(v: boolean) {
  Object.defineProperty(navigator, "onLine", { value: v, configurable: true });
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.fotos_pendientes.clear(), db.bultos.clear(), db.pasos_prueba.clear()]);
  sincronizar.mockClear();
  enLinea(true);
});
afterEach(() => {
  vi.restoreAllMocks();
  enLinea(true);
});

describe("registrarEntrega", () => {
  it("2 de 2 bultos crea ENTREGA con firma y fotos referenciadas y payload < 8192 bytes", async () => {
    const id = await registrarEntrega(entrega(["B1", "B2"]));
    const e = await db.eventos_pendientes.get(id);
    expect(e?.tipo).toBe("ENTREGA");
    expect(e?.estado).toBe("pendiente");
    const fotos = await db.fotos_pendientes.where("evento_id").equals(id).toArray();
    expect(fotos.filter((f) => f.clase === "firma")).toHaveLength(1);
    expect(fotos.filter((f) => f.clase === "foto")).toHaveLength(2);
    const p = e!.payload as { firma_foto_id: string; foto_ids: string[] };
    expect(fotos.find((f) => f.clase === "firma")!.id).toBe(p.firma_foto_id);
    expect([...p.foto_ids].sort()).toEqual(fotos.filter((f) => f.clase === "foto").map((f) => f.id).sort());
    expect(new TextEncoder().encode(JSON.stringify(e!.payload)).length).toBeLessThan(8192);
    expect(e!.hora_dispositivo).toMatch(/Z$/);
  });

  it("1 de 2 bultos crea ENTREGA_PARCIAL", async () => {
    const id = await registrarEntrega(entrega(["B1"]));
    expect((await db.eventos_pendientes.get(id))?.tipo).toBe("ENTREGA_PARCIAL");
  });

  it("si el evento no se puede guardar retira las fotos y propaga el error", async () => {
    vi.spyOn(db.eventos_pendientes, "add").mockRejectedValueOnce(new Error("lleno"));
    await expect(registrarEntrega(entrega(["B1", "B2"]))).rejects.toThrow("lleno");
    expect(await db.fotos_pendientes.count()).toBe(0);
  });
});

describe("registrarRecepcion", () => {
  it("crea RECEPCION con { leido_por, ms } y marca el bulto como recibido", async () => {
    await db.bultos.put({ bulto_ref: "B1", envio_ref: "LUCG-PRUEBA-01", estado_local: "por_recibir" });
    const id = await registrarRecepcion({ bulto_ref: "B1", envio_ref: "LUCG-PRUEBA-01", leido_por: "escaner", ms: 120 });
    const e = await db.eventos_pendientes.get(id);
    expect(e?.tipo).toBe("RECEPCION");
    expect(e?.bulto_ref).toBe("B1");
    expect(e?.payload).toEqual({ leido_por: "escaner", ms: 120 });
    expect((await db.bultos.get("B1"))?.estado_local).toBe("recibido");
  });

  it("evento y estado del bulto se escriben juntos: si falla el bulto, no queda el evento", async () => {
    await db.bultos.put({ bulto_ref: "B2", envio_ref: "LUCG-PRUEBA-01", estado_local: "por_recibir" });
    vi.spyOn(db.bultos, "update").mockRejectedValueOnce(new Error("fallo al escribir"));
    await expect(registrarRecepcion({ bulto_ref: "B2", envio_ref: "LUCG-PRUEBA-01", leido_por: "manual", ms: null })).rejects.toThrow();
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect((await db.bultos.get("B2"))?.estado_local).toBe("por_recibir");
    expect(sincronizar).not.toHaveBeenCalled();
  });
});

describe("registrarNovedad", () => {
  it("crea NOVEDAD con la causa", async () => {
    const id = await registrarNovedad({ envio_ref: "LUCG-PRUEBA-01", causa: "AUSENTE", observacion: "", fotos: [] });
    const e = await db.eventos_pendientes.get(id);
    expect(e?.tipo).toBe("NOVEDAD");
    expect((e?.payload as { causa: string }).causa).toBe("AUSENTE");
  });
});

describe("sincronización", () => {
  it("con red llama sincronizar() una vez, con el evento ya guardado", async () => {
    let guardados = -1;
    sincronizar.mockImplementationOnce(async () => {
      guardados = await db.eventos_pendientes.count();
      return {};
    });
    await registrarNovedad({ envio_ref: "X", causa: "AUSENTE", observacion: "", fotos: [] });
    expect(sincronizar).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(guardados).toBe(1));
  });

  it("sin red no llama sincronizar() y el evento queda guardado", async () => {
    enLinea(false);
    await registrarNovedad({ envio_ref: "X", causa: "AUSENTE", observacion: "", fotos: [] });
    expect(sincronizar).not.toHaveBeenCalled();
    expect(await db.eventos_pendientes.count()).toBe(1);
  });
});

describe("registrarLectura", () => {
  it("guarda leyó, ms y enRuta sin ningún texto leído", async () => {
    await registrarLectura({ leyo: true, ms: 80, enRuta: false });
    const filas = await db.pasos_prueba.where("paso").equals("lectura").toArray();
    expect(filas).toHaveLength(1);
    expect(filas[0].datos).toEqual({ leyo: true, ms: 80, enRuta: false });
  });
});
