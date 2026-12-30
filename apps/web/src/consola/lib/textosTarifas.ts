import type { components } from "@lucg/api-client";
import { ErrorApi } from "./errores";
import { MIN_MOTIVO } from "./etiquetas";
import { diaAnterior, diaBogota, fechaCorta, kilos, mesTexto, pesos } from "./formato";
import { textoRechazo } from "./textosReportes";

// Textos de las tarifas de cuenta, del precio del envío y del peso (5.1; UI-SPEC, superficies 1 a 7). Solo presentación
// (regla 5): cifras, situación, motivo y acciones vienen de la API. Los mapas van tipados con sus códigos: uno nuevo
// rompe el tipo; uno que llegue sin estar (API más nueva) da un texto genérico.

type Esquemas = components["schemas"];
export type PrecioEnvio = Esquemas["PrecioEnvioOut"];
type LineaPrecio = Esquemas["LineaPrecioOut"];
type TarifaDelPrecio = Esquemas["TarifaDelPrecioOut"];
type PanelTarifas = Esquemas["PanelTarifasOut"];
type Revision = Esquemas["RevisionTarifaOut"];
type CambioPrecio = Esquemas["CambioPrecioOut"];
type PesoOrigen = Esquemas["EnvioOut"]["peso_origen"];
type CampoTarifa = Esquemas["CambioValorOut"]["campo"];
/** Dos textos para «antes → después»: la pantalla pone la flecha con `aria-hidden` y el «de… a…» del lector. */
export type AntesDespues = { antes: string; despues: string };

const envios = (n: number) => (n === 1 ? "1 envío" : `${n} envíos`);
/** El texto del código, o el genérico si la API es más nueva que la consola. */
const deCodigo = <T>(mapa: Record<string, T>, codigo: string, generico: T): T => mapa[codigo] ?? generico;

const SIN_TARIFA = "Sin tarifa";
const SIN_PESO = "Sin peso";
const SIN_PESO_REGISTRADO = "Sin peso registrado";
const TODOS_LOS_DESTINOS = "Todos los destinos";
const CANCELAR = "Cancelar";
const ASIGNAR = "Asignar tarifa";
const CORREGIR_PESO = "Corregir peso";
const CORREGIR_TARIFA = "Corregir tarifa";
const VER_TARIFA_GENERAL = "Ver tarifa general";
const MOTIVO_MINIMO = `Escribe al menos ${MIN_MOTIVO} caracteres.`;

export const TEXTOS_PRECIO = {
  titulo: "Precio",
  sinValor: "—",
  antesDeImpuestos: "Antes de impuestos",
  total: "Total",
  tarifa: "Tarifa",
  sinTarifa: SIN_TARIFA,
  sinPeso: SIN_PESO,
  alLlegar: "El precio se calcula cuando llegue a bodega.",
  servicio: "Servicio",
  peso: "Peso",
  asignar: ASIGNAR,
  historial: "Historial del precio",
  /** `periodo` es `AAAA-MM`. */
  enLista: (periodo: string) => `En la lista de facturables de ${mesTexto(periodo)}. El precio ya no cambia.`,
} as const;

export const MOTIVO_SIN_TARIFA: Record<NonNullable<PrecioEnvio["motivo"]>, string> = {
  ANTERIOR_A_LA_TARIFA: "Aceptado antes de la primera tarifa",
  CUENTA_SIN_TARIFA: "La cuenta no tiene tarifa",
  SIN_TARIFA_GENERAL: "No hay tarifa general",
  SIN_DESTINO: "El envío no tiene municipio",
};

/** Los de «Precios por resolver»: los de un envío sin tarifa y el de uno sin peso (superficie 5). */
export const MOTIVO_POR_RESOLVER: Record<Esquemas["PrecioPorResolverOut"]["motivo"], string> = {
  ...MOTIVO_SIN_TARIFA,
  SIN_PESO: "Cobrado con el precio base",
};

export const textoMotivo = (codigo: Esquemas["PrecioPorResolverOut"]["motivo"]) =>
  deCodigo(MOTIVO_POR_RESOLVER, codigo, "Motivo desconocido");

