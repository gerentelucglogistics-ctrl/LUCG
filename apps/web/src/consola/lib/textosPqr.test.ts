import { describe, expect, it } from "vitest";
import adjuntosApi from "../../../../api/app/core/adjuntos.py?raw";
import erroresOperacion from "../../../../api/app/modules/operacion/errores.py?raw";
import excelApi from "../../../../api/app/modules/operacion/exportacion.py?raw";
import erroresPqr from "../../../../api/app/modules/pqr/errores.py?raw";
import { ErrorApi } from "./errores";
import { fechaHoraCorta, pesosExactos, valorParaCampo, valorPesosValido } from "./formato";
import {
  COMO_SE_CALCULA,
  NOTA_INDICADORES,
  TEXTO_ERROR_INDICADORES,
  textoEnviosRecibidos,
  textoErrorIndicadores,
  textoOrigenes,
  textoPorcentaje,
  textoRangoMaximo,
  textoSinLeer,
} from "./textosIndicadores";
import {
  textoAgotadosPorDevolver,
  textoAparte,
  textoContadorPlazos,
  textoDetallePqr,
  textoEntregadoTarde,
  textoPorVencerEnTotal,
  textoSinAsignar,
} from "./textosOperacion";
import { TEXTO_ERROR, textoErrorPqr, textoLimitePqr, textoPlazoPqr, textoPqrSinCerrar, TEXTOS_PQR } from "./textosPqr";

