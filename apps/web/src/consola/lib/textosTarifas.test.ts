import { describe, expect, it } from "vitest";
import erroresPeso from "../../../../api/app/modules/bodega/errores.py?raw";
import erroresCaptura from "../../../../api/app/modules/envios/pesos.py?raw";
import erroresTarifas from "../../../../api/app/modules/tarifas/errores.py?raw";
import { ErrorApi } from "./errores";
import {
  AVISO_PRECIO,
  CAMPO_TARIFA,
  ESTADO_TARIFA,
  MOTIVO_POR_RESOLVER,
  nombreDestino,
  TEXTOS_ASIGNAR,
  TEXTOS_PESO,
  TEXTOS_POR_RESOLVER,
  TEXTOS_PRECIO,
  TEXTOS_TARIFAS,
  textoAyudaVigencia,
  textoCambioDestino,
  textoCambioValor,
  textoCorregida,
  textoDevolucion,
  textoEfecto,
  textoEntradaPrecio,
  textoErrorTarifas,
  textoLinea,
  textoMotivo,
  textoOpcionTarifa,
  textoPesoEnvio,
  textoPesoGuardado,
  textoPrecioCreado,
  textoRedondeo,
  textoRevision,
  textoSituacionTarifa,
  textoValorTarifa,
  textoVigencia,
} from "./textosTarifas";
import fuente from "./textosTarifas.ts?raw";

type Entrada = Parameters<typeof textoEntradaPrecio>[0];

const entrada = (cambios: Partial<Entrada>): Entrada => ({
  causa: "CORRECCION",
  antes: 30000,
  despues: 3000,
  peso: null,
  destino: null,
  devolucion: null,
  motivo: null,
  autor: null,
  creado_en: "2027-01-03T12:00:00Z",
  ...cambios,
});
const destino = (municipio: string | null, zona: string | null = null) => ({ municipio, zona });

describe("contadores: con 0, 1 y 2, nunca «1 envíos»", () => {
  it.each([
    [
      TEXTOS_TARIFAS.enviosSinTarifa,
      ["0 envíos sin tarifa", "1 envío sin tarifa", "2 envíos sin tarifa"],
    ],
    [
      TEXTOS_TARIFAS.aplicaGeneral,
      [
        "Aplica a 0 cuentas sin tarifa propia.",
        "Aplica a 1 cuenta sin tarifa propia.",
        "Aplica a 2 cuentas sin tarifa propia.",
      ],
    ],
    [
      TEXTOS_TARIFAS.corregidaExito,
      [
        "Tarifa corregida. Cambió el precio de 0 envíos.",
        "Tarifa corregida. Cambió el precio de 1 envío.",
        "Tarifa corregida. Cambió el precio de 2 envíos.",
      ],
    ],
    [
      (n: number) => textoRevision({ tipo: "CORREGIDA", envios_cambiados: n }),
      [
        "Corregida: cambió el precio de 0 envíos",
        "Corregida: cambió el precio de 1 envío",
        "Corregida: cambió el precio de 2 envíos",
      ],
    ],
    [
      TEXTOS_POR_RESOLVER.asignarATodos,
      ["Asignar tarifa a los 0", "Asignar tarifa a los 1", "Asignar tarifa a los 2"],
    ],
    [
      (n: number) => TEXTOS_ASIGNAR.varios(n, "Aliado A"),
      [
        "Se asigna la misma tarifa a 0 envíos sin tarifa de Aliado A.",
        "Se asigna la misma tarifa a 1 envío sin tarifa de Aliado A.",
        "Se asigna la misma tarifa a 2 envíos sin tarifa de Aliado A.",
      ],
    ],
    [
      (n: number) => TEXTOS_ASIGNAR.efecto({ envios: n, total: 8000 }),
      ["Total de los 0 envíos: $ 8.000", "Precio: $ 8.000", "Total de los 2 envíos: $ 8.000"],
    ],
    [
      TEXTOS_ASIGNAR.exito,
      ["Tarifa asignada a 0 envíos.", "Tarifa asignada a 1 envío.", "Tarifa asignada a 2 envíos."],
    ],
  ])("%#", (texto, esperados) => {
    expect([0, 1, 2].map(texto)).toEqual(esperados);
  });

  const efecto = (envios: number, congelados = 0) =>
    textoEfecto({ envios, congelados, total_antes: 30000, total_despues: 3000 });

  it("efecto de una corrección", () => {
    const historial = "El precio anterior queda en el historial de cada envío.";
    expect(efecto(0)).toEqual({
      titulo: "Ningún envío cambia de precio.",
      total: null,
      congelados: null,
      historial: null,
      boton: "Corregir tarifa",
    });
    expect(efecto(1, 1)).toEqual({
      titulo: "Cambia el precio de 1 envío.",
      total: "Su precio pasa de $ 30.000 a $ 3.000.",
      congelados: "1 envío no cambia: está en una lista de facturables confirmada.",
      historial,
      boton: "Corregir y recalcular",
    });
    expect(efecto(2, 2)).toMatchObject({
      titulo: "Cambia el precio de 2 envíos.",
      total: "Su total pasa de $ 30.000 a $ 3.000.",
      congelados: "2 envíos no cambian: están en una lista de facturables confirmada.",
    });
    expect(efecto(0, 8).congelados).toBe("8 envíos no cambian: están en una lista de facturables confirmada.");
  });

  it("los sumandos del desglose", () => {
    const linea = (cantidad: number) =>
      textoLinea({ concepto: "KILO_ADICIONAL", cantidad, unitario: 500, subtotal: cantidad * 500 }, 5);
    expect([1, 2].map(linea)).toEqual(["1 kilo adicional × $ 500", "2 kilos adicionales × $ 500"]);
    expect(textoLinea({ concepto: "BULTO_ADICIONAL", cantidad: 1, unitario: 2000, subtotal: 2000 }, 5)).toBe(
      "1 bulto adicional × $ 2.000",
    );
  });
});

