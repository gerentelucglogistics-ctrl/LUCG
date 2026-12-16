import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it } from "vitest";
import casos from "@lucg/domain/src/casos-lectura.json";
import { db } from "../db";
import { buscarLectura, normalizarLectura } from "./lecturas";

const FECHA = "2026-12-16";

describe("normalizarLectura (mismos casos que pytest)", () => {
  it.each(casos.map((c) => [c.nota, c.entrada, c.salida]))("%s", (_nota, entrada, salida) => {
    expect(normalizarLectura(entrada)).toBe(salida);
  });

  it("recorta como str.strip() de Python: quita el separador \\x1d del lector y no quita \\uFEFF", () => {
    expect(normalizarLectura("\x1dlucg000000123'02\x1d")).toBe("LUCG000000123-02");
    expect(normalizarLectura("\uFEFFCAJA-1")).toBe("\uFEFFCAJA-1");
  });
});

describe("buscarLectura", () => {
  beforeEach(async () => {
    if (!db.isOpen()) await db.open();
    await Promise.all([db.lecturas.clear(), db.bultos_ruta.clear()]);
    await db.bultos_ruta.put({
      bulto_id: "B1",
      fecha: FECHA,
      envio_id: "E1",
      guia: "LUCG000000123",
      codigo_mostrado: "LUCG000000123-01",
      posicion: "1 de 2",
      estado: "ASIGNADO",
      estado_local: "por_recibir",
    });
    await db.lecturas.bulkPut([
      { fecha: FECHA, codigo: "LUCG000000123-01", resultado: "BULTO", bulto_id: "B1" },
      { fecha: FECHA, codigo: "LUCG000000123", resultado: "LEER_CODIGO_BULTO", bulto_id: null },
      { fecha: FECHA, codigo: "6201234567890", resultado: "AMBIGUO", bulto_id: null },
    ]);
  });

  it("normaliza y encuentra el bulto de la ruta", async () => {
    const r = await buscarLectura(FECHA, " lucg000000123-01 ");
    expect(r.resultado).toBe("BULTO");
    expect(r.codigo).toBe("LUCG000000123-01");
    if (r.resultado === "BULTO") expect(r.bulto.bulto_id).toBe("B1");
  });

  it("devuelve LEER_CODIGO_BULTO y AMBIGUO tal como los resolvió el servidor", async () => {
    expect((await buscarLectura(FECHA, "LUCG000000123")).resultado).toBe("LEER_CODIGO_BULTO");
    expect((await buscarLectura(FECHA, "\t6201234567890 ")).resultado).toBe("AMBIGUO");
  });

  it("un código ausente, vacío o de otra fecha es NO_ESTA", async () => {
    expect((await buscarLectura(FECHA, "LUCG000000999-01")).resultado).toBe("NO_ESTA");
    expect((await buscarLectura(FECHA, "   ")).resultado).toBe("NO_ESTA");
    expect((await buscarLectura("2026-12-15", "LUCG000000123-01")).resultado).toBe("NO_ESTA");
  });
});
