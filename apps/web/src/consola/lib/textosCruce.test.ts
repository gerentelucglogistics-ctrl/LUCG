import { describe, expect, it } from "vitest";
import erroresApi from "../../../../api/app/modules/cruce/errores.py?raw";
import { ErrorApi } from "./errores";
import {
  avisoAvance,
  avisoDelDia,
  type DetalleDiaCruce,
  type DiferenciaCruce,
  efectoDia,
  entradaHistorial,
  lineaEntregasSinHoja,
  lineaReconteo,
  lineasArchivo,
  lineasPlataforma,
  resultadoCruce,
  TEXTOS_AVANCE as A,
  TEXTOS_DIALOGOS_CRUCE as D,
  textoConcepto,
  textoErrorCruce,
  textoSituacionCruce,
} from "./textosCruce";

/** 24 dic 2026, 15:10 en Bogotá. */
const HORA = "2026-12-24T15:10:00-05:00";

const dia = (cambios: Partial<DetalleDiaCruce> = {}) =>
  ({
    resultado: "SIN_DIFERENCIAS",
    efecto: "SUMA",
    diferencias: 0,
    sin_causa: 0,
    faltan: [],
    reconteo: null,
    error_plataforma: null,
    ...cambios,
  }) as DetalleDiaCruce;

const diferencia = (cambios: Partial<DiferenciaCruce>) =>
  ({ concepto: "ENTREGAS", situacion: "APP_SIN_ARCHIVO", archivo: [], plataforma: [], ...cambios }) as DiferenciaCruce;

describe("resultado y días seguidos", () => {
  it.each([
    ["SIN_DIFERENCIAS", 0, "Sin diferencias", "bg-estado-ok"],
    ["EXPLICADO", 1, "Diferencia explicada (1)", "bg-estado-ok"],
    ["EXPLICADO", 2, "Diferencias explicadas (2)", "bg-estado-ok"],
    ["POR_EXPLICAR", 3, "Por explicar (3)", "bg-estado-alerta"],
    ["ERROR_PLATAFORMA", 1, "Error de la plataforma", "bg-estado-error"],
    ["EN_ESPERA", null, "Faltan archivos de IMILE", "bg-estado-info"],
    ["SIN_MOVIMIENTO", 0, "Sin movimiento", "bg-muted"],
  ] as const)("%s con %s", (codigo, n, texto, punto) => {
    expect(resultadoCruce(codigo, n)).toEqual({ texto, punto });
  });

  it("en espera solo por el reconteo no dice que falten archivos", () => {
    expect(resultadoCruce("EN_ESPERA", null, true)).toEqual({ texto: "Falta el reconteo", punto: "bg-estado-info" });
  });

  it("un resultado desconocido no rompe", () => {
    expect(resultadoCruce("NUEVO" as never, 1)).toEqual({ texto: "Resultado desconocido", punto: "bg-muted" });
  });

  it.each([
    ["ANTES_DEL_INICIO", "Antes del inicio"],
    ["NO_SUMA", "No suma"],
    ["REINICIA", "Vuelve a empezar"],
    ["DETIENE", "Detiene el avance"],
    ["POR_DEFINIR", "Por definir"],
    ["NUEVO", "NUEVO"],
  ])("el efecto %s", (codigo, texto) => {
    expect(efectoDia(codigo as never, null)).toBe(texto);
  });

  it("SUMA lleva el número del día, también después de diez", () => {
    expect(efectoDia("SUMA", 11)).toBe("Día 11");
  });
});

