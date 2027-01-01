import { describe, expect, it } from "vitest";
import { ErrorApi } from "./errores";
import fuente from "./textosFacturables.ts?raw";
import {
  TEXTOS_FACTURABLES as T,
  textoConfirmacion,
  textoErrorFacturables,
  textoVerificacion,
  textosSegunHecho,
} from "./textosFacturables";

const ENTREGA = { es_entrega: true, nombre: "Entregado" };
const OTRO = { es_entrega: false, nombre: "Recibido en bodega" };

describe("verificación previa", () => {
  it.each([
    ["MES_NO_TERMINADO", "El mes ya terminó", "El mes aún no termina", "El mes aún no termina"],
    [
      "MES_ANTERIOR_SIN_CONFIRMAR",
      "Los meses anteriores están confirmados",
      "Hay 1 mes anterior por confirmar",
      "Hay 2 meses anteriores por confirmar",
    ],
    ["IMPORTACIONES_SIN_TERMINAR", "Las importaciones terminaron", "1 importación sin terminar", "2 importaciones sin terminar"],
    [
      "CONFLICTOS_ABIERTOS",
      "No hay conflictos abiertos",
      "1 conflicto abierto puede cambiar esta lista",
      "2 conflictos abiertos pueden cambiar esta lista",
    ],
    ["ENVIOS_POR_REVISAR", "No hay envíos por revisar", "1 envío por revisar no suma", "2 envíos por revisar no suman"],
    [
      "ENVIOS_SIN_TARIFA",
      "Todos los envíos tienen tarifa",
      "1 envío sin tarifa va sin valor",
      "2 envíos sin tarifa van sin valor",
    ],
    [
      "ENVIOS_SIN_PESO",
      "No hay envíos sin peso",
      "1 envío sin peso va con el precio base",
      "2 envíos sin peso van con el precio base",
    ],
  ] as const)("%s", (codigo, cumplido, uno, dos) => {
    expect(textoVerificacion({ codigo, cumplido: true, conteo: 0 })).toBe(cumplido);
    expect(textoVerificacion({ codigo, cumplido: false, conteo: 1 })).toBe(uno);
    expect(textoVerificacion({ codigo, cumplido: false, conteo: 2 })).toBe(dos);
  });

  it("un código desconocido da un texto genérico", () => {
    const codigo = "OTRO" as never;
    expect(textoVerificacion({ codigo, cumplido: true, conteo: 0 })).toBe("Revisión cumplida");
    expect(textoVerificacion({ codigo, cumplido: false, conteo: 3 })).toBe("Hay una revisión pendiente");
  });

  it("enlaces y marca de bloqueo", () => {
    expect(T.irAMes("2026-11")).toBe("Ir a noviembre de 2026");
    expect([T.verImportaciones, T.verConflictos, T.bloqueaConfirmacion]).toEqual([
      "Ver importaciones",
      "Ver conflictos de todas las cuentas",
      "Bloquea la confirmación",
    ]);
  });
});

