import { describe, expect, it } from "vitest";
import erroresApi from "../../../../api/app/modules/reportes/errores.py?raw";
import { ErrorApi } from "./errores";
import fuente from "./textosReportes.ts?raw";
import {
  type CorreoReporte,
  estadoReconteo,
  estadoReporte,
  TEXTOS_DETALLE_REPORTE as D,
  TEXTOS_REPORTES as T,
  textoCorreo,
  textoErrorReporte,
  textoSituacion,
  textoTotal,
} from "./textosReportes";

/** 24 dic 2026, 07:02 en Bogotá. */
const HORA = "2026-12-24T12:02:00Z";
const correo = (cambios: Partial<CorreoReporte> = {}): CorreoReporte => ({
  estado: "ENVIADA",
  creado_en: HORA,
  enviada_en: HORA,
  destinatarios: 2,
  es_reenvio: false,
  sin_destinatarios: false,
  ...cambios,
});

describe("estados del reporte y del reconteo", () => {
  it.each([
    ["PENDIENTE", "Pendiente de envío", "bg-estado-info"],
    ["ENVIADO", "Enviado", "bg-estado-ok"],
    ["FALLIDO", "No se pudo enviar", "bg-estado-error"],
    ["SIN_CONTENIDO", "No se envió: sin movimientos ni pendientes", "bg-muted"],
  ] as const)("%s", (codigo, texto, punto) => {
    expect(estadoReporte(codigo)).toEqual({ texto, punto });
  });

  it("los tres del reconteo, con el número de diferencias", () => {
    expect(estadoReconteo("PENDIENTE", 0)).toEqual({ texto: "Reconteo pendiente", punto: "bg-muted" });
    expect(estadoReconteo("COINCIDE", 0)).toEqual({ texto: "Coincide", punto: "bg-estado-ok" });
    expect(estadoReconteo("CON_DIFERENCIAS", 1)).toEqual({ texto: "Con diferencias (1)", punto: "bg-estado-error" });
    expect(estadoReconteo("CON_DIFERENCIAS", 2).texto).toBe("Con diferencias (2)");
  });

  it("un código que la consola no conoce no rompe", () => {
    const desconocido = { texto: "Estado desconocido", punto: "bg-muted" };
    expect(estadoReporte("OTRO" as never)).toEqual(desconocido);
    expect(estadoReconteo("OTRO" as never, 0)).toEqual(desconocido);
    expect(textoSituacion("OTRA" as never)).toBe("Diferencia sin clasificar");
    expect(textoTotal("OTRO" as never)).toBe("—");
  });

  it("las tres situaciones y el total de cada diferencia", () => {
    expect(textoSituacion("SOLO_REPORTE")).toBe("Solo en el reporte");
    expect(textoSituacion("SOLO_RECONTEO")).toBe("Solo en el reconteo");
    expect(textoSituacion("NO_DERIVABLE")).toBe("No se pudo leer su historia");
    expect(textoTotal(null)).toBe("—");
    expect((["RECIBIDOS", "ENTREGADOS", "CON_NOVEDAD", "DEVUELTOS", "PENDIENTES"] as const).map(textoTotal)).toEqual([
      "Recibidos",
      "Entregados",
      "Con novedad",
      "Devueltos",
      "Pendientes",
    ]);
  });
});

describe("textos con contador", () => {
  it("registrados después y correcciones; la parte en cero no sale", () => {
    expect(D.registradosDespues(1, 1)).toBe("1 movimiento registrado después · 1 corrección");
    expect(D.registradosDespues(2, 2)).toBe("2 movimientos registrados después · 2 correcciones");
    expect(D.registradosDespues(2, 0)).toBe("2 movimientos registrados después");
    expect(D.registradosDespues(0, 1)).toBe("1 corrección");
    expect(D.registradosDespues(0, 0)).toBe("");
  });

  it("diferencias del reconteo", () => {
    expect(D.conDiferencias(1)).toBe("El reconteo encontró 1 diferencia. El reporte enviado no cambia.");
    expect(D.conDiferencias(2)).toBe("El reconteo encontró 2 diferencias. El reporte enviado no cambia.");
  });
});

describe("líneas del correo", () => {
  const linea = (c: CorreoReporte, todos: CorreoReporte[] = [c]) => textoCorreo(c, todos);

  it("enviado y reenviado, a 1 y a 2 correos", () => {
    expect(linea(correo({ destinatarios: 1 }))).toEqual({ texto: "Enviado el 2026-12-24 07:02 a 1 correo.", error: false });
    expect(linea(correo()).texto).toBe("Enviado el 2026-12-24 07:02 a 2 correos.");
    expect(linea(correo({ es_reenvio: true, destinatarios: 1 })).texto).toBe("Reenviado el 2026-12-24 07:02 a 1 correo.");
    expect(linea(correo({ es_reenvio: true })).texto).toBe("Reenviado el 2026-12-24 07:02 a 2 correos.");
  });

  it("pendiente, el primero y el reenvío", () => {
    const pendiente = { estado: "PENDIENTE", enviada_en: null } as const;
    expect(linea(correo(pendiente))).toEqual({ texto: "El correo está pendiente de envío.", error: false });
    expect(linea(correo({ ...pendiente, es_reenvio: true })).texto).toBe("El reenvío está pendiente de envío.");
  });

  it("reenvío fallido: dice cuándo salió el primero", () => {
    const fallido = correo({ estado: "FALLIDA", enviada_en: null, es_reenvio: true });
    const todos = [fallido, correo({ es_reenvio: true, enviada_en: "2026-12-25T13:00:00Z" }), correo()];
    expect(linea(fallido, todos)).toEqual({
      texto: "No se pudo reenviar el correo. El envío del 2026-12-24 07:02 sí salió.",
      error: true,
    });
  });

  it("nunca salió ninguno: el servicio o la falta de destinatarios", () => {
    const fallido = correo({ estado: "FALLIDA", enviada_en: null });
    expect(linea(fallido)).toEqual({
      texto: "No se pudo enviar el correo. El servicio de correo no respondió después de varios intentos.",
      error: true,
    });
    expect(linea({ ...fallido, es_reenvio: true }).texto).toBe(linea(fallido).texto);
    expect(linea({ ...fallido, sin_destinatarios: true, destinatarios: 0 })).toEqual({
      texto: "La cuenta no tiene a quién enviarle el correo.",
      error: true,
    });
  });
});

