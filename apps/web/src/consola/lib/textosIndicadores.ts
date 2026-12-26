import type { FilaIndicadores } from "./consultas";
import { ErrorApi } from "./errores";

// Textos de «Indicadores» (4.3; UI-SPEC, superficie 4). Solo formato: las cifras y los porcentajes vienen de la API
// (regla 5). Los indicadores no llevan color, meta ni orden distinto al alfabético (D-13, PR-11).

export const TEXTOS_INDICADORES = {
  titulo: "Indicadores",
  descripcion: "Las cifras cuentan bultos.",
  descargar: "Descargar Excel",
  falloDescarga: "No pudimos descargar el archivo. Inténtalo de nuevo.",
  filtroDesde: "Desde",
  filtroHasta: "Hasta",
  filtroCuenta: "Cuenta",
  todas: "Todas",
  avisoUltimosDias: "Las cifras de los últimos días pueden subir: un bulto recibido un día puede entregarse otro.",
  desdePosterior: "La fecha inicial no puede ser posterior a la final.",
  fechaFutura: "La fecha no puede ser posterior a hoy.",
  tituloComoSeCalcula: "Cómo se calcula",
  sinDatos: "Sin datos",
  vacioTitulo: "No hay movimientos en estas fechas",
  vacioInstruccion: "Cambia las fechas o la cuenta.",
  errorCarga: "No pudimos cargar los indicadores. Revisa la conexión y toca «Reintentar».",
} as const;

export type PestanaIndicadores = "repartidor" | "municipio" | "cuenta";

/** Pestañas en su orden: el texto y el título de la primera columna. */
export const PESTANAS_INDICADORES: Record<PestanaIndicadores, { pestana: string; columna: string }> = {
  repartidor: { pestana: "Por repartidor", columna: "Repartidor" },
  municipio: { pestana: "Por municipio", columna: "Municipio" },
  cuenta: { pestana: "Por cuenta", columna: "Cuenta" },
};

const RECEPCION = "por día de recepción";
const ENTREGA = "por día de entrega";

/** Título y subtítulo de cada columna después del nombre, con las claves de `FilaIndicadoresOut`. */
export const COLUMNAS_INDICADORES = {
  recibidos: { titulo: "Recibidos", subtitulo: RECEPCION },
  entrega_sobre_recibidos: { titulo: "Entrega sobre recibidos", subtitulo: RECEPCION },
  cumplimiento: { titulo: "Cumplimiento de plazo", subtitulo: "por fecha límite" },
  tasa_novedades: { titulo: "Tasa de novedades", subtitulo: RECEPCION },
  novedades_por_origen: { titulo: "Novedades por origen", subtitulo: RECEPCION },
  intentos: { titulo: "Intentos", subtitulo: RECEPCION },
  pendientes_cierre: { titulo: "Pendientes al cierre", subtitulo: RECEPCION },
  entregados: { titulo: "Entregados", subtitulo: ENTREGA },
  entregas_sin_hoja: { titulo: "Entregas sin hoja de ruta", subtitulo: ENTREGA },
} satisfies Partial<Record<keyof FilaIndicadores, { titulo: string; subtitulo: string }>>;

export const textoEnviosRecibidos = (n: number) => (n === 1 ? "1 envío" : `${n} envíos`);

/** `45 de 50, 90 %`: el porcentaje ya viene redondeado; aquí solo se quita el «,0» y se pone la coma. */
export function textoPorcentaje({ numerador, divisor, porcentaje }: FilaIndicadores["cumplimiento"]): string {
  if (porcentaje === null) return TEXTOS_INDICADORES.sinDatos;
  return `${numerador} de ${divisor}, ${porcentaje.replace(/\.0+$/, "").replace(".", ",")} %`;
}

/** Una línea por origen: los tres primeros siempre; «Externo» y «Otro», solo si son mayores que 0. */
export function textoOrigenes(o: FilaIndicadores["novedades_por_origen"]): string[] {
  const lineas = [`Destinatario ${o.destinatario}`, `Remitente ${o.remitente}`, `LUCG ${o.lucg}`];
  if (o.externo > 0) lineas.push(`Externo ${o.externo}`);
  if (o.otro > 0) lineas.push(`Otro ${o.otro}`);
  return lineas;
}