describe("situaciones y conceptos", () => {
  it.each([
    ["ARCHIVO_SIN_PLATAFORMA", "Está en el archivo y no en la plataforma"],
    ["PLATAFORMA_SIN_ARCHIVO", "Está en la plataforma y no en el archivo"],
    ["IMILE_ENTREGADA_PLATAFORMA_NO", "IMILE la da por entregada y la plataforma no"],
    ["APP_SIN_ARCHIVO", "Entregada en la app y sin entrega en el archivo"],
    ["VISTO_SIN_ARCHIVO", "Vista en bodega y sin llegada en el archivo"],
    ["FECHA_DISTINTA", "La fecha no coincide"],
    ["PENDIENTE_DISTINTO", "El pendiente no coincide"],
    ["RECONTEO_NO_COINCIDE", "El reconteo no coincide"],
    ["FILA_ILEGIBLE", "Una fila del archivo no se pudo leer"],
    ["HISTORIA_ILEGIBLE", "No se pudo leer su historia"],
    ["NUEVA", "NUEVA"],
  ])("la situación %s", (codigo, texto) => {
    expect(textoSituacionCruce(codigo as never)).toBe(texto);
  });

  it("los conceptos de la comparación", () => {
    expect((["LLEGADAS", "ENTREGAS", "PENDIENTES"] as const).map(textoConcepto)).toEqual([
      "Llegadas",
      "Entregas",
      "Pendientes al cierre",
    ]);
    expect(textoConcepto("NUEVO" as never)).toBe("NUEVO");
  });
});

describe("celdas de una diferencia", () => {
  it("lo que dice el archivo y lo que tiene la plataforma", () => {
    const d = diferencia({
      situacion: "FECHA_DISTINTA",
      archivo: [{ hora: HORA }],
      plataforma: [{ estado: "EN_RUTA" }],
    });
    expect(lineasArchivo(d)).toEqual(["Entregado · 24 dic 2026, 15:10"]);
    expect(lineasPlataforma(d)).toEqual(["En ruta de entrega"]);
    expect(lineasArchivo({ ...d, concepto: "LLEGADAS" })).toEqual(["Llegó · 24 dic 2026, 15:10"]);
  });

  it("sin valor, «No está»", () => {
    const d = diferencia({ situacion: "APP_SIN_ARCHIVO" });
    expect(lineasArchivo(d)).toEqual(["No está"]);
    expect(lineasPlataforma(d)).toEqual(["No está"]);
  });

  it("no dice «No está» de una fuente que la situación no compara", () => {
    expect(lineasArchivo(diferencia({ concepto: "RECONTEO", situacion: "RECONTEO_NO_COINCIDE" }))).toEqual(["—"]);
    expect(lineasPlataforma(diferencia({ concepto: "ARCHIVO", situacion: "FILA_ILEGIBLE" }))).toEqual(["—"]);
  });

  it("una línea por cada total del reconteo, y un total desconocido muestra su código", () => {
    const d = diferencia({
      concepto: "RECONTEO",
      situacion: "RECONTEO_NO_COINCIDE",
      plataforma: [
        { total: "RECIBIDOS", situacion: "SOLO_REPORTE" },
        { total: "PENDIENTES", situacion: "SOLO_RECONTEO" },
        { total: "OTROS", situacion: "SOLO_RECONTEO" },
        { total: null, situacion: "NO_DERIVABLE" },
      ],
    });
    expect(lineasPlataforma(d)).toEqual([
      "Recibidos: solo en el reporte",
      "Pendientes: solo en el reconteo",
      "OTROS: solo en el reconteo",
      "El reporte no pudo leer el envío",
    ]);
  });

  it("una línea por fila ilegible, y un motivo desconocido muestra su código", () => {
    const d = diferencia({
      concepto: "ARCHIVO",
      situacion: "FILA_ILEGIBLE",
      archivo: [
        { fila: 3, motivo: "GUIA_ILEGIBLE" },
        { fila: 9, motivo: "HORA_ILEGIBLE" },
        { fila: 12, motivo: "OTRO_MOTIVO" },
      ],
    });
    expect(lineasArchivo(d)).toEqual(["Fila 3: guía ilegible", "Fila 9: hora ilegible", "Fila 12: OTRO_MOTIVO"]);
  });

  it("pendiente, con el estado de la plataforma", () => {
    const d = diferencia({
      concepto: "PENDIENTES",
      situacion: "PENDIENTE_DISTINTO",
      archivo: [{ pendiente: true }],
      plataforma: [{ pendiente: false, estado: "ENTREGADO" }],
    });
    expect(lineasArchivo(d)).toEqual(["Pendiente"]);
    expect(lineasPlataforma(d)).toEqual(["No pendiente · Entregado"]);
  });
});