const porUnidad = (uno: string, varios: string) => (l: LineaPrecio) =>
  `${l.cantidad} ${l.cantidad === 1 ? uno : varios} × ${pesos(l.unitario)}`;

const LINEA: Record<LineaPrecio["concepto"], (l: LineaPrecio, kilosIncluidos: number | null) => string> = {
  // Con 0 kilos incluidos, «hasta 0 kg» no dice nada.
  BASE: (_, incluidos) => (incluidos ? `Precio base, hasta ${kilos(incluidos)}` : "Precio base"),
  KILO_ADICIONAL: porUnidad("kilo adicional", "kilos adicionales"),
  BULTO_ADICIONAL: porUnidad("bulto adicional", "bultos adicionales"),
};

export const textoLinea = (l: LineaPrecio, kilosIncluidos: number | null) =>
  deCodigo(LINEA, l.concepto, () => "Otro concepto")(l, kilosIncluidos);

/** «De la cuenta, desde el 1 ene 2027 · Turbo». Sin destino aplicado (SIN_DESTINO) no lo nombra. */
export function textoTarifa({ general, vigente_desde, destino }: TarifaDelPrecio): string {
  const origen = `${general ? "General" : "De la cuenta"}, desde el ${fechaCorta(vigente_desde)}`;
  if (!destino) return origen;
  return `${origen} · ${[destino.municipio, destino.zona].filter(Boolean).join(", ") || TODOS_LOS_DESTINOS}`;
}

const FALTA_LLEGADA = "provisional: falta la llegada.";
export const textoAceptado = (fecha: string, provisional: boolean) =>
  `Aceptado el ${fechaCorta(fecha)}${provisional ? `, ${FALTA_LLEGADA}` : ""}`;

export const textoRedondeo = ({ peso_kg, exceso_kg, cobrados }: Esquemas["RedondeoPrecioOut"]) =>
  `Pesa ${kilos(peso_kg)}: ${kilos(exceso_kg)} por encima de los incluidos se cobran como ${cobrados}.`;

const cobroDevolucion = (valor: number | null) => (valor === null ? "no se cobra" : pesos(valor));
const devolvioTodo = "Se devolvió: el precio de la entrega no se cobra.";
const DEVOLUCION: Record<Esquemas["DevolucionPrecioOut"]["caso"], (valor: number | null) => string[]> = {
  DEVOLUCION_COBRADA: (valor) => [devolvioTodo, `Devolución: ${cobroDevolucion(valor)}`],
  DEVOLUCION_SIN_COBRO: () => [devolvioTodo, "Devolución: no se cobra"],
  ENTREGA_PARCIAL: () => ["Se cobra la entrega; la devolución no se cobra aparte."],
};

/** Las líneas de la devolución, en orden; ninguna con un caso desconocido. */
export const textoDevolucion = ({ caso, valor }: Esquemas["DevolucionPrecioOut"]) =>
  deCodigo(DEVOLUCION, caso, () => [])(valor);

const totalOSinTarifa = (total: number | null) => (total === null ? "sin tarifa" : pesos(total));
const pesoOSinPeso = (peso: string | null) => (peso === null ? "sin peso" : kilos(peso));

/**
 * Solo lo que cambió. `destino` es el de la fila de la tarifa, no el del envío: sin municipio es «todos los destinos» y no
 * dice si el envío cambió de municipio o de zona. Sin los dos precios, la API no lo manda.
 */
function queCambio({ antes, despues, destino }: CambioPrecio): string {
  if (antes === null || despues === null) return "Cambió el destino, la zona o los bultos";
  if (!destino) return "Cambiaron los bultos";
  const [previo, nuevo] = [destino.antes.municipio, destino.despues.municipio];
  if (!previo || !nuevo) return "Cambió el destino o la zona";
  return previo === nuevo ? "Cambió la zona" : "Cambió el destino";
}

const CAUSA: Record<CambioPrecio["causa"], (c: CambioPrecio) => string> = {
  INICIAL: (c) => `Precio inicial: ${totalOSinTarifa(c.despues)}`,
  PESO: ({ peso }) =>
    peso ? `Peso corregido, de ${pesoOSinPeso(peso.antes)} a ${pesoOSinPeso(peso.despues)}` : "Peso corregido",
  CORRECCION: () => "Tarifa corregida",
  ASIGNACION: (c) => `Tarifa asignada: ${totalOSinTarifa(c.despues)}`,
  LLEGADA: () => "Llegó la llegada a bodega",
  DESTINO: queCambio,
};

