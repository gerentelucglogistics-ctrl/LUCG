import { describe, expect, it, vi } from "vitest";
import { ESTADO_LOCAL, MOTIVO_DESCONOCIDO, MOTIVOS_RECHAZO, textoFotosPorSubir, textoIniciarNuevos, textoMotivo } from "./textos";

// textos importa consultas, que crea el cliente de Supabase: aquí no hace falta.
vi.mock("../lib", () => ({ supabase: {}, api: {} }));

const CODIGOS_ENTREGA = [
  "HOJA_SIN_SALIDA",
  "NO_LO_TIENES",
  "RECEPTOR_NO_PERMITIDO",
  "FIRMA_DELEGADA_NO_PERMITIDA",
  "EVIDENCIA_REQUERIDA",
  "RECAUDO_REQUERIDO",
  "RECAUDO_DISTINTO",
  "RECAUDO_YA_COBRADO",
  "RECAUDO_NO_PERMITIDO",
  "YA_ENTREGADO",
  "TRANSICION_INVALIDA",
];

describe("motivos de iniciar ruta y entrega (D-14)", () => {
  it.each(CODIGOS_ENTREGA)("%s tiene un texto simple, sin el código", (codigo) => {
    const texto = textoMotivo(codigo);
    expect(texto).not.toBe(MOTIVO_DESCONOCIDO);
    expect(texto).not.toMatch(/[A-Z]{2,}_[A-Z]/);
  });

  it("YA_ENTREGADO, HOJA_SIN_SALIDA y TRANSICION_INVALIDA dicen lo que pasó con el bulto", () => {
    expect(textoMotivo("YA_ENTREGADO")).toBe("Este bulto ya estaba entregado");
    expect(textoMotivo("HOJA_SIN_SALIDA")).toMatch(/salida/);
    expect(textoMotivo("TRANSICION_INVALIDA")).toBe("Este bulto no estaba en ruta");
  });

  it("PAYLOAD_INVALIDO de una ENTREGA tiene su propio texto (nombre, documento u observaciones)", () => {
    const texto = textoMotivo("PAYLOAD_INVALIDO", "ENTREGA");
    expect(texto).toBe("Un dato de la entrega quedó mal escrito (nombre, documento u observaciones). Regístrala otra vez");
    expect(texto).not.toContain("PAYLOAD");
  });

  it("PAYLOAD_INVALIDO sin tipo o de una recepción sigue con el texto de 3.2", () => {
    expect(textoMotivo("PAYLOAD_INVALIDO")).toBe(MOTIVOS_RECHAZO.PAYLOAD_INVALIDO);
    expect(textoMotivo("PAYLOAD_INVALIDO", "CUSTODIA_REPARTIDOR")).toBe(MOTIVOS_RECHAZO.PAYLOAD_INVALIDO);
    expect(textoMotivo("PAYLOAD_INVALIDO", "RECEPCION")).toBe(MOTIVOS_RECHAZO.PAYLOAD_INVALIDO);
  });

  it("un tipo con texto propio no tapa los demás motivos, y los nombres heredados no son motivos", () => {
    expect(textoMotivo("YA_ENTREGADO", "ENTREGA")).toBe("Este bulto ya estaba entregado");
    expect(textoMotivo("toString", "ENTREGA")).toBe(MOTIVO_DESCONOCIDO);
    expect(textoMotivo("PAYLOAD_INVALIDO", "toString")).toBe(MOTIVOS_RECHAZO.PAYLOAD_INVALIDO);
  });
});

describe("estados locales y contadores", () => {
  it("los estados de ruta y entrega se leen sin códigos", () => {
    expect(ESTADO_LOCAL.en_ruta_pendiente).toBe("En ruta · por subir");
    expect(ESTADO_LOCAL.en_ruta).toBe("En ruta");
    expect(ESTADO_LOCAL.entregado_pendiente).toBe("Entregado · por subir");
    expect(ESTADO_LOCAL.entregado).toBe("Entregado");
  });

  it("singular y plural de fotos y bultos nuevos", () => {
    expect(textoFotosPorSubir(1)).toBe("1 foto por subir");
    expect(textoFotosPorSubir(2)).toBe("2 fotos por subir");
    expect(textoIniciarNuevos(1)).toBe("Iniciar ruta (1 nuevo)");
    expect(textoIniciarNuevos(3)).toBe("Iniciar ruta (3 nuevos)");
  });
});