describe("aviso del día", () => {
  it.each([
    [dia(), "ok", "Todo coincide."],
    [dia({ resultado: "EXPLICADO", diferencias: 1 }), "ok", "La diferencia tiene causa. El día suma."],
    [dia({ resultado: "EXPLICADO", diferencias: 2 }), "ok", "Todas las diferencias tienen causa. El día suma."],
    [dia({ resultado: "EXPLICADO", diferencias: 2, efecto: "NO_SUMA" }), "ok", "Todas las diferencias tienen causa."],
    [dia({ resultado: "POR_EXPLICAR", sin_causa: 1 }), "alerta", "Falta 1 diferencia por explicar."],
    [dia({ resultado: "POR_EXPLICAR", sin_causa: 4 }), "alerta", "Faltan 4 diferencias por explicar."],
    [
      dia({ resultado: "ERROR_PLATAFORMA", error_plataforma: { corregido_en: null } }),
      "error",
      "Hay un error de la plataforma sin corregir. Los días vuelven a empezar cuando se corrija.",
    ],
    [
      dia({ resultado: "ERROR_PLATAFORMA", error_plataforma: { corregido_en: HORA } }),
      "info",
      "El error de la plataforma se corrigió el 24 dic 2026, 15:10. Los días volvieron a empezar.",
    ],
    // El error sigue abierto aunque la diferencia ya no salga (ADR-038 §6).
    [
      dia({ error_plataforma: { corregido_en: null } }),
      "error",
      "Hay un error de la plataforma sin corregir. Los días vuelven a empezar cuando se corrija.",
    ],
    [dia({ error_plataforma: { corregido_en: HORA } }), "ok", "Todo coincide."],
    [dia({ resultado: "SIN_MOVIMIENTO" }), "info", "Ese día no hubo operación. No suma ni interrumpe los días seguidos."],
  ])("%#: %s", (d, tipo, texto) => {
    expect(avisoDelDia(d)).toEqual({ tipo, texto, cargar: false });
  });

  it.each([
    [["LLEGADA"], "llegada"],
    [["ENTREGAS"], "entregas"],
    [["LLEGADA", "ENTREGAS"], "llegada y entregas"],
  ] as const)("en espera sin %s ofrece cargar", (faltan, cuales) => {
    expect(avisoDelDia(dia({ resultado: "EN_ESPERA", faltan: [...faltan] }))).toEqual({
      tipo: "info",
      texto: `Falta el archivo de ${cuales} de IMILE. El día se mide cuando se cargue.`,
      cargar: true,
    });
  });

  it("en espera solo por el reconteo no pide cargar archivos", () => {
    const d = dia({ resultado: "EN_ESPERA", faltan: [], reconteo: { estado: "PENDIENTE", diferencias: 0 } });
    expect(avisoDelDia(d)).toEqual({
      tipo: "info",
      texto: "Los archivos de IMILE ya están. Falta el reconteo del día.",
      cargar: false,
    });
  });

  it("un resultado desconocido muestra su código", () => {
    expect(avisoDelDia(dia({ resultado: "NUEVO" as never })).texto).toBe("NUEVO");
  });
});