/** `cambio` es el del precio y `devolucion` el de lo que se cobra por devolver, en su propia línea; nulo no se muestra. */
type EntradaPrecio = { titulo: string; cambio: AntesDespues | null; devolucion: AntesDespues | null };

/** Una entrada del historial del precio; el motivo, el autor y la hora los pinta la pantalla. */
export function textoEntradaPrecio(c: CambioPrecio): EntradaPrecio {
  const titulo = deCodigo(CAUSA, c.causa, () => "Cambio")(c);
  // Su título ya dice el precio: no hay un «antes».
  if (c.causa === "INICIAL" || c.causa === "ASIGNACION") return { titulo, cambio: null, devolucion: null };
  const devolucion = c.devolucion && {
    antes: cobroDevolucion(c.devolucion.antes),
    despues: cobroDevolucion(c.devolucion.despues),
  };
  if (c.antes !== c.despues) {
    return { titulo, cambio: { antes: totalOSinTarifa(c.antes), despues: totalOSinTarifa(c.despues) }, devolucion };
  }
  // La API guarda la entrada aunque el total quede igual.
  if (devolucion) return { titulo, cambio: null, devolucion };
  const igual = c.despues === null ? "sigue sin tarifa" : "el precio no cambió";
  return { titulo: `${titulo}: ${igual}`, cambio: null, devolucion: null };
}

// --- Tarifas de la cuenta, general y detalle (superficies 1 a 3) ---

export const ESTADO_TARIFA: Record<Esquemas["TarifaResumenOut"]["estado"], string> = {
  VIGENTE: "Vigente",
  PROGRAMADA: "Programada",
  CERRADA: "Cerrada",
};

type SinTarifaPropia = Exclude<PanelTarifas["situacion"], "CON_TARIFA">;
type AvisoSituacion = { tipo: "info" | "alerta"; texto: string };
const SITUACION: Record<SinTarifaPropia, AvisoSituacion> = {
  ALIADO_SIN_TARIFA: {
    tipo: "alerta",
    texto: "Este aliado no tiene tarifa. Sus envíos quedan sin tarifa hasta que se cargue una.",
  },
  USA_GENERAL: { tipo: "info", texto: "Esta cuenta no tiene tarifa propia: se le cobra la tarifa general." },
  SIN_GENERAL: {
    tipo: "alerta",
    texto: "Esta cuenta no tiene tarifa propia y no hay tarifa general. Sus envíos quedan sin tarifa.",
  },
};

/** El aviso de la cuenta; null si tiene tarifa vigente. Con USA_GENERAL va además el enlace a la general. */
export const textoSituacionTarifa = (s: PanelTarifas["situacion"]) =>
  s === "CON_TARIFA"
    ? null
    : deCodigo<AvisoSituacion>(SITUACION, s, { tipo: "info", texto: "Situación desconocida" });

export const CAMPO_TARIFA: Record<CampoTarifa, string> = {
  BASE: "Precio base",
  KILOS_INCLUIDOS: "Kilos incluidos",
  KILO_ADICIONAL: "Kilo adicional",
  BULTO_ADICIONAL: "Bulto adicional",
  DEVOLUCION: "Devolución",
};

/** La celda de un valor. En devolución y adicionales, 0 es «no se cobra»; sin kilos incluidos no hay kilo adicional. */
export function textoValorTarifa(campo: CampoTarifa, valor: number | null): string {
  if (campo === "KILOS_INCLUIDOS") return valor === null ? "El peso no cambia el precio" : kilos(valor);
  return valor ? pesos(valor) : "No se cobra";
}

/** «Todos los destinos», «Turbo» o «Turbo · Centro». */
export const nombreDestino = (municipio: string | null, zona: string | null) =>
  municipio ? [municipio, zona].filter(Boolean).join(" · ") : TODOS_LOS_DESTINOS;

