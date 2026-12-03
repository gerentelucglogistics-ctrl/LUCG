import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";

const sincronizar = vi.fn(async () => ({}));
vi.mock("./sync", () => ({ sincronizar: () => sincronizar() }));

import { PASOS, marcarPaso, registrarSol, resumenLecturas } from "./prueba";

function enLinea(v: boolean) {
  Object.defineProperty(navigator, "onLine", { value: v, configurable: true });
}

async function pendientes() {
  return db.eventos_pendientes.toArray();
}

beforeEach(async () => {
  vi.stubGlobal("__APP_VERSION__", "abc123");
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.eventos_enviados.clear(), db.pasos_prueba.clear()]);
  sincronizar.mockClear();
  enLinea(false);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const evento = (id: string, tipo: string, payload: Record<string, unknown>) => ({
  id,
  tipo,
  envio_ref: "LUCG-PRUEBA-01",
  hora_dispositivo: new Date().toISOString(),
  payload,
  estado: "pendiente" as const,
  intentos: 0,
});

describe("prueba de campo", () => {
  it("PASOS tiene 8 pasos con el escaneo sin red tras el modo avión y la espera de 24 h entre reinicio y reconexión", () => {
    expect(PASOS).toHaveLength(8);
    expect(PASOS.indexOf("escaneo_sin_red")).toBe(PASOS.indexOf("modo_avion") + 1);
    expect(PASOS.indexOf("espera_24h")).toBeGreaterThan(PASOS.indexOf("reinicio"));
    expect(PASOS.indexOf("espera_24h")).toBeLessThan(PASOS.indexOf("reconexion"));
  });

  it("marcarPaso guarda la fila y crea un PASO_PRUEBA pendiente con dispositivo y versión", async () => {
    await marcarPaso("reinicio");
    const filas = await db.pasos_prueba.where("paso").equals("reinicio").toArray();
    expect(filas).toHaveLength(1);
    expect(filas[0].hecho_en).toBeTruthy();
    const [e] = await pendientes();
    expect(e.tipo).toBe("PASO_PRUEBA");
    expect(e.envio_ref).toBe("PRUEBA");
    expect(e.estado).toBe("pendiente");
    expect(e.payload).toMatchObject({ paso: "reinicio", app_version: "abc123" });
    expect(e.payload.dispositivo).toHaveProperty("navegador");
    expect(e.payload.hecho_en).toBe(filas[0].hecho_en);
  });

  it("marcarPaso cuenta entregas (pendientes y enviadas) y recepciones por escáner", async () => {
    await db.eventos_pendientes.bulkAdd([
      evento("e1", "ENTREGA", {}),
      evento("e2", "ENTREGA_PARCIAL", {}),
      evento("r1", "RECEPCION", { leido_por: "escaner" }),
      evento("r2", "RECEPCION", { leido_por: "manual" }),
    ]);
    const enviado = { estado: "aceptado" as const, enviado_en: new Date().toISOString() };
    await db.eventos_enviados.bulkAdd([
      { ...evento("e3", "ENTREGA", {}), ...enviado },
      { ...evento("r3", "RECEPCION", { leido_por: "escaner" }), ...enviado },
    ]);
    await marcarPaso("reconexion");
    const e = (await pendientes()).find((x) => x.tipo === "PASO_PRUEBA")!;
    expect(e.payload.entregas_registradas).toBe(3);
    expect(e.payload.recepciones_escaner).toBe(2);
  });

  it("resumenLecturas devuelve leídas, no leídas, promedio y máximo y se copia en el payload", async () => {
    await db.pasos_prueba.bulkAdd([
      { id: "a", paso: "lectura", hecho_en: "2026-12-03T10:00:00Z", datos: { leyo: true, ms: 100 } },
      { id: "b", paso: "lectura", hecho_en: "2026-12-03T10:00:01Z", datos: { leyo: true, ms: 300 } },
      { id: "c", paso: "lectura", hecho_en: "2026-12-03T10:00:02Z", datos: { leyo: false, ms: null } },
    ]);
    expect(await resumenLecturas()).toEqual({ leidas: 2, noLeidas: 1, msPromedio: 200, msMaximo: 300 });
    await marcarPaso("escaneo_sin_red");
    const e = (await pendientes())[0];
    expect(e.payload.lecturas).toEqual({ leidas: 2, noLeidas: 1, msPromedio: 200, msMaximo: 300 });
  });

  it("registrarSol(false) crea un PASO_PRUEBA con paso sol y sol false", async () => {
    await registrarSol(false);
    const [e] = await pendientes();
    expect(e.tipo).toBe("PASO_PRUEBA");
    expect(e.payload).toMatchObject({ paso: "sol", sol: false });
  });

  it("con red dispara la sincronización y sin red no", async () => {
    await marcarPaso("modo_avion");
    expect(sincronizar).not.toHaveBeenCalled();
    enLinea(true);
    await marcarPaso("reconexion");
    expect(sincronizar).toHaveBeenCalledTimes(1);
  });
});