describe("textos con contador", () => {
  it("tarjeta de bultos", () => {
    expect(T.deBultos(1)).toBe("de 1 bulto");
    expect(T.deBultos(2)).toBe("de 2 bultos");
  });

  it("corregidos después de confirmar", () => {
    expect(T.avisoCorregidos(1)).toBe(
      "1 envío de esta lista se corrigió después de confirmarla. La lista no cambia: tenlo en cuenta al cobrar.",
    );
    expect(T.avisoCorregidos(2)).toBe(
      "2 envíos de esta lista se corrigieron después de confirmarla. La lista no cambia: tenlo en cuenta al cobrar.",
    );
    expect(T.porRevisarTitulo(2)).toBe("Por revisar (2)");
    expect(T.corregidosTitulo(1)).toBe("Corregidos después de confirmar (1)");
  });

  const cuerpo = (envios: number, bultos: number, porRevisar: number, hecho = ENTREGA) =>
    textoConfirmacion({ cuenta: "Aliado A", envios, bultos, porRevisar, hecho });
  const conValores = (total: number | null, sinTarifa: number) =>
    textoConfirmacion({ cuenta: "Aliado A", envios: 2, bultos: 2, porRevisar: 0, hecho: ENTREGA, total, sinTarifa });
  const FIJA =
    "La lista queda fija y no se puede cambiar ni volver a abrir. Lo que llegue después entra en el siguiente mes por confirmar.";

  it("cuerpo de la confirmación, en singular y en plural", () => {
    expect(cuerpo(1, 1, 0)).toBe(`Aliado A: 1 envío y 1 bulto entregado. ${FIJA}`);
    expect(cuerpo(2, 3, 0)).toBe(`Aliado A: 2 envíos y 3 bultos entregados. ${FIJA}`);
    expect(cuerpo(2, 2, 1)).toBe(`Aliado A: 2 envíos y 2 bultos entregados. ${FIJA} 1 envío por revisar queda por fuera.`);
    expect(cuerpo(2, 2, 2)).toContain(" 2 envíos por revisar quedan por fuera.");
  });

  it("con valores dice el total y cuántos quedan sin valor", () => {
    const INICIO = "Aliado A: 2 envíos y 2 bultos entregados.";
    expect(conValores(34000, 0)).toBe(`${INICIO} Total: $ 34.000, antes de impuestos. ${FIJA}`);
    expect(conValores(34000, 1)).toBe(
      `${INICIO} Total: $ 34.000, antes de impuestos. 1 envío sin tarifa queda sin valor en esta lista y no se podrá ` +
        `corregir después. ${FIJA}`,
    );
    // Sin ningún valor no se anuncia un total.
    expect(conValores(null, 2)).toBe(
      `${INICIO} 2 envíos sin tarifa quedan sin valor en esta lista y no se podrán corregir después. ${FIJA}`,
    );
  });

  it("tarjetas con valores", () => {
    expect(T.detalleTotal({ sin_tarifa: 0, devueltos_cobrados: 0, total_entregas: 10, total_devoluciones: 0 })).toBe("Antes de impuestos");
    expect(T.detalleTotal({ sin_tarifa: 2, devueltos_cobrados: 1, total_entregas: 1200000, total_devoluciones: 34000 })).toBe(
      "Antes de impuestos. No incluye 2 envíos sin tarifa. Entregas $ 1.200.000 · Devoluciones $ 34.000",
    );
    expect([0, 1, 2].map(T.devueltosCobrados)).toEqual(["No se cobran", "1 se cobra", "2 se cobran"]);
  });

  it("descripción con valores, y sin la frase mientras no se sabe", () => {
    const BASE = "Envíos que se cobran a una cuenta en un mes, por la fecha real de la entrega.";
    expect(textosSegunHecho(ENTREGA, true).descripcion).toBe(`${BASE} Valores antes de impuestos; no es una factura.`);
    expect(textosSegunHecho(ENTREGA, false).descripcion).toBe(`${BASE} Sin valores.`);
    expect(textosSegunHecho(undefined).descripcion).toBe(BASE);
    expect(textosSegunHecho(OTRO, true).descripcion).toContain("Recibido en bodega. Valores antes de impuestos;");
  });

  it("si no se factura la entrega, los textos son neutros", () => {
    expect(cuerpo(1, 1, 0, OTRO)).toBe(`Aliado A: 1 envío. ${FIJA}`);
    expect(cuerpo(2, 3, 0, OTRO)).toBe(`Aliado A: 2 envíos. ${FIJA}`);
    expect(textosSegunHecho(OTRO, false)).toEqual({
      descripcion:
        "Envíos que se cobran a una cuenta en un mes, por la fecha real del hecho que se factura: Recibido en bodega. Sin valores.",
      vacioInstruccion: "Aparecen aquí cuando ocurre en ese mes el hecho que se factura. Prueba con otro mes.",
    });
  });

  it("con la entrega, o sin saberlo aún, hablan de entregas", () => {
    const deEntrega = {
      descripcion: "Envíos que se cobran a una cuenta en un mes, por la fecha real de la entrega. Sin valores.",
      vacioInstruccion: "Aparecen aquí cuando se registran entregas de ese mes. Prueba con otro mes.",
    };
    expect(textosSegunHecho(ENTREGA, false)).toEqual(deEntrega);
    expect(textosSegunHecho(undefined, false)).toEqual(deEntrega);
  });
});