export const textoCambioValor = ({ campo, antes, despues }: Esquemas["CambioValorOut"]) => ({
  etiqueta: deCodigo(CAMPO_TARIFA, campo, "Valor"),
  antes: textoValorTarifa(campo, antes),
  despues: textoValorTarifa(campo, despues),
});

/** «Turbo: excepción nueva» o «Turbo: sin excepción»; null si cambió valores y se listan uno a uno. */
export function textoCambioDestino({ municipio, zona, tipo }: Esquemas["CambioDestinoOut"]): string | null {
  if (tipo === "NUEVO") return `${nombreDestino(municipio, zona)}: excepción nueva`;
  if (tipo === "QUITADO") return `${nombreDestino(municipio, zona)}: sin excepción`;
  return null;
}

const REVISION: Record<Revision["tipo"], (cambiados: number) => string> = {
  CREADA: () => "Creada",
  EDITADA: () => "Editada antes de empezar",
  CORREGIDA: (n) => `Corregida: cambió el precio de ${envios(n)}`,
};

export const textoRevision = ({ tipo, envios_cambiados }: Pick<Revision, "tipo" | "envios_cambiados">) =>
  deCodigo(REVISION, tipo, () => "Cambio")(envios_cambiados);

export const textoVigencia = (desde: string, hasta: string | null) =>
  hasta ? `Del ${fechaCorta(desde)} al ${fechaCorta(hasta)}` : `Desde el ${fechaCorta(desde)}`;

/** La columna «Corregida»: el día de Bogotá de la última corrección. */
export const textoCorregida = (en: string | null) =>
  en ? `Sí, ${diaBogota(en)}` : "No";

export const TEXTOS_TARIFAS = {
  pestana: "Tarifas",
  titulo: "Tarifas",
  nueva: "Nueva tarifa",
  general: "Tarifa general",
  descripcionGeneral:
    "Se cobra a los clientes directos, ocasionales y tiendas que no tienen tarifa propia. No se aplica a los aliados.",
  verGeneral: VER_TARIFA_GENERAL,
  enviosSinTarifa: (n: number) => `${envios(n)} sin tarifa`,
  verPorResolver: "Ver precios por resolver",
  vigenteDesde: (fecha: string) => `Vigente desde el ${fechaCorta(fecha)}`,
  valoresAntes: "Valores en pesos, antes de impuestos.",
  historial: "Historial",
  columnasHistorial: {
    desde: "Vigente desde",
    hasta: "Vigente hasta",
    estado: "Estado",
    base: "Precio base",
    excepciones: "Excepciones",
    corregida: "Corregida",
  },
  sinFechaDeCierre: "Sin fecha de cierre",
  /** Nombre accesible del enlace de una fila del historial. */
  verDesde: (fecha: string) => `Ver tarifa desde el ${fechaCorta(fecha)}`,
  tablaValores: "Valores de la tarifa",
  columnasValores: {
    destino: "Destino",
    base: "Precio base",
    kilosIncluidos: "Kilos incluidos",
    kiloAdicional: "Kilo adicional",
    bultoAdicional: "Bulto adicional",
    devolucion: "Devolución",
  },
  subtitulosValores: {
    base: "por envío",
    kiloAdicional: "kilo empezado, completo",
    bultoAdicional: "desde el segundo",
  },
  todosLosDestinos: TODOS_LOS_DESTINOS,
  notaExcepciones: "Un destino con excepción usa solo los valores de su fila.",
  vacioTitulo: "Sin tarifas",
  vacioEditar: "Crea la primera con «Nueva tarifa».",
  vacioSinEditar: "La carga un superadministrador.",
  vacioGeneralTitulo: "Aún no hay tarifa general",
  vacioGeneralInstruccion: "Mientras falte, los envíos de las cuentas sin tarifa propia quedan sin tarifa.",
  queCargarCuenta: "las tarifas",
  queCargarGeneral: "la tarifa general",
  queCargarDetalle: "la tarifa",
  noEncontrada: "No encontramos esa tarifa.",
  volverACuenta: (cuenta: string) => `Volver a las tarifas de ${cuenta}`,
  volverAGeneral: "Volver a la tarifa general",
  /** `cuenta` nula: la general. */
  tituloDetalle: (cuenta: string | null) => (cuenta ? `Tarifa de ${cuenta}` : "Tarifa general"),
  editar: "Editar tarifa",
  corregir: CORREGIR_TARIFA,
  ayudaCorregir: "Corregir es para un valor mal digitado. Para cambiar el precio desde una fecha, crea una tarifa nueva.",
  cambios: "Cambios de esta tarifa",
  guardadaExito: (desde: string) => `Tarifa guardada. Rige desde el ${fechaCorta(desde)}.`,
  corregidaExito: (n: number) => `Tarifa corregida. Cambió el precio de ${envios(n)}.`,
  aplicaGeneral: (n: number) => `Aplica a ${n === 1 ? "1 cuenta" : `${n} cuentas`} sin tarifa propia.`,
} as const;

