import type { components } from "@lucg/api-client";
import { fechaHora, mesTexto, pesos } from "./formato";
import { FALLO_DESCARGA, HUELLA_NO_COINCIDE, textoRechazo } from "./textosReportes";

// Textos de los facturables (4.2; UI-SPEC, superficie 6). Solo presentación (regla 5): cifras, verificación, qué bloquea y
// si se puede confirmar vienen de la API. El mapa de la verificación va tipado con sus códigos: uno nuevo rompe el tipo;
// uno que llegue sin estar (API más nueva) da un texto genérico.

type Esquemas = components["schemas"];
export type CodigoVerificacion = Esquemas["VerificacionFacturablesOut"]["codigo"];
export type EstadoLista = Esquemas["ListaFacturablesOut"]["estado"];
export type HechoFacturado = Esquemas["HechoFacturadoOut"];
type TotalesConValor = Pick<
  Esquemas["ListaFacturablesOut"]["totales"],
  "sin_tarifa" | "devueltos_cobrados" | "total_entregas" | "total_devoluciones"
>;

const envios = (n: number) => (n === 1 ? "1 envío" : `${n} envíos`);
const bultos = (n: number) => (n === 1 ? "1 bulto" : `${n} bultos`);
const RESUELVE_BLOQUEOS = "Resuelve los bloqueos de la verificación para poder confirmar la lista.";
const SIN_FACTURABLES = "No hay envíos facturables para confirmar en este mes.";

/** Cumplido y pendiente (con su contador) de cada ítem de la verificación previa. */
const VERIFICACION: Record<CodigoVerificacion, { cumplido: string; pendiente: (n: number) => string }> = {
  MES_NO_TERMINADO: { cumplido: "El mes ya terminó", pendiente: () => "El mes aún no termina" },
  MES_ANTERIOR_SIN_CONFIRMAR: {
    cumplido: "Los meses anteriores están confirmados",
    pendiente: (n) => `Hay ${n === 1 ? "1 mes anterior" : `${n} meses anteriores`} por confirmar`,
  },
  IMPORTACIONES_SIN_TERMINAR: {
    cumplido: "Las importaciones terminaron",
    pendiente: (n) => `${n === 1 ? "1 importación" : `${n} importaciones`} sin terminar`,
  },
  CONFLICTOS_ABIERTOS: {
    cumplido: "No hay conflictos abiertos",
    pendiente: (n) =>
      n === 1 ? "1 conflicto abierto puede cambiar esta lista" : `${n} conflictos abiertos pueden cambiar esta lista`,
  },
  ENVIOS_POR_REVISAR: {
    cumplido: "No hay envíos por revisar",
    pendiente: (n) => `${envios(n)} por revisar no ${n === 1 ? "suma" : "suman"}`,
  },
  ENVIOS_SIN_TARIFA: {
    cumplido: "Todos los envíos tienen tarifa",
    pendiente: (n) => `${envios(n)} sin tarifa ${n === 1 ? "va" : "van"} sin valor`,
  },
  ENVIOS_SIN_PESO: {
    cumplido: "No hay envíos sin peso",
    pendiente: (n) => `${envios(n)} sin peso ${n === 1 ? "va" : "van"} con el precio base`,
  },
};

export function textoVerificacion({
  codigo,
  cumplido,
  conteo,
}: Pick<Esquemas["VerificacionFacturablesOut"], "codigo" | "cumplido" | "conteo">): string {
  const texto = VERIFICACION[codigo];
  if (!texto) return cumplido ? "Revisión cumplida" : "Hay una revisión pendiente";
  return cumplido ? texto.cumplido : texto.pendiente(conteo);
}

/**
 * Descripción de la pantalla y vacío del mes. Si el contrato factura un hecho que no es la entrega, son neutros; sin la
 * lista todavía (`undefined`) hablan de la entrega y no dicen nada de valores: eso lo decide `con_valores`, no la fecha.
 */