describe("textos fijos y mes", () => {
  it("selectores, estado y vacíos", () => {
    expect(T.opcionMes("2026-11", "CONFIRMADA")).toBe("noviembre de 2026 (confirmada)");
    expect(T.opcionMes("2026-12", "BORRADOR")).toBe("diciembre de 2026 (borrador)");
    expect(T.tituloConfirmar("2026-11")).toBe("Confirmar facturables de noviembre de 2026");
    expect(T.vacioMesTitulo("2026-11")).toBe("No hay envíos facturables en noviembre de 2026");
    expect([T.sinCuentaTitulo, T.sinCuentaInstruccion]).toEqual([
      "Elige una cuenta",
      "Los facturables se revisan y se confirman por cuenta y mes.",
    ]);
    expect(T.borrador).toBe("Borrador: las cifras pueden cambiar hasta que se confirme la lista.");
    expect(T.confirmada("2026-12-24T12:02:00Z", "Ana")).toBe(
      "Lista confirmada el 2026-12-24 07:02 por Ana. No cambia ni se vuelve a abrir.",
    );
    expect(T.confirmada("2026-12-24T12:02:00Z", null)).toBe(
      "Lista confirmada el 2026-12-24 07:02. No cambia ni se vuelve a abrir.",
    );
    expect(T.municipio("")).toBe("Sin municipio");
    expect(T.municipio("Apartadó")).toBe("Apartadó");
  });

  it("tarjetas, secciones y acciones", () => {
    expect(Object.values(T.tarjetas)).toEqual([
      "Envíos facturables",
      "Bultos entregados",
      "De periodo anterior",
      "Por revisar",
      "Devueltos",
      "Total",
      "Sin tarifa",
      "Sin peso",
    ]);
    expect([T.incluidos, T.noSuman, T.seInforman]).toEqual([
      "Incluidos en los facturables",
      "No suman",
      "Se informan, no suman",
    ]);
    expect(T.ayudaPorRevisar).toBe("No suman mientras sigan así. El motivo dice qué revisar en cada uno.");
    expect(T.resuelveBloqueos).toBe("Resuelve los bloqueos de la verificación para poder confirmar la lista.");
    expect(T.sinFacturables).toBe("No hay envíos facturables para confirmar en este mes.");
    expect([T.descargarBorrador, T.descargarExcel, T.confirmar, T.seguirRevisando, T.exito]).toEqual([
      "Descargar borrador",
      "Descargar Excel",
      "Confirmar lista",
      "Seguir revisando",
      "Lista de facturables confirmada.",
    ]);
  });
});

describe("rechazos de la API", () => {
  it.each([
    ["LISTA_CAMBIO", "La lista cambió mientras la revisabas y no se confirmó. Revisa las cifras nuevas y confirma otra vez."],
    ["LISTA_BLOQUEADA", "Resuelve los bloqueos de la verificación para poder confirmar la lista."],
    ["LISTA_SIN_FACTURABLES", "No hay envíos facturables para confirmar en este mes."],
    ["LISTA_SIN_VALORES", "Esta lista se confirmó sin valores."],
    ["LISTA_OCUPADA", "Hay envíos de esta lista cambiando en este momento. Intenta de nuevo."],
    ["INTEGRIDAD_REPORTE", "El documento no coincide con su huella. Avisa a soporte."],
    ["CUENTA_NO_ENCONTRADA", "No encontramos esa cuenta."],
    ["EXPORTACION_DEMASIADO_GRANDE", "El mes tiene demasiadas filas para un solo archivo. Avisa a soporte."],
  ])("%s", (codigo, texto) => {
    expect(textoErrorFacturables(new ErrorApi(409, codigo, "detalle de la API"), "por defecto")).toBe(texto);
  });

  it("403 y código desconocido", () => {
    expect(textoErrorFacturables(new ErrorApi(403, "SIN_PERMISO"), "x")).toBe("Tu usuario no puede hacer esta acción.");
    expect(textoErrorFacturables(new Error("red"), T.falloConfirmar)).toBe(
      "No pudimos confirmar la lista. Revisa la conexión e inténtalo de nuevo.",
    );
  });
});

it("no usa los términos prohibidos", () => {
  expect(fuente).not.toMatch(/paquete|cliente|\(s\)|\bcorte\b/i);
});