// --- Formulario, revisión y corrección (superficie 4) ---

export function textoAyudaVigencia({ fecha, razon }: Esquemas["FechaMinimaOut"]): string {
  if (razon === "PRIMERA") return "Puede empezar hoy.";
  if (razon === "SIGUIENTE") return `Puede empezar desde mañana, ${fechaCorta(fecha)}.`;
  // La mínima es el día siguiente al inicio de la programada.
  if (razon === "CON_PROGRAMADA") {
    const programada = fechaCorta(diaAnterior(fecha));
    return `Ya hay una tarifa programada desde el ${programada}. La nueva puede empezar desde el ${fechaCorta(fecha)}.`;
  }
  return `Puede empezar desde el ${fechaCorta(fecha)}.`;
}

export const TEXTOS_FORMULARIO = {
  /** `cuenta` nula: la general. */
  tituloNueva: (cuenta: string | null) => (cuenta ? `Nueva tarifa de ${cuenta}` : "Nueva tarifa general"),
  tituloEditar: (cuenta: string | null) => `Editar tarifa programada${cuenta ? ` de ${cuenta}` : ""}`,
  tituloCorregir: (cuenta: string | null) => `${CORREGIR_TARIFA}${cuenta ? ` de ${cuenta}` : ""}`,
  vigencia: "Vigencia",
  vigenteDesde: "Vigente desde",
  todosLosDestinos: TODOS_LOS_DESTINOS,
  campos: {
    base: "Precio base por envío ($)",
    bultoAdicional: "Bulto adicional ($, opcional)",
    kiloAdicional: "Kilo adicional ($, opcional)",
    kilosIncluidos: "Kilos incluidos en el precio base",
    devolucion: "Devolución ($, opcional)",
  },
  ayudas: {
    bultoAdicional: "Se suma por cada bulto desde el segundo.",
    kiloAdicional: "Vacío: el peso no cambia el precio.",
    kilosIncluidos: "Desde ahí se cobra el kilo adicional. El kilo empezado se cobra completo.",
    devolucion: "Vacío: la devolución no se cobra.",
  },
  excepciones: "Excepciones por destino",
  ayudaExcepciones: "Para un destino con otro precio. Reemplaza todos los valores de arriba.",
  destino: "Destino",
  eligeElDestino: "Elige el destino",
  agregarExcepcion: "Agregar excepción",
  quitarExcepcion: "Quitar excepción",
  quitarExcepcionDe: (destino: string) => `Quitar excepción de ${destino}`,
  motivo: "Motivo",
  ayudaMotivo: MOTIVO_MINIMO,
  cancelar: CANCELAR,
  revisar: "Revisar tarifa",
  revisarCorreccion: "Revisar corrección",
  sinCambios: "No cambiaste ningún valor.",
  noSeEdita: "Solo se edita una tarifa que aún no empieza.",
  noSeCorrige: "Una tarifa que aún no empieza se edita.",
  otraUltima: "Las tarifas cambiaron mientras escribías. Recarga la página y revisa los valores.",
  faltas: {
    fecha: "Elige la fecha.",
    base: "Escribe el precio base.",
    baseEnCero: "Escribe un valor mayor que 0.",
    pesos: "Escribe un valor en pesos, sin decimales.",
    kilosIncluidos: "Escribe cuántos kilos incluye el precio base.",
    kiloAdicional: "Escribe el valor del kilo adicional o deja vacíos los kilos.",
    destino: "Elige el destino.",
    motivo: MOTIVO_MINIMO,
  },
} as const;