export function textosSegunHecho(
  hecho: Pick<HechoFacturado, "es_entrega" | "nombre"> | undefined,
  conValores?: boolean,
) {
  const neutro = hecho?.es_entrega === false ? hecho : undefined;
  const fecha = neutro ? `del hecho que se factura: ${neutro.nombre}` : "de la entrega";
  const valores =
    conValores === undefined ? "" : conValores ? " Valores antes de impuestos; no es una factura." : " Sin valores.";
  return {
    descripcion: `Envíos que se cobran a una cuenta en un mes, por la fecha real ${fecha}.${valores}`,
    vacioInstruccion: neutro
      ? "Aparecen aquí cuando ocurre en ese mes el hecho que se factura. Prueba con otro mes."
      : "Aparecen aquí cuando se registran entregas de ese mes. Prueba con otro mes.",
  };
}

/** Cuerpo del diálogo de confirmación, con las cifras del borrador. Sin la entrega no habla de bultos entregados. */
export function textoConfirmacion(datos: {
  cuenta: string;
  envios: number;
  /** Bultos entregados. */
  bultos: number;
  porRevisar: number;
  hecho: Pick<HechoFacturado, "es_entrega">;
  /** Nulos en una lista sin valores; `total` es nulo si ningún envío tiene valor. */
  total?: number | null;
  sinTarifa?: number | null;
}): string {
  const entregados = datos.hecho.es_entrega
    ? ` y ${bultos(datos.bultos)} ${datos.bultos === 1 ? "entregado" : "entregados"}`
    : "";
  const fuera =
    datos.porRevisar > 0
      ? ` ${envios(datos.porRevisar)} por revisar ${datos.porRevisar === 1 ? "queda" : "quedan"} por fuera.`
      : "";
  const total = datos.total == null ? "" : ` Total: ${pesos(datos.total)}, antes de impuestos.`;
  const uno = datos.sinTarifa === 1;
  const sinValor = datos.sinTarifa
    ? ` ${envios(datos.sinTarifa)} sin tarifa ${uno ? "queda" : "quedan"} sin valor en esta lista ` +
      `y no se ${uno ? "podrá" : "podrán"} corregir después.`
    : "";
  return (
    `${datos.cuenta}: ${envios(datos.envios)}${entregados}.${total}${sinValor} La lista queda fija y no se puede cambiar ni volver a abrir. ` +
    `Lo que llegue después entra en el siguiente mes por confirmar.${fuera}`
  );
}

