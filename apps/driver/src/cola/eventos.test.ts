import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db, type BultoRuta } from "../db";

const sincronizar = vi.fn(async () => ({}));
vi.mock("./sync", () => ({ sincronizar: () => sincronizar() }));

import { registrarRecepcion } from "./eventos";

function enLinea(v: boolean) {
  Object.defineProperty(navigator, "onLine", { value: v, configurable: true });
}

const bulto = (bulto_id: string): BultoRuta => ({
  bulto_id,
  fecha: "2026-12-16",
  envio_id: "E1",
  guia: "LUCG000000123",
  codigo_mostrado: `LUCG000000123-0${bulto_id.slice(-1)}`,
  posicion: "1 de 2",
  estado: "ASIGNADO",
  estado_local: "por_recibir",
});

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.bultos_ruta.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
  await db.bultos_ruta.bulkPut([bulto("B1"), bulto("B2")]);
  sincronizar.mockClear();
  enLinea(true);
});
afterEach(() => {
  vi.restoreAllMocks();
  enLinea(true);
});

describe("registrarRecepcion", () => {
  it("encola CUSTODIA_REPARTIDOR autocontenido con el usuario y seq, y marca el bulto recibido_pendiente", async () => {
    const id = await registrarRecepcion({ bulto_id: "B1", codigo_leido: "LUCG000000123-01", leido_por: "camara" });
    const e = await db.eventos_pendientes.get(id);
    expect(e).toMatchObject({
      usuario_id: "U1",
      tipo: "CUSTODIA_REPARTIDOR",
      fecha: "2026-12-16",
      seq: 1,
      guia: "LUCG000000123",
      codigo_mostrado: "LUCG000000123-01",
      estado: "pendiente",
      intentos: 0,
    });
    expect(e?.payload).toEqual({ bulto_id: "B1", codigo_leido: "LUCG000000123-01", leido_por: "camara" });
    expect(e?.payload).not.toHaveProperty("hoja_ruta_id");
    expect(e?.hora_dispositivo).toMatch(/Z$/);
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("recibido_pendiente");
    const id2 = await registrarRecepcion({ bulto_id: "B2", codigo_leido: "LUCG000000123-02", leido_por: "teclado" });
    expect((await db.eventos_pendientes.get(id2))?.seq).toBe(2);
  });

  it("ítem, bulto y seq van juntos: si falla el bulto, no queda el ítem ni avanza el seq", async () => {
    vi.spyOn(db.bultos_ruta, "update").mockRejectedValueOnce(new Error("fallo al escribir"));
    await expect(registrarRecepcion({ bulto_id: "B2", codigo_leido: "x", leido_por: "teclado" })).rejects.toThrow();
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect((await db.bultos_ruta.get("B2"))?.estado_local).toBe("por_recibir");
    expect(await db.meta.get("seq")).toBeUndefined();
    expect(sincronizar).not.toHaveBeenCalled();
  });

  it("sin meta.seq y con ítems viejos en la cola, el seq nuevo es mayor que todos (D-18)", async () => {
    const viejo = { usuario_id: "U1", tipo: "RUTA_INICIADA", fecha: "2026-12-16", hora_dispositivo: "2026-12-16T12:00:00.000Z" };
    const resto = { payload: {}, guia: "G", codigo_mostrado: "G-01", estado: "pendiente" as const, intentos: 0 };
    await db.eventos_pendientes.bulkAdd([
      { id: "V1", seq: 7, ...viejo, ...resto },
      { id: "V2", seq: 8, ...viejo, usuario_id: "U2", ...resto },
    ]);
    expect(await db.meta.get("seq")).toBeUndefined();
    const id = await registrarRecepcion(recepcion);
    expect((await db.eventos_pendientes.get(id))?.seq).toBe(9);
    expect((await db.meta.get("seq"))?.valor).toBe(9);
  });

  it("sin usuario de sesión lanza SIN_USUARIO y no encola", async () => {
    await db.meta.delete("usuario_id");
    await expect(registrarRecepcion({ bulto_id: "B1", codigo_leido: "x", leido_por: "camara" })).rejects.toThrow("SIN_USUARIO");
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("por_recibir");
  });

  it("un bulto que no está en la ruta guardada lanza BULTO_NO_EN_RUTA y no encola", async () => {
    await expect(registrarRecepcion({ bulto_id: "OTRO", codigo_leido: "x", leido_por: "camara" })).rejects.toThrow("BULTO_NO_EN_RUTA");
    expect(await db.eventos_pendientes.count()).toBe(0);
  });

  it.each(["REVOCADO", "SESION_REVOCADA"])("con meta.telefono %s lanza TELEFONO_DESACTIVADO y no encola (D-02)", async (estado) => {
    await db.meta.put({ clave: "telefono", valor: estado });
    await expect(registrarRecepcion({ bulto_id: "B1", codigo_leido: "x", leido_por: "camara" })).rejects.toThrow("TELEFONO_DESACTIVADO");
    expect(await db.eventos_pendientes.count()).toBe(0);
    expect((await db.bultos_ruta.get("B1"))?.estado_local).toBe("por_recibir");
    expect(await db.meta.get("seq")).toBeUndefined();
    expect(sincronizar).not.toHaveBeenCalled();
  });
});

const recepcion = { bulto_id: "B1", codigo_leido: "LUCG000000123-01", leido_por: "camara" as const };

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