/** Códigos estables que declara un módulo de errores de la API. */
const codigos = (fuente: string) =>
  [...fuente.matchAll(/super\(\)\.__init__\(\s*"([A-Z_]{5,})"/g)].map((m) => m[1]!);

describe("plazo de una PQR", () => {
  it.each([
    [3, "ok", "quedan 3 días hábiles"],
    [1, "alerta", "queda 1 día hábil"],
    [0, "alerta", "vence hoy"],
    [-1, "error", "venció hace 1 día hábil"],
    [-2, "error", "venció hace 2 días hábiles"],
    [0, "error", "venció hace menos de 1 día hábil"],
  ] as const)("%i días hábiles en nivel %s: %s", (habiles, nivel, texto) => {
    expect(textoPlazoPqr(habiles, nivel)).toBe(texto);
  });

  it("el límite va sin hora", () => expect(textoLimitePqr("2027-01-19")).toBe("Límite: 19 ene 2027"));
});

describe("singular y plural", () => {
  it("contadores", () => {
    expect(textoPqrSinCerrar(1)).toBe("1 PQR sin cerrar");
    expect(textoPqrSinCerrar(3)).toBe("3 PQR sin cerrar");
    expect(textoContadorPlazos(1)).toBe("1 envío por atender: vencido, o por vencer sin asignar");
    expect(textoContadorPlazos(4)).toBe("4 envíos por atender: los vencidos y los que están por vencer sin asignar");
    expect(textoEnviosRecibidos(1)).toBe("1 envío");
    expect(textoEnviosRecibidos(46)).toBe("46 envíos");
    expect(textoSinAsignar(1)).toBe("1 sin asignar");
    expect(textoPorVencerEnTotal(2)).toBe("De 2 por vencer en total");
    expect(textoAgotadosPorDevolver(0)).toBeUndefined();
    expect(textoAgotadosPorDevolver(2)).toBe("2 por devolver");
    expect(textoDetallePqr(0)).toBe("Ninguna vencida");
    expect(textoDetallePqr(1)).toBe("1 vencida");
    expect(textoDetallePqr(2)).toBe("2 vencidas");
    expect(textoAparte(1, 0)).toEqual(["1 vencido en devolución"]);
    expect(textoAparte(2, 1)).toEqual(["2 vencidos en devolución", "1 sin plazo"]);
    expect(textoAparte(0, 0)).toEqual([]);
    expect(textoRangoMaximo(1)).toBe("Elige un rango de 1 día o menos.");
    expect(textoSinLeer(1)).toBe("Hay 1 envío que no se pudo leer y no está en las cifras.");
    expect(textoSinLeer(2)).toBe("Hay 2 envíos que no se pudieron leer y no están en las cifras.");
  });
});

describe("errores por código", () => {
  it("todo código de pqr y de los adjuntos tiene texto", () => {
    const lista = [...codigos(erroresPqr), ...codigos(adjuntosApi)];
    expect(lista).toEqual(expect.arrayContaining(["PQR_CON_SINIESTRO", "SINIESTRO_NO_ADMITIDO", "ARCHIVO_DEMASIADO_GRANDE"]));
    expect(lista.filter((c) => !TEXTO_ERROR[c])).toEqual([]);
  });

  it("todo código de operación tiene texto", () => {
    const lista = codigos(erroresOperacion);
    expect(lista).toEqual(expect.arrayContaining(["RANGO_INVALIDO", "RANGO_MUY_LARGO", "FECHA_FUTURA"]));
    expect(lista.filter((c) => !TEXTO_ERROR_INDICADORES[c])).toEqual([]);
  });

  it("un código desconocido cae en el genérico de la acción", () => {
    const e = new ErrorApi(409, "ALGO_NUEVO", "detalle de la API");
    expect(textoErrorPqr(e, TEXTOS_PQR.falloRegistrar)).toBe(TEXTOS_PQR.falloRegistrar);
    expect(textoErrorIndicadores(e, "Genérico")).toBe("Genérico");
    expect(textoErrorPqr(new TypeError("sin red"), "Genérico")).toBe("Genérico");
    expect(textoErrorPqr(new ErrorApi(403, "PERMISO"), "Genérico")).toBe("Tu usuario no puede hacer esta acción.");
  });

  it("el rango máximo sale de la API", () => {
    const e = new ErrorApi(422, "RANGO_MUY_LARGO", "x", { campo: "hasta", maximo: 31 });
    expect(textoErrorIndicadores(e, "Genérico")).toBe("Elige un rango de 31 días o menos.");
  });

  it("un rango inválido dice lo que explica la API", () => {
    const e = new ErrorApi(422, "RANGO_INVALIDO", "La fecha inicial no puede ser anterior al 1 de enero de 2020.");
    expect(textoErrorIndicadores(e, "Genérico")).toBe(e.detalle);
  });
});

describe("cómo se calcula", () => {
  const cadenas = (trozo: string) => [...trozo.matchAll(/"([^"]*)"/g)].map((m) => m[1]!);

  it("dice palabra por palabra lo mismo que el Excel", () => {
    const bloque = excelApi.slice(excelApi.indexOf("COMO_SE_CALCULA:"), excelApi.indexOf("NOTA_FINAL:"));
    const delExcel = bloque
      .split(/\n {4}\(\n/)
      .slice(1)
      .map((trozo) => {
        const [titulo, ...texto] = cadenas(trozo);
        return [titulo, texto.join("")];
      });
    expect(delExcel).toHaveLength(10);
    expect(COMO_SE_CALCULA.map(([t, x]) => [t, x])).toEqual(delExcel);
    const nota = excelApi.slice(excelApi.indexOf("NOTA_FINAL:"), excelApi.indexOf("_VACIA:"));
    expect(NOTA_INDICADORES).toBe(cadenas(nota).join(""));
  });
});

describe("porcentajes y orígenes", () => {
  it("lleva sus dos números, sin «,0», y sin divisor dice «Sin datos»", () => {
    expect(textoPorcentaje({ numerador: 45, divisor: 50, porcentaje: "90.0" })).toBe("45 de 50, 90 %");
    expect(textoPorcentaje({ numerador: 40, divisor: 42, porcentaje: "95.2" })).toBe("40 de 42, 95,2 %");
    expect(textoPorcentaje({ numerador: 0, divisor: 0, porcentaje: null })).toBe("Sin datos");
  });

  it("tres orígenes siempre; Externo y Otro solo si son mayores que 0", () => {
    const base = { destinatario: 3, remitente: 1, lucg: 0, externo: 0, otro: 0 };
    expect(textoOrigenes(base)).toEqual(["Destinatario 3", "Remitente 1", "LUCG 0"]);
    expect(textoOrigenes({ ...base, externo: 2, otro: 1 }).slice(3)).toEqual(["Externo 2", "Otro 1"]);
  });
});

describe("entregado tarde", () => {
  it("dice cuánto después del límite", () => {
    expect(textoEntregadoTarde("2026-12-24T15:00:00Z", "2026-12-24T20:00:00Z")).toBe(
      "Entregado tarde · 5 h después del límite",
    );
  });
});

describe("valores en pesos", () => {
  it.each([
    ["120000.00", "120000"],
    ["0.00", "0"],
    [null, ""],
    ["120000.50", "120000.50"],
    ["100", "100"],
  ] as const)("valorParaCampo(%s) da «%s»", (valor, campo) => expect(valorParaCampo(valor)).toBe(campo));

  it("valorPesosValido: solo dígitos, el inicial sin tocar o vacío", () => {
    expect(valorPesosValido("120000", "")).toBe(true);
    expect(valorPesosValido("1234567890", "")).toBe(true);
    expect(valorPesosValido("", "120000")).toBe(true);
    expect(valorPesosValido("120000.50", "120000.50")).toBe(true);
    for (const malo of ["1.500", "12345678901", "-1", "1,5", " 12"]) expect(valorPesosValido(malo, "")).toBe(false);
    expect(valorPesosValido("120000.5", "120000.50")).toBe(false);
  });

  it("pesosExactos no redondea", () => {
    expect(pesosExactos("120000.00")).toBe("$ 120.000");
    expect(pesosExactos("120000.50")).toBe("$ 120.000,50");
    expect(pesosExactos("0.00")).toBe("$ 0");
    expect(pesosExactos("1234567.05")).toBe("$ 1.234.567,05");
  });
});

it("fechaHoraCorta en hora de Bogotá", () => {
  expect(fechaHoraCorta("2026-12-25T04:59:00Z")).toBe("24 dic 2026, 23:59");
});
