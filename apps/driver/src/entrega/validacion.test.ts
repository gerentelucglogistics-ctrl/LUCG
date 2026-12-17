import { describe, expect, it } from "vitest";
import { normalizarDocumento, validarEntrega, type CamposEntrega } from "./validacion";

const valido: CamposEntrega = {
  bultos: 1,
  receptor: "DESTINATARIO",
  nombre: "Ana Pérez",
  documento_tipo: "CC",
  documento: "1234567",
  observaciones: "",
  fotos: 1,
  fotoRequerida: true,
  firmaFalta: false,
  recaudoFalta: false,
};
const campos = (extra: Partial<CamposEntrega>) => validarEntrega({ ...valido, ...extra }).map((e) => e.campo);

describe("validacion de la entrega (refleja esquemas.py)", () => {
  it("una entrega completa no tiene errores", () => {
    expect(validarEntrega(valido)).toEqual([]);
  });

  it("normaliza puntos, espacios y guiones sin cambiar mayúsculas", () => {
    expect(normalizarDocumento("1.234.567-8")).toBe("12345678");
    expect(normalizarDocumento("1 234 567")).toBe("1234567");
    expect(normalizarDocumento("ab-C 12")).toBe("abC12");
  });

  it("documento de 2 y de 21 caracteres son inválidos; de 3 y 20, válidos", () => {
    expect(campos({ documento: "12" })).toEqual(["documento"]);
    expect(campos({ documento: "1".repeat(21) })).toEqual(["documento"]);
    expect(campos({ documento: "123" })).toEqual([]);
    expect(campos({ documento: "1".repeat(20) })).toEqual([]);
  });

  it("un carácter fuera de letras y números tras normalizar es inválido", () => {
    expect(campos({ documento: "12/34" })).toEqual(["documento"]);
    expect(campos({ documento: "1.2.3.4" })).toEqual([]);
  });

  it("el nombre recortado mide 2..120", () => {
    expect(campos({ nombre: "A" })).toEqual(["nombre"]);
    expect(campos({ nombre: "  A  " })).toEqual(["nombre"]);
    expect(campos({ nombre: "A".repeat(121) })).toEqual(["nombre"]);
    expect(campos({ nombre: ` ${"A".repeat(120)} ` })).toEqual([]);
  });

  it("observaciones de 501 caracteres es error; 500, no", () => {
    expect(campos({ observaciones: "x".repeat(501) })).toEqual(["observaciones"]);
    expect(campos({ observaciones: "x".repeat(500) })).toEqual([]);
  });

  it("evidencias, receptor, tipo de documento, bultos y recaudo en el orden de la pantalla", () => {
    expect(
      campos({ bultos: 0, receptor: "", nombre: "", documento_tipo: "", documento: "", fotos: 0, firmaFalta: true, recaudoFalta: true }),
    ).toEqual(["bultos", "receptor", "nombre", "documento_tipo", "documento", "fotos", "firma", "recaudo"]);
    expect(validarEntrega({ ...valido, fotos: 0 })[0].mensaje).toBe("Falta la foto.");
    expect(campos({ fotos: 0, fotoRequerida: false })).toEqual([]);
    expect(campos({ fotos: 4 })).toEqual(["fotos"]);
  });
});
