import { textoDuracion } from "@lucg/ui";
import type { FiltroPlazoPendiente, GrupoPendiente } from "./consultas";
import { fechaHora, fechaHoraCorta } from "./formato";

// Textos del tablero «Operación», de «Pendientes» y del plazo de un envío (4.3; UI-SPEC, superficies 1 a 3). Solo
// presentación: cifras, niveles y fechas límite vienen de la API (regla 5).

const envios = (n: number) => (n === 1 ? "1 envío" : `${n} envíos`);

export const textoSinAsignar = (n: number) => `${n} sin asignar`;
export const textoPorVencerEnTotal = (n: number) => `De ${n} por vencer en total`;
/** Detalle de «Intentos agotados»: con 0 la tarjeta no lleva detalle. */
export const textoAgotadosPorDevolver = (n: number) => (n === 0 ? undefined : `${n} por devolver`);
export const textoDetallePqr = (vencidas: number) =>
  vencidas === 0 ? "Ninguna vencida" : vencidas === 1 ? "1 vencida" : `${vencidas} vencidas`;

/** Las partes de la línea «Aparte: …» que no son 0, cada una un enlace; sin ninguna, la línea no sale. */
export function textoAparte(vencidosEnDevolucion: number, sinPlazo: number): string[] {
  const partes: string[] = [];
  if (vencidosEnDevolucion > 0) {
    partes.push(`${vencidosEnDevolucion === 1 ? "1 vencido" : `${vencidosEnDevolucion} vencidos`} en devolución`);
  }
  if (sinPlazo > 0) partes.push(`${sinPlazo} sin plazo`);
  return partes;
}

/** Contador de «Pendientes» en el menú, para el lector de pantalla (D-15). */
export const textoContadorPlazos = (n: number) =>
  n === 1
    ? "1 envío por atender: vencido, o por vencer sin asignar"
    : `${envios(n)} por atender: los vencidos y los que están por vencer sin asignar`;

export const TEXTOS_OPERACION = {
  titulo: "Operación",
  /** Sin `cuenta`, todas. */
  descripcion: (cuenta?: string) => `${cuenta ?? "Todas las cuentas"}. Las cifras cuentan envíos, no bultos.`,
  actualizado: (calculadoEn: string) => `Actualizado: ${fechaHoraCorta(calculadoEn)}`,
  avisoSinActualizar: (calculadoEn: string) =>
    `No pudimos actualizar las cifras. Son las de las ${fechaHora(calculadoEn).slice(11)}.`,
  filtroCuenta: "Cuenta",
  todas: "Todas",
  limpiarFiltro: "Limpiar filtro",
  tituloAtencion: "Pide atención",
  nadaPide: "Nada pide atención ahora.",
  tarjetaVencidos: "Vencidos",
  tarjetaPorVencer: "Por vencer sin asignar",
  tarjetaNovedades: "Novedades sin decidir",
  detalleNovedades: "Con intentos disponibles",
  tarjetaAgotados: "Intentos agotados",
  tarjetaPqr: "PQR por vencer o vencidas",
  tituloEstado: "Estado de la operación",
  tarjetaEnBodega: "En bodega",
  tarjetaAsignados: "Asignados",
  tarjetaEnRuta: "En ruta",
  tarjetaEntregadosHoy: "Entregados hoy",
  tarjetaDevueltos: "Devueltos a bodega",
  aparte: "Aparte:",
  tituloPorCuenta: "Por cuenta",
  columnaCuenta: "Cuenta",
  columnaPendientes: "Pendientes",
  columnaVencidos: "Vencidos",
  columnaPorVencer: "Por vencer sin asignar",
  columnaNovedades: "Novedades sin decidir",
  columnaAgotados: "Intentos agotados",
  columnaPqr: "PQR por vencer o vencidas",
  sinCuenta: "Sin cuenta",
  vacioTitulo: "Aún no hay envíos en la operación",
  vacioInstruccion: "Aparecen cuando se recibe una relación de llegada o se importa un archivo.",
  errorCarga: "No pudimos cargar el tablero. Revisa la conexión y toca «Reintentar».",
} as const;

/** Opciones de «Plazo» en «Pendientes», en el orden en que salen; la primera es la de por defecto y no va en la URL. */
export const PLAZO_PENDIENTE: Record<FiltroPlazoPendiente, string> = {
  por_atender: "Por atender",
  todos: "Todos",
  vencidos: "Vencidos",
  por_vencer: "Por vencer",
  dentro: "Dentro del plazo",
  sin_plazo: "Sin plazo",
  vencidos_en_devolucion: "Vencidos en devolución",
};

/** Grupos no terminales del panel, con los nombres de la API (`estados.py`). */
export const GRUPO_PENDIENTE: Record<GrupoPendiente, string> = {
  "por-recibir": "Por recibir",
  "en-inventario": "En inventario",
  asignados: "Asignados a repartidores",
  "en-ruta": "En ruta",
  "con-novedades": "Con novedades",
  "devueltos-bodega": "Devueltos a bodega",
  "en-devolucion": "En devolución",
};

export const TEXTOS_PENDIENTES = {
  titulo: "Pendientes",
  descripcion: "Envíos sin entregar de todas las cuentas, los de plazo más próximo primero.",
  filtroCuenta: "Cuenta",
  filtroPlazo: "Plazo",
  filtroEstado: "Estado",
  filtroAsignacion: "Asignación",
  todas: "Todas",
  todos: "Todos",
  sinAsignar: "Sin asignar",
  limpiarFiltros: "Limpiar filtros",
  ayudaPorAtender: "Por atender: los vencidos y los que están por vencer sin asignar.",
  columnaGuia: "Guía",
  columnaCuenta: "Cuenta",
  columnaEstado: "Estado",
  columnaPlazo: "Plazo de entrega",
  columnaMunicipio: "Municipio",
  columnaRepartidor: "Repartidor",
  porDevolver: "Por devolver",
  vacioPorAtender: {
    titulo: "Nada por atender",
    instruccion: "No hay envíos vencidos ni por vencer sin asignar.",
    accion: "Ver todos los pendientes",
  },
  vacioTodos: {
    titulo: "No hay envíos pendientes",
    instruccion: "Los envíos aparecen aquí desde que se registran hasta que se entregan o se cierran.",
  },
  vacioFiltros: { titulo: "Ningún envío coincide", instruccion: "Cambia o limpia los filtros." },
  errorCarga: "No pudimos cargar los pendientes. Revisa la conexión y toca «Reintentar».",
} as const;

// --- Plazo de un envío (D-14) --------------------------------------------------------------------------------

export const TEXTOS_PLAZO = {
  etiqueta: "Plazo de entrega",
  sinPlazo: "Sin plazo",
  entregadoATiempo: "Entregado a tiempo",
  /** Estado terminal distinto de entregado. */
  sinDato: "—",
} as const;

/** `Límite: 24 dic 2026, 23:59`, para `SemaforoPlazo`. */
export const textoLimiteEntrega = (fechaLimite: string) => `Límite: ${fechaHoraCorta(fechaLimite)}`;

export const textoEntregadoTarde = (fechaLimite: string, entregadoEn: string) =>
  `Entregado tarde · ${textoDuracion(Date.parse(entregadoEn) - Date.parse(fechaLimite))} después del límite`;
