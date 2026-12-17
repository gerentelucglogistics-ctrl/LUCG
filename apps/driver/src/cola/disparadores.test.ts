// @vitest-environment jsdom
import "fake-indexeddb/auto";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db, type EventoPendiente } from "../db";
import type { EstadoTelefono } from "./telefono";
import { crearCiclo, iniciarDisparadores, type ResultadoSync } from "./sync";

const vacio: ResultadoSync = { enviados: 0, aceptados: 0, duplicados: 0, rechazados: 0, sinRed: false };

function pendiente(n: number, usuario_id = "U1"): EventoPendiente {
  return { id: `e${n}`, usuario_id, tipo: "CUSTODIA_REPARTIDOR", fecha: "2026-12-16", seq: n, hora_dispositivo: "2026-12-16T12:00:00.000Z", payload: {}, guia: "G", codigo_mostrado: "G-01", estado: "pendiente", intentos: 0 };
}

beforeEach(async () => {
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
  if (!db.isOpen()) await db.open();
  await Promise.all([db.eventos_pendientes.clear(), db.meta.clear()]);
  await db.meta.put({ clave: "usuario_id", valor: "U1" });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("cicloCompleto (D-07, D-17)", () => {
  function deps(estado: EstadoTelefono) {
    const orden: string[] = [];
    return {
      orden,
      d: {
        consultarTelefono: vi.fn(async () => { orden.push("telefono"); return estado; }),
        sincronizar: vi.fn(async () => { orden.push("subir"); return vacio; }),
        subirEvidencias: vi.fn(async () => { orden.push("evidencias"); return { subidas: 0, pendientes: 0, errores: 0 }; }),
        descargarRuta: vi.fn(async () => { orden.push("bajar"); }),
      },
    };
  }

  it("ACTIVO: teléfono → subir eventos → subir evidencias → bajar (D-20)", async () => {
    const { orden, d } = deps("ACTIVO");
    await crearCiclo(d)();
    expect(orden).toEqual(["telefono", "subir", "evidencias", "bajar"]);
  });

  it("un error al subir evidencias no impide descargar la ruta", async () => {
    const { orden, d } = deps("ACTIVO");
    d.subirEvidencias.mockRejectedValueOnce(new Error("x"));
    await crearCiclo(d)();
    expect(orden).toEqual(["telefono", "subir", "bajar"]);
    expect(d.descargarRuta).toHaveBeenCalledTimes(1);
  });

  it("REVOCADO: sube pero no descarga la ruta", async () => {
    const { orden, d } = deps("REVOCADO");
    expect(await crearCiclo(d)()).toBeNull();
    expect(orden).toEqual(["telefono", "subir", "evidencias"]);
  });

  it("devuelve los cambios de la descarga (D-08) y null si la descarga falla", async () => {
    const { d } = deps("ACTIVO");
    const conCambios = { ...d, descargarRuta: vi.fn(async () => ({ cambios: { quitados: 2, nuevos: 1 } })) };
    expect(await crearCiclo(conCambios)()).toEqual({ quitados: 2, nuevos: 1 });
    const fallida = { ...d, descargarRuta: vi.fn(async () => Promise.reject(new Error("RUTA_NO_DESCARGADA"))) };
    expect(await crearCiclo(fallida)()).toBeNull();
  });

  it("dos llamadas simultáneas ejecutan un solo ciclo", async () => {
    const { d } = deps("ACTIVO");
    const ciclo = crearCiclo(d);
    await Promise.all([ciclo(), ciclo()]);
    expect(d.consultarTelefono).toHaveBeenCalledTimes(1);
    expect(d.sincronizar).toHaveBeenCalledTimes(1);
    await ciclo();
    expect(d.sincronizar).toHaveBeenCalledTimes(2);
  });

  it("si falla la consulta del teléfono igual sube, pero no descarga", async () => {
    const { orden, d } = deps("ACTIVO");
    d.consultarTelefono.mockRejectedValueOnce(new Error("x"));
    await crearCiclo(d)();
    expect(orden).toEqual(["subir", "evidencias"]);
  });
});

describe("iniciarDisparadores (sin Background Sync)", () => {
  function visibilidad(v: DocumentVisibilityState) {
    Object.defineProperty(document, "visibilityState", { value: v, configurable: true });
    document.dispatchEvent(new Event("visibilitychange"));
  }

  it("dispara al iniciar, con online y al volver a primer plano; la función devuelta quita los oyentes", () => {
    const ciclo = vi.fn(async () => {});
    const parar = iniciarDisparadores(ciclo);
    expect(ciclo).toHaveBeenCalledTimes(1);
    window.dispatchEvent(new Event("online"));
    expect(ciclo).toHaveBeenCalledTimes(2);
    visibilidad("hidden");
    expect(ciclo).toHaveBeenCalledTimes(2);
    visibilidad("visible");
    expect(ciclo).toHaveBeenCalledTimes(3);
    parar();
    window.dispatchEvent(new Event("online"));
    visibilidad("visible");
    expect(ciclo).toHaveBeenCalledTimes(3);
  });

  it("cada 2 min solo si hay pendientes del usuario de la sesión", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const ciclo = vi.fn(async () => {});
    await db.eventos_pendientes.add(pendiente(1, "U2")); // de otro usuario: no cuenta
    const parar = iniciarDisparadores(ciclo);
    expect(ciclo).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(120_000);
    await new Promise((r) => setTimeout(r, 50));
    expect(ciclo).toHaveBeenCalledTimes(1);
    await db.eventos_pendientes.add(pendiente(2));
    vi.advanceTimersByTime(120_000);
    await vi.waitFor(() => expect(ciclo).toHaveBeenCalledTimes(2));
    parar();
    vi.advanceTimersByTime(120_000);
    await new Promise((r) => setTimeout(r, 50));
    expect(ciclo).toHaveBeenCalledTimes(2);
  });

  it("cada 2 min también si solo quedan fotos o firmas por subir (D-20)", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const ciclo = vi.fn(async () => {});
    await db.fotos_pendientes.clear();
    const parar = iniciarDisparadores(ciclo);
    expect(ciclo).toHaveBeenCalledTimes(1);
    await db.fotos_pendientes.add({ id: "f1", usuario_id: "U1", entrega_id: "e1", clase: "FOTO", sha256: "0", bytes: 1, datos: new ArrayBuffer(1), tipo: "image/jpeg", estado: "pendiente" });
    vi.advanceTimersByTime(120_000);
    await vi.waitFor(() => expect(ciclo).toHaveBeenCalledTimes(2));
    parar();
    await db.fotos_pendientes.clear();
  });

  it("una foto rechazada no dispara el ciclo cada 2 min (WR-04)", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const ciclo = vi.fn(async () => {});
    await db.fotos_pendientes.clear();
    await db.fotos_pendientes.add({ id: "f1", usuario_id: "U1", entrega_id: "e1", clase: "FOTO", sha256: "0", bytes: 1, datos: new ArrayBuffer(1), tipo: "image/jpeg", estado: "rechazada", motivo: "EVIDENCIA_DISTINTA" });
    const parar = iniciarDisparadores(ciclo);
    vi.advanceTimersByTime(120_000);
    await new Promise((r) => setTimeout(r, 50));
    expect(ciclo).toHaveBeenCalledTimes(1);
    parar();
    await db.fotos_pendientes.clear();
  });

  it("cada 2 min también si la ruta guardada sigue ABIERTA con bultos recibidos: baja la salida (WR-03)", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const ciclo = vi.fn(async () => {});
    await Promise.all([db.rutas.clear(), db.bultos_ruta.clear()]);
    const hoja = { id: "h1", numero: 7, estado: "ABIERTA" as const, vehiculo_placa: "ABC123" };
    await db.rutas.put({ fecha: "2026-12-16", version: "v1", generada_en: "g", descargada_en: "d", hoja, paradas: [] });
    const bulto = { bulto_id: "b1", fecha: "2026-12-16", envio_id: "e1", guia: "G", codigo_mostrado: "G-01", posicion: "1 de 1", estado: "ASIGNADO" as const };
    await db.bultos_ruta.put({ ...bulto, estado_local: "por_recibir" });
    const parar = iniciarDisparadores(ciclo);
    vi.advanceTimersByTime(120_000);
    await new Promise((r) => setTimeout(r, 50));
    expect(ciclo).toHaveBeenCalledTimes(1); // nada recibido: no hay salida que esperar
    await db.bultos_ruta.put({ ...bulto, estado_local: "recibido" });
    vi.advanceTimersByTime(120_000);
    await vi.waitFor(() => expect(ciclo).toHaveBeenCalledTimes(2));
    await db.rutas.update("2026-12-16", { hoja: { ...hoja, estado: "EN_CURSO" } });
    vi.advanceTimersByTime(120_000);
    await new Promise((r) => setTimeout(r, 50));
    expect(ciclo).toHaveBeenCalledTimes(2); // la salida ya llegó
    parar();
    await Promise.all([db.rutas.clear(), db.bultos_ruta.clear()]);
  });
});
