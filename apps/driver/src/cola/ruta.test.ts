import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";

const GET = vi.fn();
vi.mock("../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

import { db } from "../db";
import { descargarRuta, leerRutaLocal } from "./ruta";

function rutaDe(id: string, bultosPorParada: number[]) {
  return {
    id,
    version: 1,
    fecha: "2026-12-03",
    catalogos: { causas_novedad: [], tipos_receptor: [] },
    paradas: bultosPorParada.map((n, i) => ({
      id: `p${i}`,
      orden: i + 1,
      envio_ref: `LUCG-PRUEBA-${i}`,
      destinatario: "Ana",
      telefono: "3001234567",
      direccion: "Calle 1",
      municipio: "Apartadó",
      estado_codigo: "ASIGNADO",
      estado_nombre: "Asignado",
      grupo: "asignados",
      recaudo: null,
      bultos: Array.from({ length: n }, (_, j) => ({ bulto_ref: `B-${i}-${j}` })),
    })),
  };
}

beforeEach(async () => {
  if (!db.isOpen()) await db.open();
  await Promise.all([db.ruta.clear(), db.bultos.clear()]);
  GET.mockReset();
});

describe("descargarRuta", () => {
  it("guarda 1 ruta y 12 bultos y devuelve la hora de descarga", async () => {
    GET.mockResolvedValue({ data: rutaDe("r1", [4, 4, 4]) });
    const fila = await descargarRuta();
    expect(fila.descargada_en).toMatch(/^\d{4}-\d{2}-\d{2}T/);
    expect(await db.ruta.count()).toBe(1);
    expect(await db.bultos.count()).toBe(12);
    expect((await db.bultos.get("B-0-0"))?.estado_local).toBe("por_recibir");
  });

  it("si el GET falla lanza y conserva la ruta guardada antes", async () => {
    GET.mockResolvedValueOnce({ data: rutaDe("r1", [2]) });
    await descargarRuta();
    GET.mockResolvedValueOnce({ error: { detail: "x" } });
    await expect(descargarRuta()).rejects.toThrow();
    GET.mockRejectedValueOnce(new Error("red"));
    await expect(descargarRuta()).rejects.toThrow("red");
    expect((await leerRutaLocal())?.id).toBe("r1");
    expect(await db.bultos.count()).toBe(2);
  });

  it("al descargar de nuevo conserva el estado local de los bultos ya recibidos", async () => {
    GET.mockResolvedValue({ data: rutaDe("r1", [2]) });
    await descargarRuta();
    await db.bultos.update("B-0-0", { estado_local: "recibido" });
    await descargarRuta();
    expect((await db.bultos.get("B-0-0"))?.estado_local).toBe("recibido");
  });
});

describe("leerRutaLocal", () => {
  it("devuelve undefined sin ruta y la última guardada después", async () => {
    expect(await leerRutaLocal()).toBeUndefined();
    GET.mockResolvedValueOnce({ data: rutaDe("r1", [1]) });
    await descargarRuta();
    GET.mockResolvedValueOnce({ data: rutaDe("r2", [1]) });
    await descargarRuta();
    expect((await leerRutaLocal())?.id).toBe("r2");
  });
});