describe("avance, reconteo y entregas sin hoja", () => {
  it.each([
    [
      { tipo: "POR_EXPLICAR", dia: "2027-01-15", cantidad: 1, falta_reconteo: false },
      "alerta",
      "El 15 ene 2027 tiene 1 diferencia sin causa. Los días no avanzan hasta explicarla.",
    ],
    [
      { tipo: "POR_EXPLICAR", dia: "2027-01-15", cantidad: 3, falta_reconteo: false },
      "alerta",
      "El 15 ene 2027 tiene 3 diferencias sin causa. Los días no avanzan hasta explicarlas.",
    ],
    [
      { tipo: "ERROR_PLATAFORMA", dia: "2027-01-13", cantidad: null, falta_reconteo: false },
      "error",
      "Hay un error de la plataforma sin corregir, del 13 ene 2027. Los días vuelven a empezar cuando se corrija.",
    ],
    [
      { tipo: "EN_ESPERA", dia: "2027-01-15", cantidad: null, falta_reconteo: true },
      "info",
      "Falta el reconteo del 15 ene 2027. El avance puede cambiar cuando se haga.",
    ],
    [
      { tipo: "EN_ESPERA", dia: "2027-01-15", cantidad: null, falta_reconteo: false },
      "info",
      "Faltan archivos de IMILE del 15 ene 2027. El avance puede cambiar cuando se carguen.",
    ],
  ] as const)("%#: el aviso del avance", (aviso, tipo, texto) => {
    expect(avisoAvance(aviso)).toEqual({ tipo, texto });
  });

  it("los textos de la caja", () => {
    expect(A.cifra(6, 10)).toBe("6 de 10");
    expect(A.etiqueta(6, 10)).toBe("Avance: 6 de 10 días");
    expect(A.casilla(3, "2026-12-24")).toBe("Día 3, 24 dic 2026, completo");
    expect(A.pendiente(7)).toBe("Día 7, pendiente");
    expect(A.reinicio({ error: "2027-01-13", corregido_el: "2027-01-14", vuelve_a_empezar: "2027-01-15" })).toBe(
      "Volvió a empezar el 15 ene 2027. El error de la plataforma del 13 ene 2027 se corrigió el 14 ene 2027.",
    );
    expect(A.completos("2027-01-28")).toBe("Diez días seguidos completos el 28 ene 2027.");
  });

  it("la línea del reconteo", () => {
    expect(lineaReconteo({ estado: "COINCIDE", diferencias: 0 })).toBe("Reconteo desde los eventos: coincide.");
    expect(lineaReconteo({ estado: "CON_DIFERENCIAS", diferencias: 1 })).toBe("Reconteo desde los eventos: 1 diferencia.");
    expect(lineaReconteo({ estado: "CON_DIFERENCIAS", diferencias: 2 })).toBe("Reconteo desde los eventos: 2 diferencias.");
    expect(lineaReconteo({ estado: "PENDIENTE", diferencias: 0 })).toBe("Reconteo desde los eventos: pendiente.");
  });

  it("las entregas sin hoja de ruta", () => {
    expect(lineaEntregasSinHoja(1)).toBe(
      "1 entrega llegó en el archivo de IMILE sin recepción en la app. No es una diferencia.",
    );
    expect(lineaEntregasSinHoja(2)).toBe(
      "2 entregas llegaron en el archivo de IMILE sin recepción en la app. No son diferencias.",
    );
  });
});