const cierra = (desde: string) => fechaCorta(diaAnterior(desde));

export const TEXTOS_REVISION = {
  primera: {
    titulo: "Guardar tarifa",
    cuerpo: (desde: string) => `Rige desde el ${fechaCorta(desde)}. Los envíos que ya tienen precio no cambian.`,
    boton: "Guardar tarifa",
  },
  siguiente: {
    titulo: "Programar tarifa",
    cuerpo: (desde: string) =>
      `La tarifa vigente se cierra el ${cierra(desde)} y la nueva rige desde el ${fechaCorta(desde)}. ` +
      "Los envíos aceptados antes conservan su precio.",
    boton: "Programar tarifa",
  },
  conProgramada: {
    titulo: "Programar tarifa",
    cuerpo: (programada: string, desde: string) =>
      `La tarifa programada desde el ${fechaCorta(programada)} se cierra el ${cierra(desde)} ` +
      `y la nueva rige desde el ${fechaCorta(desde)}. La vigente no cambia.`,
    boton: "Programar tarifa",
  },
  editar: {
    titulo: "Guardar cambios",
    /** Solo si hay una tarifa anterior y la fecha cambia. */
    cierraAnterior: (desde: string) => `La tarifa anterior se cierra el ${cierra(desde)}.`,
    boton: "Guardar cambios",
  },
  corregir: { titulo: CORREGIR_TARIFA },
  fecha: "Vigente desde",
  volver: "Volver",
} as const;

/** El cuerpo del diálogo de corrección, en orden; lo nulo no se muestra. */
export function textoEfecto({
  envios: n,
  total_antes,
  total_despues,
  congelados,
}: Pick<Esquemas["EfectoCorreccionOut"], "envios" | "total_antes" | "total_despues" | "congelados">) {
  const cambioDelTotal = () => {
    if (n > 1) return `Su total pasa de ${pesos(total_antes)} a ${pesos(total_despues)}.`;
    // La API suma 0 por un envío sin precio o que no se cobra: nunca «$ 0» como precio.
    if (total_antes === 0) return `Antes no se cobraba. Su precio queda en ${pesos(total_despues)}.`;
    if (total_despues === 0) return `Su precio era ${pesos(total_antes)}. Ahora no se cobra.`;
    return `Su precio pasa de ${pesos(total_antes)} a ${pesos(total_despues)}.`;
  };
  return {
    titulo: n === 0 ? "Ningún envío cambia de precio." : `Cambia el precio de ${envios(n)}.`,
    total: n === 0 ? null : cambioDelTotal(),
    congelados:
      congelados === 0
        ? null
        : `${envios(congelados)} no ${congelados === 1 ? "cambia: está" : "cambian: están"} ` +
          "en una lista de facturables confirmada.",
    historial: n === 0 ? null : "El precio anterior queda en el historial de cada envío.",
    boton: n === 0 ? CORREGIR_TARIFA : "Corregir y recalcular",
  };
}

// --- «Precios por resolver» y «Asignar tarifa» (superficie 5) ---

export const AVISO_PRECIO: Record<Esquemas["PrecioPorResolverOut"]["aviso"], string> = {
  SIN_TARIFA,
  SIN_PESO,
};