export const TEXTOS_FACTURABLES = {
  titulo: "Facturables",
  cuenta: "Cuenta",
  mes: "Mes",
  eligeCuenta: "Elige una cuenta",
  /** `periodo` es `AAAA-MM`. */
  opcionMes: (periodo: string, estado: EstadoLista) =>
    `${mesTexto(periodo)} (${estado === "CONFIRMADA" ? "confirmada" : "borrador"})`,
  descargarBorrador: "Descargar borrador",
  descargarExcel: "Descargar Excel",
  confirmar: "Confirmar lista",
  queCargar: "los facturables",
  sinCuentaTitulo: "Elige una cuenta",
  sinCuentaInstruccion: "Los facturables se revisan y se confirman por cuenta y mes.",
  vacioMesTitulo: (periodo: string) => `No hay envíos facturables en ${mesTexto(periodo)}`,
  borrador: "Borrador: las cifras pueden cambiar hasta que se confirme la lista.",
  confirmada: (confirmadaEn: string, nombre: string | null) =>
    `Lista confirmada el ${fechaHora(confirmadaEn)}${nombre ? ` por ${nombre}` : ""}. No cambia ni se vuelve a abrir.`,
  verificacion: "Verificación previa",
  bloqueaConfirmacion: "Bloquea la confirmación",
  irAMes: (periodo: string) => `Ir a ${mesTexto(periodo)}`,
  verImportaciones: "Ver importaciones",
  verConflictos: "Ver conflictos de todas las cuentas",
  resuelveBloqueos: RESUELVE_BLOQUEOS,
  sinFacturables: SIN_FACTURABLES,
  tarjetas: {
    envios: "Envíos facturables",
    bultos: "Bultos entregados",
    periodoAnterior: "De periodo anterior",
    porRevisar: "Por revisar",
    devueltos: "Devueltos",
    total: "Total",
    sinTarifa: "Sin tarifa",
    sinPeso: "Sin peso",
  },
  /** Las cifras las suma la API; aquí solo se escriben. */
  detalleTotal: (t: TotalesConValor) =>
    [
      "Antes de impuestos",
      t.sin_tarifa ? `No incluye ${envios(t.sin_tarifa)} sin tarifa` : null,
      t.devueltos_cobrados
        ? `Entregas ${pesos(t.total_entregas ?? 0)} · Devoluciones ${pesos(t.total_devoluciones ?? 0)}`
        : null,
    ]
      .filter(Boolean)
      .join(". "),
  devueltosCobrados: (n: number) => (n === 0 ? "No se cobran" : n === 1 ? "1 se cobra" : `${n} se cobran`),
  sinValor: "Sin valor",
  conPrecioBase: "Con el precio base",
  envios: "Envíos",
  enviosTitulo: (n: number) => `Envíos (${n})`,
  queCargarEnvios: "los envíos",
  concepto: { ENTREGA: "Entrega", DEVOLUCION: "Devolución" },
  deBultos: (total: number) => `de ${bultos(total)}`,
  incluidos: "Incluidos en los facturables",
  noSuman: "No suman",
  seInforman: "Se informan, no suman",
  porMunicipio: "Por municipio",
  /** La API manda vacío el municipio que no se conoce. */
  municipio: (nombre: string) => nombre || "Sin municipio",
  columnas: {
    municipio: "Municipio",
    envios: "Envíos",
    bultosEntregados: "Bultos entregados",
    guia: "Guía",
    referencia: "Referencia",
    hechoEn: "Fecha del hecho",
    corregidoEn: "Corregido el",
    motivo: "Motivo",
    valorEntregas: "Valor de entregas",
    concepto: "Concepto",
    bultos: "Bultos",
    peso: "Peso",
    valor: "Valor",
    aviso: "Aviso",
  },
  porRevisarTitulo: (n: number) => `Por revisar (${n})`,
  ayudaPorRevisar: "No suman mientras sigan así. El motivo dice qué revisar en cada uno.",
  corregidosTitulo: (n: number) => `Corregidos después de confirmar (${n})`,
  avisoCorregidos: (n: number) =>
    `${envios(n)} de esta lista se ${n === 1 ? "corrigió" : "corrigieron"} después de confirmarla. La lista no cambia: tenlo en cuenta al cobrar.`,
  tituloConfirmar: (periodo: string) => `Confirmar facturables de ${mesTexto(periodo)}`,
  seguirRevisando: "Seguir revisando",
  exito: "Lista de facturables confirmada.",
  confirmadaConOtraLista:
    "Otra persona ya había confirmado este mes y su lista no es la que revisabas. Revisa las cifras.",
  falloConfirmar: "No pudimos confirmar la lista. Revisa la conexión e inténtalo de nuevo.",
  falloDescarga: FALLO_DESCARGA,
  huellaNoCoincide: HUELLA_NO_COINCIDE,
} as const;

/** `apps/api/app/modules/reportes/errores.py` más los rechazos de otros módulos que llegan por estas rutas. */
const TEXTO_ERROR: Record<string, string> = {
  LISTA_CAMBIO: "La lista cambió mientras la revisabas y no se confirmó. Revisa las cifras nuevas y confirma otra vez.",
  LISTA_OCUPADA: "Hay envíos de esta lista cambiando en este momento. Intenta de nuevo.",
  LISTA_BLOQUEADA: RESUELVE_BLOQUEOS,
  LISTA_SIN_FACTURABLES: SIN_FACTURABLES,
  LISTA_SIN_VALORES: "Esta lista se confirmó sin valores.",
  INTEGRIDAD_REPORTE: HUELLA_NO_COINCIDE,
  CUENTA_NO_ENCONTRADA: "No encontramos esa cuenta.",
  EXPORTACION_DEMASIADO_GRANDE: "El mes tiene demasiadas filas para un solo archivo. Avisa a soporte.",
};

export function textoErrorFacturables(e: unknown, porDefecto: string): string {
  return textoRechazo(TEXTO_ERROR, e, porDefecto);
}
