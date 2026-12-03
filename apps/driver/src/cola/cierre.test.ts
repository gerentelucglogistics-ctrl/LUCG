import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";

vi.mock("./sync", () => ({ sincronizar: vi.fn(async () => ({})) }));

import { leerResumenCierre, registrarCierreRuta } from "./cierre";

beforeEach(async () => {
  Object.defineProperty(navigator, "onLine", { value: false, configurable: true });
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.eventos_enviados.clear(), db.bultos.clear()]);
});

describe("cierre de ruta", () => {
  it("registrarCierreRuta guarda un CIERRE_RUTA con envio_ref fijo RUTA", async () => {
    await registrarCierreRuta({ devueltos: ["B1"], faltantes: ["B2"] });
    const [e] = await db.eventos_pendientes.toArray();
    expect(e).toMatchObject({ tipo: "CIERRE_RUTA", envio_ref: "RUTA", estado: "pendiente", payload: { devueltos: ["B1"], faltantes: ["B2"] } });
  });

  it("leerResumenCierre cuenta pendientes y enviados y deja por devolver los bultos no entregados", async () => {
    await db.bultos.bulkAdd([
      { bulto_ref: "B1", envio_ref: "E1", estado_local: "recibido" },
      { bulto_ref: "B2", envio_ref: "E2", estado_local: "recibido" },
      { bulto_ref: "B3", envio_ref: "E3", estado_local: "recibido" },
    ]);
    const base = { hora_dispositivo: "2026-12-03T12:00:00Z", intentos: 0 };
    await db.eventos_pendientes.add({ ...base, id: "a", tipo: "ENTREGA", envio_ref: "E1", payload: { bultos_entregados: ["B1"] }, estado: "pendiente" });
    await db.eventos_enviados.add({ ...base, id: "b", tipo: "NOVEDAD", envio_ref: "E2", payload: {}, estado: "aceptado", enviado_en: "2026-12-03T13:00:00Z" });
    expect(await leerResumenCierre()).toEqual({ entregadas: 1, parciales: 0, conNovedad: 1, porDevolver: ["B2", "B3"] });
  });
});