describe("historial", () => {
  const entrada = (cambios: object) => entradaHistorial({ hora: HORA, ...cambios } as never);
  const causa = { codigo: "OTRA", nombre: "Otra causa" };

  it("la primera medición y las siguientes con su motivo", () => {
    expect(entrada({ tipo: "MEDICION", resultado: "SIN_DIFERENCIAS", motivo_medicion: "PRIMERA" })).toEqual({
      texto: "Primera medición: Sin diferencias",
      detalle: null,
    });
    expect(
      entrada({
        tipo: "MEDICION",
        resultado: "SIN_MOVIMIENTO",
        resultado_anterior: "EN_ESPERA",
        motivo_medicion: "ARCHIVO_ENTREGAS",
      }),
    ).toEqual({
      texto: "Nueva medición: Sin movimiento. Antes: Faltan archivos de IMILE.",
      detalle: "Se cargó el archivo de entregas.",
    });
    expect(
      entrada({ tipo: "MEDICION", resultado: "SIN_DIFERENCIAS", resultado_anterior: "POR_EXPLICAR", motivo_medicion: "X" })
        .detalle,
    ).toBe("X");
  });

  it("una espera por el reconteo no se cuenta como falta de archivos", () => {
    const espera = { tipo: "MEDICION", resultado: "EN_ESPERA", falta_reconteo: true };
    expect(entrada(espera).texto).toBe("Primera medición: Falta el reconteo");
    const despues = { resultado: "SIN_DIFERENCIAS", resultado_anterior: "EN_ESPERA", faltaba_reconteo: true };
    expect(entrada({ tipo: "MEDICION", ...despues }).texto).toBe(
      "Nueva medición: Sin diferencias. Antes: Falta el reconteo.",
    );
  });

  it("los resultados con contador van sin número", () => {
    expect(entrada({ tipo: "MEDICION", resultado: "POR_EXPLICAR" }).texto).toBe("Primera medición: Por explicar");
  });

  it("causas y error corregido", () => {
    expect(entrada({ tipo: "CAUSA_ANOTADA", cantidad: 1, causa, nota: "Una nota" })).toEqual({
      texto: "Causa anotada en 1 diferencia: Otra causa",
      detalle: "Una nota",
    });
    expect(entrada({ tipo: "CAUSA_ANOTADA", cantidad: 5, causa, nota: "n" }).texto).toBe(
      "Causa anotada en 5 diferencias: Otra causa",
    );
    expect(
      entrada({ tipo: "CAUSA_CORREGIDA", guia: "G1", causa_anterior: causa, causa: { codigo: "E", nombre: "E" }, nota: "m" }),
    ).toEqual({ texto: "Causa corregida en la guía G1: Otra causa → E", detalle: "m" });
    expect(entrada({ tipo: "ERROR_CORREGIDO", nota: "n" }).texto).toBe("Error de la plataforma corregido");
  });
});

describe("diálogos y errores", () => {
  it("los contadores", () => {
    expect(D.anotar.aVarias(12)).toBe("Se anota la misma causa en 12 diferencias sin causa.");
    expect(D.anotar.exito(1)).toBe("Causa anotada en 1 diferencia.");
    expect(D.anotar.exito(2)).toBe("Causa anotada en 2 diferencias.");
  });

  it("cada código que la API lanza tiene su texto", () => {
    const codigos = [...erroresApi.matchAll(/"([A-Z]+(?:_[A-Z]+)+)"/g)].map((m) => m[1]!);
    expect(codigos.length).toBeGreaterThanOrEqual(12);
    for (const codigo of codigos) {
      const status = codigo.startsWith("SIN_PERMISO") ? 403 : 409;
      expect(textoErrorCruce(new ErrorApi(status, codigo), "defecto")).not.toBe("defecto");
    }
  });

  it("403, los 409 de la UI-SPEC y lo desconocido", () => {
    expect(textoErrorCruce(new ErrorApi(403, "PROHIBIDO"), "d")).toBe("Tu usuario no puede hacer esta acción.");
    expect(textoErrorCruce(new ErrorApi(409, "DIA_MEDIDO_DE_NUEVO"), "d")).toBe(
      "Este día se midió otra vez mientras lo revisabas y no se anotó nada. Revisa las diferencias e inténtalo de nuevo.",
    );
    expect(textoErrorCruce(new ErrorApi(409, "CAUSA_YA_ANOTADA"), "d")).toBe(
      "Otra persona ya anotó la causa de esta diferencia.",
    );
    expect(textoErrorCruce(new TypeError("red"), "No pudimos guardar")).toBe("No pudimos guardar");
  });
});