describe("textos fijos", () => {
  it("lista", () => {
    expect(T.titulo).toBe("Reporte diario");
    expect(T.descripcion).toBe(
      "Lo que recibió cada cuenta por correo. Sale cada día hacia las 7:00 y cubre el día anterior.",
    );
    expect(T.faltaTelefono).toBe("Falta el teléfono de coordinación de LUCG. Los reportes salen sin él.");
    expect(Object.values(T.columnas)).toEqual([
      "Día",
      "Cuenta",
      "Estado",
      "Reconteo",
      "Entregados",
      "Con novedad",
      "Pendientes",
      "Enviado el",
    ]);
    expect(T.vacioTitulo).toBe("Aún no hay reportes diarios");
    expect(T.vacioInstruccion).toBe(
      "Actívalo en el contrato de la cuenta. El primero sale a la mañana siguiente del primer día de vigencia.",
    );
    expect([T.datosIncompletos, T.irACuentas, T.vacioFiltrosTitulo, T.vacioFiltrosInstruccion]).toEqual([
      "Datos incompletos",
      "Ir a cuentas",
      "Ningún reporte coincide",
      "Cambia o limpia los filtros.",
    ]);
  });

  it("detalle", () => {
    expect(D.titulo("2026-12-24")).toBe("Reporte diario · 24 dic 2026");
    expect(Object.values(D.cifras)).toEqual([
      "Recibidos",
      "Entregados",
      "Con novedad",
      "Devueltos",
      "Pendientes",
      "Vencidos",
    ]);
    expect(D.coincide).toBe("El reconteo desde los eventos coincide con el reporte.");
    expect(D.reconteoPendiente).toBe("El reconteo aún no ha terminado.");
    expect(D.sinContenido).toBe("Ese día no hubo movimientos ni quedaron pendientes. No se envió correo.");
    expect(D.quedoFijo(HORA)).toBe(
      "El reporte quedó fijo el 2026-12-24 07:02. No cambia aunque se registre algo después.",
    );
    expect(D.confirmarReenvio("2026-12-24", "Aliado A")).toBe(
      "El mismo reporte del 24 dic 2026 sale otra vez a los correos actuales de Aliado A.",
    );
    expect(D.reenvioEnCurso).toBe("Reenvío en curso. El estado se actualiza cuando salga el correo.");
    expect([D.volver, D.descargar, D.reenviar, D.volverDialogo, D.agregarCorreos, D.noEncontrado]).toEqual([
      "Volver al reporte diario",
      "Descargar Excel",
      "Reenviar correo",
      "Volver",
      "Agregar correos en la ficha de la cuenta",
      "No encontramos ese reporte.",
    ]);
    expect(D.falloReenvio).toBe("No pudimos reenviar el correo. Revisa la conexión e inténtalo de nuevo.");
    expect(D.falloDescarga).toBe("No pudimos descargar el archivo. Inténtalo de nuevo.");
  });
});

describe("rechazos de la API", () => {
  it.each([
    ["REPORTE_NO_ENCONTRADO", "No encontramos ese reporte."],
    ["REPORTE_SIN_CONTENIDO", "Ese día no hubo movimientos ni quedaron pendientes. No se envió correo."],
    ["EXCEL_EN_PROCESO", "El Excel del reporte todavía se está generando. Inténtalo en unos segundos."],
    ["SIN_DESTINATARIOS", "La cuenta no tiene a quién enviarle el correo."],
    ["INTEGRIDAD_REPORTE", "El documento no coincide con su huella. Avisa a soporte."],
  ])("%s", (codigo, texto) => {
    expect(textoErrorReporte(new ErrorApi(409, codigo, "detalle de la API"), "por defecto")).toBe(texto);
  });

  it("403, código desconocido y fallo sin respuesta", () => {
    expect(textoErrorReporte(new ErrorApi(403, "SIN_PERMISO"), "x")).toBe("Tu usuario no puede hacer esta acción.");
    expect(textoErrorReporte(new ErrorApi(409, "OTRO", "Lo que dijo la API"), "x")).toBe("Lo que dijo la API");
    expect(textoErrorReporte(new Error("red"), "por defecto")).toBe("por defecto");
  });

  it("los códigos de reportes de la API que llegan a la consola tienen texto en uno de los dos archivos", async () => {
    const { textoErrorFacturables } = await import("./textosFacturables");
    // DIA_NO_TERMINADO solo sale del worker y de la línea de comandos.
    const codigos = [...erroresApi.matchAll(/__init__\(\s*"([A-Z_]+)"/g)]
      .map((m) => m[1]!)
      .filter((c) => c !== "DIA_NO_TERMINADO");
    expect(codigos.length).toBeGreaterThanOrEqual(7);
    for (const codigo of codigos) {
      const error = new ErrorApi(409, codigo);
      const textos = [textoErrorReporte(error, "-"), textoErrorFacturables(error, "-")];
      expect(textos.some((t) => t !== "-"), codigo).toBe(true);
    }
  });
});

it("no usa los términos prohibidos", () => {
  expect(fuente).not.toMatch(/paquete|cliente|\(s\)/i);
});
