import { describe, expect, it, vi } from "vitest";
import {
  ESTADO_LOCAL,
  MOTIVO_DESCONOCIDO,
  MOTIVOS_RECHAZO,
  TEXTOS_NO_SUBIDOS,
  TEXTOS_NOVEDAD,
  textoFechaFuera,
  textoFotosPorSubir,
  textoIniciarNuevos,
  textoIntento,
  textoMotivo,
  textoPendienteReintento,
} from "./textos";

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

describe("novedad, reprogramación e intentos (3.4)", () => {
  it.each(["YA_EN_BODEGA", "CAUSA_INVALIDA", "NOTA_REQUERIDA", "FECHA_ACORDADA_INVALIDA", "FECHA_FUERA_DE_VENTANA", "INTENTOS_AGOTADOS", "HOJA_CERRADA"])(
    "%s tiene un texto simple, sin el código",
    (codigo) => {
      const texto = textoMotivo(codigo, "NOVEDAD");
      expect(texto).not.toBe(MOTIVO_DESCONOCIDO);
      expect(texto).not.toMatch(/[A-Z]{2,}_[A-Z]/);
    },
  );

  it("EVIDENCIA_REQUERIDA y PAYLOAD_INVALIDO de una NOVEDAD hablan de la novedad, no de la entrega", () => {
    expect(textoMotivo("EVIDENCIA_REQUERIDA", "NOVEDAD")).toBe("Esa causa pide una foto. Regístrala otra vez");
    expect(textoMotivo("PAYLOAD_INVALIDO", "NOVEDAD")).toMatch(/novedad/);
    expect(textoMotivo("EVIDENCIA_REQUERIDA", "ENTREGA")).toBe(MOTIVOS_RECHAZO.EVIDENCIA_REQUERIDA);
  });

  it("los estados de la novedad se leen sin códigos", () => {
    expect(ESTADO_LOCAL.novedad_pendiente).toBe("Novedad · por subir");
    expect(ESTADO_LOCAL.con_novedad).toBe("Con novedad");
    expect(ESTADO_LOCAL.reprogramado).toBe("Reprogramado");
  });

  it("intento, fecha acordada y fecha fuera de rango", () => {
    expect(textoIntento(1, 3)).toBe("Intento 1 de 3");
    expect(textoPendienteReintento("2026-12-20")).toBe("Pendiente de reintento · 20 dic 2026");
    expect(textoFechaFuera("2026-12-25")).toBe("Elige una fecha entre hoy y el 25 dic.");
  });
});

describe("conflictos y fecha acordada (3.5, D-10, D-15)", () => {
  it("el rechazo que fue a la bandeja dice que el coordinador lo revisa, sin códigos", () => {
    expect(TEXTOS_NO_SUBIDOS.loRevisaElCoordinador).toBe("El coordinador lo revisa. No tienes que hacer nada más.");
    expect(TEXTOS_NO_SUBIDOS.loRevisaElCoordinador).not.toMatch(/[A-Z]{2,}_[A-Z]/);
  });

  it("sin fecha máxima, la fecha la decide el coordinador", () => {
    expect(TEXTOS_NOVEDAD.fechaLaDecideElCoordinador).toBe("La nueva fecha la decide el coordinador.");
  });
});
