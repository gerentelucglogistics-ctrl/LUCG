import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";

const sincronizar = vi.fn(async () => ({}));
vi.mock("./sync", () => ({ sincronizar: () => sincronizar() }));

import { registrarRecepcion } from "./eventos";

function enLinea(v: boolean) {
  Object.defineProperty(navigator, "onLine", { value: v, configurable: true });
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.bultos.clear()]);
  sincronizar.mockClear();
  enLinea(true);
});
afterEach(() => {
  vi.restoreAllMocks();
  enLinea(true);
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

const recepcion = { bulto_ref: "B3", envio_ref: "X", leido_por: "escaner" as const, ms: 90 };

describe("sincronización", () => {
  it("con red llama sincronizar() una vez, con el evento ya guardado", async () => {
    let guardados = -1;
    sincronizar.mockImplementationOnce(async () => {
      guardados = await db.eventos_pendientes.count();
      return {};
    });
    await registrarRecepcion(recepcion);
    expect(sincronizar).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(guardados).toBe(1));
  });

  it("sin red no llama sincronizar() y el evento queda guardado", async () => {
    enLinea(false);
    await registrarRecepcion(recepcion);
    expect(sincronizar).not.toHaveBeenCalled();
    expect(await db.eventos_pendientes.count()).toBe(1);
  });
});