export const TEXTOS_POR_RESOLVER = {
  titulo: "Precios por resolver",
  descripcion: "Envíos sin tarifa o sin peso. Se operan igual; resuélvelos antes de confirmar los facturables.",
  cuenta: "Cuenta",
  todasLasCuentas: "Todas",
  aviso: "Aviso",
  todosLosAvisos: "Todos",
  limpiar: "Limpiar filtros",
  asignarATodos: (n: number) => `${ASIGNAR} a los ${n}`,
  columnas: {
    guia: "Guía",
    cuenta: "Cuenta",
    destino: "Destino",
    aceptado: "Aceptado el",
    peso: "Peso",
    precio: "Precio",
    aviso: "Aviso",
    acciones: "Acciones",
  },
  provisional: "Provisional: falta la llegada",
  sinValor: "—",
  asignar: ASIGNAR,
  asignarGuia: (guia: string) => `${ASIGNAR} a la guía ${guia}`,
  corregirPeso: CORREGIR_PESO,
  corregirPesoGuia: (guia: string) => `${CORREGIR_PESO} de la guía ${guia}`,
  verTarifasCuenta: "Ver tarifas de la cuenta",
  verTarifaGeneral: VER_TARIFA_GENERAL,
  vacioTitulo: "No hay precios por resolver",
  vacioInstruccion: "Aquí salen los envíos sin tarifa o sin peso.",
  vacioFiltrosTitulo: "Ningún envío coincide",
  vacioFiltrosInstruccion: "Cambia o limpia los filtros.",
  queCargar: "los precios por resolver",
} as const;

export const TEXTOS_ASIGNAR = {
  titulo: ASIGNAR,
  uno: (guia: string, aceptado: string, provisional: boolean) =>
    `Guía ${guia}, aceptada el ${fechaCorta(aceptado)}${provisional ? `, ${FALTA_LLEGADA}` : "."}`,
  varios: (n: number, cuenta: string) => `Se asigna la misma tarifa a ${envios(n)} sin tarifa de ${cuenta}.`,
  sinMunicipio: "A un envío sin municipio se le aplica el precio de todos los destinos.",
  sinEnvios: "Esta tarifa no se puede asignar a ninguno de estos envíos.",
  tarifa: "Tarifa",
  eligeLaTarifa: "Elige la tarifa.",
  efecto: ({ envios: n, total }: Esquemas["AsignacionTarifaOut"]) =>
    n === 1 ? `Precio: ${pesos(total)}` : `Total de los ${n} envíos: ${pesos(total)}`,
  motivo: "Motivo",
  ayudaMotivo: MOTIVO_MINIMO,
  cancelar: CANCELAR,
  boton: ASIGNAR,
  exito: (n: number) => `Tarifa asignada a ${envios(n)}.`,
} as const;

export const textoOpcionTarifa = ({ general, vigente_desde, base }: Esquemas["OpcionTarifaOut"]) =>
  `${general ? "Tarifa general desde" : "Desde"} el ${fechaCorta(vigente_desde)} · ${pesos(base)} base`;

// --- Peso (superficies 6 y 7). El diálogo no habla de precio: bodega lo usa ---

const ORIGEN_PESO: Record<NonNullable<PesoOrigen>, string> = {
  DECLARADO: "declarado",
  CORREGIDO: "corregido en LUCG",
};

/** «7,2 kg · declarado» o «Sin peso registrado». */
export function textoPesoEnvio(peso: string | null | undefined, origen: PesoOrigen | undefined): string {
  if (!peso) return SIN_PESO_REGISTRADO;
  return origen ? `${kilos(peso)} · ${ORIGEN_PESO[origen]}` : kilos(peso);
}

export const TEXTOS_PESO = {
  campoCaptura: "Peso total (kg, opcional)",
  ayudaCaptura: "El de todo el envío, con todos sus bultos.",
  dato: "Peso del envío",
  titulo: CORREGIR_PESO,
  botonGuia: (guia: string) => `${CORREGIR_PESO} de la guía ${guia}`,
  guia: (guia: string) => `Guía ${guia}`,
  variosBultos: (n: number) => `Pesa los ${n} bultos juntos o suma sus pesos.`,
  campo: "Peso total (kg)",
  actual: (peso: string | null | undefined, origen: PesoOrigen | undefined) => {
    if (!peso) return `${SIN_PESO_REGISTRADO}.`;
    return `Peso actual: ${kilos(peso)}${origen ? `, ${ORIGEN_PESO[origen]}` : ""}.`;
  },
  falta: "Escribe un peso mayor que 0, por ejemplo 4,5.",
  cancelar: CANCELAR,
  guardar: "Guardar peso",
} as const;