describe("cada código de la API tiene texto", () => {
  it("motivos, estados, campos y avisos", () => {
    expect(Object.values(MOTIVO_POR_RESOLVER)).toEqual([
      "Aceptado antes de la primera tarifa",
      "La cuenta no tiene tarifa",
      "No hay tarifa general",
      "El envío no tiene municipio",
      "Cobrado con el precio base",
    ]);
    expect(Object.values(ESTADO_TARIFA)).toEqual(["Vigente", "Programada", "Cerrada"]);
    expect(Object.values(CAMPO_TARIFA)).toEqual([
      "Precio base",
      "Kilos incluidos",
      "Kilo adicional",
      "Bulto adicional",
      "Devolución",
    ]);
    expect(AVISO_PRECIO).toEqual({ SIN_TARIFA: "Sin tarifa", SIN_PESO: "Sin peso" });
  });

  it("las cuatro situaciones de una cuenta", () => {
    expect(textoSituacionTarifa("CON_TARIFA")).toBeNull();
    expect(textoSituacionTarifa("ALIADO_SIN_TARIFA")).toEqual({
      tipo: "alerta",
      texto: "Este aliado no tiene tarifa. Sus envíos quedan sin tarifa hasta que se cargue una.",
    });
    expect(textoSituacionTarifa("USA_GENERAL")).toEqual({
      tipo: "info",
      texto: "Esta cuenta no tiene tarifa propia: se le cobra la tarifa general.",
    });
    expect(textoSituacionTarifa("SIN_GENERAL")).toEqual({
      tipo: "alerta",
      texto: "Esta cuenta no tiene tarifa propia y no hay tarifa general. Sus envíos quedan sin tarifa.",
    });
  });

  it("las tres ayudas de la fecha mínima", () => {
    expect(textoAyudaVigencia({ fecha: "2027-01-01", razon: "PRIMERA" })).toBe("Puede empezar hoy.");
    expect(textoAyudaVigencia({ fecha: "2027-01-02", razon: "SIGUIENTE" })).toBe(
      "Puede empezar desde mañana, 2 ene 2027.",
    );
    expect(textoAyudaVigencia({ fecha: "2027-02-02", razon: "CON_PROGRAMADA" })).toBe(
      "Ya hay una tarifa programada desde el 1 feb 2027. La nueva puede empezar desde el 2 feb 2027.",
    );
  });

  it("las seis causas del historial del precio", () => {
    expect(textoEntradaPrecio(entrada({ causa: "INICIAL", antes: null, despues: 8000 }))).toEqual({
      titulo: "Precio inicial: $ 8.000",
      cambio: null,
    });
    expect(textoEntradaPrecio(entrada({ causa: "PESO", peso: { antes: "4.000", despues: "7.200" } }))).toEqual({
      titulo: "Peso corregido, de 4 kg a 7,2 kg",
      cambio: { antes: "$ 30.000", despues: "$ 3.000" },
    });
    expect(textoEntradaPrecio(entrada({ causa: "PESO", peso: { antes: null, despues: "7.2" } })).titulo).toBe(
      "Peso corregido, de sin peso a 7,2 kg",
    );
    expect(textoEntradaPrecio(entrada({}))).toEqual({
      titulo: "Tarifa corregida",
      cambio: { antes: "$ 30.000", despues: "$ 3.000" },
    });
    expect(textoEntradaPrecio(entrada({ causa: "ASIGNACION", antes: null, despues: 8000 }))).toEqual({
      titulo: "Tarifa asignada: $ 8.000",
      cambio: null,
    });
    expect(textoEntradaPrecio(entrada({ causa: "LLEGADA", antes: 8000, despues: null }))).toEqual({
      titulo: "Llegó la llegada a bodega",
      cambio: { antes: "$ 8.000", despues: "sin tarifa" },
    });
  });

  it.each([
    ["el municipio", { antes: destino("Turbo"), despues: destino("Apartadó") }, "Cambió el destino"],
    ["solo la zona", { antes: destino("Turbo", "Centro"), despues: destino("Turbo", "Rural") }, "Cambió la zona"],
    ["ni uno ni otra", null, "Cambiaron los bultos"],
  ])("un recálculo por destino nombra solo lo que cambió: %s", (_, cambio, titulo) => {
    expect(textoEntradaPrecio(entrada({ causa: "DESTINO", destino: cambio })).titulo).toBe(titulo);
  });

  it("sin tarifa antes o después no se sabe qué cambió y se nombran los tres", () => {
    expect(textoEntradaPrecio(entrada({ causa: "DESTINO", despues: null })).titulo).toBe(
      "Cambió el destino, la zona o los bultos",
    );
  });

  it.each(["DESTINO", "CORRECCION"] as const)("%s que solo cambia la devolución muestra la devolución", (causa) => {
    const e = textoEntradaPrecio(
      entrada({ causa, antes: 8000, despues: 8000, devolucion: { antes: 4000, despues: null } }),
    );
    expect(e.titulo).toContain("la devolución");
    expect(e.cambio).toEqual({ antes: "$ 4.000", despues: "no se cobra" });
  });

  it("los tres casos de la devolución", () => {
    expect(textoDevolucion({ caso: "DEVOLUCION_COBRADA", valor: 4000 })).toEqual([
      "Se devolvió: el precio de la entrega no se cobra.",
      "Devolución: $ 4.000",
    ]);
    expect(textoDevolucion({ caso: "DEVOLUCION_SIN_COBRO", valor: null })[1]).toBe("Devolución: no se cobra");
    expect(textoDevolucion({ caso: "ENTREGA_PARCIAL", valor: null })).toEqual([
      "Se cobra la entrega; la devolución no se cobra aparte.",
    ]);
  });

  const codigos = [erroresTarifas, erroresPeso, erroresCaptura]
    .flatMap((py) => [...py.matchAll(/__init__\(\s*"([A-Z_]+)"/g)].map((m) => m[1]!))
    .filter((c) => c.includes("TARIFA") || c.includes("PESO") || /^(SIN_CAMBIOS|EFECTO_|ENVIO_)/.test(c));

  it("la lista de códigos se lee de la API", () => {
    expect(codigos).toEqual(
      expect.arrayContaining(["TARIFAS_OCUPADAS", "EFECTO_CAMBIO", "TARIFA_CAMBIO", "ENVIO_CON_PRECIO", "PESO_INVALIDO"]),
    );
  });

  it.each(codigos)("%s", (codigo) => {
    expect(textoErrorTarifas(new ErrorApi(409, codigo), "por defecto")).not.toBe("por defecto");
  });

  it("los del UI-SPEC, al pie de la letra", () => {
    const texto = (codigo: string) => textoErrorTarifas(new ErrorApi(409, codigo, "de la API"), "x");
    expect(texto("TARIFAS_OCUPADAS")).toBe(
      "Hay envíos registrándose en este momento y no se cambió nada. Intenta de nuevo.",
    );
    expect(texto("EFECTO_CAMBIO")).toBe(
      "Los envíos cambiaron mientras revisabas y no se aplicó nada. Revisa las cifras nuevas.",
    );
    expect(texto("TARIFA_CAMBIO")).toBe("Otra persona cambió esta tarifa. Recarga la página y revisa los valores.");
    expect(texto("ENVIO_CON_PRECIO")).toBe("Este envío ya tiene precio.");
    const retroactiva = new ErrorApi(422, "TARIFA_RETROACTIVA", "de la API", { fecha_minima: "2027-01-02" });
    expect(textoErrorTarifas(retroactiva, "x")).toBe("La tarifa no puede empezar antes del 2 ene 2027.");
  });
});

describe("un código que la consola no conoce da el texto genérico y no rompe", () => {
  const nuevo = "OTRO" as never;

  it("motivo, situación, revisión, causa, concepto y devolución", () => {
    expect(textoMotivo(nuevo)).toBe("Motivo desconocido");
    expect(textoSituacionTarifa(nuevo)).toEqual({ tipo: "info", texto: "Situación desconocida" });
    expect(textoRevision({ tipo: nuevo, envios_cambiados: 0 })).toBe("Cambio");
    expect(textoEntradaPrecio(entrada({ causa: nuevo })).titulo).toBe("Cambió el precio");
    expect(textoLinea({ concepto: nuevo, cantidad: 1, unitario: 1, subtotal: 1 }, null)).toBe("Otro concepto");
    expect(textoDevolucion({ caso: nuevo, valor: null })).toEqual([]);
  });

  it("errores: 403, el detalle de la API y el texto por defecto", () => {
    expect(textoErrorTarifas(new ErrorApi(403, "SIN_PERMISO"), "x")).toBe("Tu usuario no puede hacer esta acción.");
    expect(textoErrorTarifas(new ErrorApi(409, "OTRO", "Lo que dijo la API"), "x")).toBe("Lo que dijo la API");
    expect(textoErrorTarifas(new Error("red"), "por defecto")).toBe("por defecto");
  });
});

describe("valores, fechas y peso", () => {
  it("vigencia, destino, corrección y opciones de tarifa", () => {
    expect(textoVigencia("2027-01-01", "2027-03-31")).toBe("Del 1 ene 2027 al 31 mar 2027");
    expect(textoVigencia("2027-01-01", null)).toBe("Desde el 1 ene 2027");
    expect([nombreDestino(null, null), nombreDestino("Turbo", null), nombreDestino("Turbo", "Centro")]).toEqual([
      "Todos los destinos",
      "Turbo",
      "Turbo · Centro",
    ]);
    // La hora llega en UTC: el día es el de Bogotá.
    expect(textoCorregida("2027-01-04T03:00:00Z")).toBe("Sí, 3 ene 2027");
    expect(textoCorregida(null)).toBe("No");
    const opcion = { id: "t1", general: false, vigente_desde: "2027-01-01", vigente_hasta: null, base: 8000 };
    expect(textoOpcionTarifa(opcion)).toBe("Desde el 1 ene 2027 · $ 8.000 base");
    expect(textoOpcionTarifa({ ...opcion, general: true })).toBe("Tarifa general desde el 1 ene 2027 · $ 8.000 base");
  });

  it("un componente sin valor o en 0 dice «No se cobra»", () => {
    expect(textoValorTarifa("DEVOLUCION", null)).toBe("No se cobra");
    expect(textoValorTarifa("KILO_ADICIONAL", 0)).toBe("No se cobra");
    expect(textoValorTarifa("BULTO_ADICIONAL", 2000)).toBe("$ 2.000");
    expect(textoValorTarifa("KILOS_INCLUIDOS", 5)).toBe("5 kg");
    expect(textoValorTarifa("KILOS_INCLUIDOS", 0)).toBe("0 kg");
    expect(textoValorTarifa("KILOS_INCLUIDOS", null)).toBe("El peso no cambia el precio");
  });

  it("lo que cambió una revisión", () => {
    expect(textoCambioValor({ campo: "BASE", antes: 30000, despues: 3000 })).toEqual({
      etiqueta: "Precio base",
      antes: "$ 30.000",
      despues: "$ 3.000",
    });
    const cambio = { municipio: "Turbo", zona: null, valores: [] };
    expect(textoCambioDestino({ ...cambio, tipo: "NUEVO" })).toBe("Turbo: excepción nueva");
    expect(textoCambioDestino({ ...cambio, tipo: "QUITADO" })).toBe("Turbo: sin excepción");
    expect(textoCambioDestino({ ...cambio, tipo: "CAMBIADO" })).toBeNull();
  });

  it("el peso del envío y el redondeo", () => {
    expect(textoPesoEnvio("7.200", "DECLARADO")).toBe("7,2 kg · declarado");
    expect(textoPesoEnvio("7.200", "CORREGIDO")).toBe("7,2 kg · corregido en LUCG");
    expect(textoPesoEnvio(null, null)).toBe("Sin peso registrado");
    expect(TEXTOS_PESO.actual("4", "DECLARADO")).toBe("Peso actual: 4 kg, declarado.");
    expect(TEXTOS_PESO.actual(null, null)).toBe("Sin peso registrado.");
    expect(textoRedondeo({ peso_kg: "7.2", exceso_kg: "2.2", cobrados: 3 })).toBe(
      "Pesa 7,2 kg: 2,2 kg por encima de los incluidos se cobran como 3.",
    );
  });

  it("la línea del precio al crear un envío", () => {
    expect(textoPrecioCreado({ situacion: "CON_PRECIO", total: 11500 })).toBe("Precio: $ 11.500, antes de impuestos");
    expect(textoPrecioCreado({ situacion: "SIN_TARIFA", total: null })).toBe(
      "Este envío quedó sin tarifa. Se puede operar igual.",
    );
    expect(textoPrecioCreado({ situacion: "PRECIO_AL_LLEGAR", total: null })).toBeNull();
  });

  it("al guardar el peso: el precio solo si la API lo mandó", () => {
    const precio = (anterior: number | null, nuevo: number | null, en_lista_confirmada = false) =>
      textoPesoGuardado("7.200", { anterior, nuevo, en_lista_confirmada });
    expect(textoPesoGuardado("7.200", null)).toBe("Peso guardado: 7,2 kg.");
    expect(precio(8000, 9500)).toBe("Peso guardado: 7,2 kg. Precio: $ 8.000 → $ 9.500.");
    expect(precio(8000, 8000)).toBe("Peso guardado: 7,2 kg. El precio no cambia.");
    expect(precio(8000, 8000, true)).toBe(
      "Peso guardado: 7,2 kg. El precio no cambia: el envío está en una lista de facturables confirmada.",
    );
    expect(precio(null, null)).toBe("Peso guardado: 7,2 kg. El precio no cambia.");
  });

  it("el diálogo de peso no habla de precio ni de tarifa: bodega lo usa", () => {
    const { titulo, campo, guia, actual, variosBultos, guardar, cancelar, falta } = TEXTOS_PESO;
    const dialogo = [titulo, campo, guia("G-1"), actual("4", "CORREGIDO"), variosBultos(2), guardar, cancelar, falta];
    expect(dialogo.join(" ")).not.toMatch(/precio|tarifa/i);
  });
});

it("el módulo no usa las formas ni las palabras que el contrato prohíbe", () => {
  expect(fuente).not.toMatch(/env[ií]o\(s\)|\b1 env[ií]os\b|\bflete\b|\bfactura\b|\bpaquete/i);
  expect(TEXTOS_PRECIO.sinValor).toBe("—");
});