export const textoSinLeer = (n: number) =>
  n === 1
    ? "Hay 1 envío que no se pudo leer y no está en las cifras."
    : `Hay ${n} envíos que no se pudieron leer y no están en las cifras.`;

/** El máximo lo dice la API (`maximo_dias` o `extra.maximo`). */
export const textoRangoMaximo = (dias: number) => `Elige un rango de ${dias === 1 ? "1 día" : `${dias} días`} o menos.`;

/** Las mismas fórmulas del Excel (`operacion/exportacion.py`, `COMO_SE_CALCULA`), palabra por palabra. */
export const COMO_SE_CALCULA: readonly (readonly [string, string])[] = [
  [
    "Recibidos",
    "Bultos que el repartidor recibió por escaneo. Cuentan en el día en que los recibió. Debajo, los envíos a los que pertenecen.",
  ],
  [
    "Entrega sobre recibidos",
    "Bultos entregados de los que el repartidor recibió por escaneo. Cuenta en el día en que los recibió. No incluye las entregas sin hoja de ruta.",
  ],
  [
    "Cumplimiento de plazo",
    "Bultos entregados a tiempo de los que tenían su fecha límite en estos días y ya se cumplió. Incluye las entregas sin hoja de ruta. No incluye envíos sin plazo. Un bulto que venció en bodega no se le cuenta a ningún repartidor; sí sale por municipio y por cuenta.",
  ],
  [
    "Tasa de novedades",
    "Bultos con al menos una novedad de los que el repartidor recibió. Cuenta en el día en que los recibió.",
  ],
  [
    "Novedades por origen",
    "Bultos con novedad según el origen de la causa, en el día en que se recibieron. Un bulto con novedades de dos orígenes cuenta en los dos, así que la suma puede pasar de los bultos con novedad.",
  ],
  [
    "Intentos",
    "Intentos de entrega, con y sin éxito, de los bultos recibidos en estos días. Se cuentan por bulto, no por envío.",
  ],
  [
    "Pendientes al cierre",
    "Bultos que al terminar el día en que se recibieron no estaban entregados ni de vuelta en bodega. No cuenta un día que todavía no ha terminado.",
  ],
  [
    "Entregados",
    "Todos los bultos entregados, con y sin hoja de ruta. Cuentan en el día de la entrega, por eso pueden no coincidir con «Entrega sobre recibidos».",
  ],
  [
    "Entregas sin hoja de ruta",
    "Entregas que llegaron en el archivo de IMILE sin recepción por escaneo. Ya están en «Entregados». No tienen divisor, por eso no entran en «Entrega sobre recibidos».",
  ],
  [
    "Transferencias y salidas repetidas",
    "Si se transfiere, cuenta para quien lo recibió. Si vuelve a bodega y sale otro día, es una recepción nueva.",
  ],
];

export const NOTA_INDICADORES =
  "Es información de la operación. No califica al repartidor ni cambia sus rutas o sus pagos.";

/** Códigos de `apps/api/app/modules/operacion/errores.py`. */
export const TEXTO_ERROR_INDICADORES: Record<string, string> = {
  RANGO_INVALIDO: TEXTOS_INDICADORES.desdePosterior,
  RANGO_MUY_LARGO: "Elige un rango de fechas más corto.",
  FECHA_FUTURA: TEXTOS_INDICADORES.fechaFutura,
};

/**
 * Texto de un rechazo de los indicadores; el campo a marcar es `extra.campo`. `RANGO_INVALIDO` tiene dos motivos y
 * `detail` dice cuál. Un código desconocido da `porDefecto`.
 */
export function textoErrorIndicadores(e: unknown, porDefecto: string): string {
  if (!(e instanceof ErrorApi)) return porDefecto;
  if (e.status === 403) return "Tu usuario no puede hacer esta acción.";
  const maximo = e.extra?.maximo;
  if (e.message === "RANGO_MUY_LARGO" && typeof maximo === "number") return textoRangoMaximo(maximo);
  if (e.message === "RANGO_INVALIDO" && e.detalle) return e.detalle;
  return TEXTO_ERROR_INDICADORES[e.message] ?? porDefecto;
}