/** Al terminar de corregir. `precio` es nulo para quien no ve precios. */
export function textoPesoGuardado(peso: string, precio: Esquemas["PrecioDelPesoOut"] | null): string {
  const guardado = `Peso guardado: ${kilos(peso)}.`;
  if (!precio) return guardado;
  const { anterior, nuevo, en_lista_confirmada } = precio;
  if (en_lista_confirmada) {
    return `${guardado} El precio no cambia: el envío está en una lista de facturables confirmada.`;
  }
  if (anterior === nuevo) return `${guardado} El precio no cambia.`;
  return `${guardado} Precio: ${totalOSinTarifa(anterior)} → ${totalOSinTarifa(nuevo)}.`;
}

/**
 * La línea del resultado de «Nuevo envío»; nula si aún no hay precio que anunciar (un aliado que no ha llegado). La
 * insignia «Sin peso» la pone la pantalla con `sin_peso`.
 */
export function textoPrecioCreado({ situacion, total }: Pick<PrecioEnvio, "situacion" | "total">): string | null {
  if (situacion === "SIN_TARIFA") return "Este envío quedó sin tarifa. Se puede operar igual.";
  return total === null ? null : `Precio: ${pesos(total)}, antes de impuestos`;
}

// --- Errores ---

/** Fallos de escritura sin un texto propio de la API (red o 5xx). */
export const FALLOS_TARIFAS = {
  guardar: "No pudimos guardar la tarifa. Revisa la conexión e inténtalo de nuevo.",
  calcular: "No pudimos calcular qué envíos cambian. Revisa la conexión e inténtalo de nuevo.",
  corregir: "No pudimos corregir la tarifa y ningún precio cambió. Revisa la conexión e inténtalo de nuevo.",
  /** Sin respuesta de la API (red o 5xx): pudo haberse aplicado, y la misma clave no la repite. */
  corregirSinRespuesta:
    "No sabemos si la corrección quedó guardada. Revisa la conexión e inténtalo de nuevo: no se aplica dos veces.",
  asignar: "No pudimos asignar la tarifa. Revisa la conexión e inténtalo de nuevo.",
  peso: "No pudimos guardar el peso. Revisa la conexión e inténtalo de nuevo.",
} as const;

/** `tarifas/errores.py` y los del peso. Los códigos llegan como `string`: la prueba los lee de la API. */
const TEXTO_ERROR: Record<string, string> = {
  TARIFAS_OCUPADAS: "Hay envíos registrándose en este momento y no se cambió nada. Intenta de nuevo.",
  TARIFA_TRASLAPADA: "La vigencia de la tarifa se traslapa con otra de la cuenta.",
  TARIFA_RETROACTIVA: "La tarifa no puede empezar antes de la fecha mínima.",
  TARIFA_NO_EDITABLE: TEXTOS_FORMULARIO.noSeEdita,
  TARIFA_CAMBIO: "Otra persona cambió esta tarifa. Recarga la página y revisa los valores.",
  TARIFA_PROGRAMADA: TEXTOS_FORMULARIO.noSeCorrige,
  SIN_CAMBIOS: TEXTOS_FORMULARIO.sinCambios,
  EFECTO_CAMBIO: "Los envíos cambiaron mientras revisabas y no se aplicó nada. Revisa las cifras nuevas.",
  TARIFA_DESTINO_INVALIDO: "Una excepción tiene un municipio o una zona que no está en los catálogos.",
  TARIFA_CUENTA_NO_ENCONTRADA: TEXTOS_TARIFAS.noEncontrada,
  ENVIO_CON_PRECIO: "Este envío ya tiene precio.",
  ENVIO_NO_ASIGNABLE: "A este envío no se le puede asignar una tarifa.",
  TARIFA_NO_ASIGNABLE: "Esa tarifa no se le puede asignar a la cuenta.",
  PESO_NO_CORREGIBLE: "El peso de un envío anulado no se puede corregir.",
  PESO_INVALIDO: TEXTOS_PESO.falta,
};

export function textoErrorTarifas(e: unknown, porDefecto: string): string {
  const minima = e instanceof ErrorApi && e.message === "TARIFA_RETROACTIVA" ? e.extra?.fecha_minima : undefined;
  if (typeof minima === "string") return `La tarifa no puede empezar antes del ${fechaCorta(minima)}.`;
  return textoRechazo(TEXTO_ERROR, e, porDefecto);
}
