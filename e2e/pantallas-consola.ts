import { ENVIOS_IMILE } from "../apps/web/src/prototipo/datos/envios";

// Matriz declarativa de las pantallas de la consola del prototipo y el texto que cada estado debe mostrar.
// La usan prototipo-consola.spec.ts y acta-pantallas.spec.ts (plan 16).
export type EstadoPantalla = "cargando" | "vacio" | "error" | "sin-conexion";

// Estado que no aplica a la pantalla (Ingreso es un formulario sin lista, no tiene vacío).
export const NO_APLICA = "N/A" as const;
export type EsperadoEstado = { texto: string | RegExp } | typeof NO_APLICA;

export type PantallaConsola = {
  id: string;
  nombre: string;
  ruta: string;
  estados: Record<EstadoPantalla, EsperadoEstado>;
};

export const ESTADOS_PANTALLA: EstadoPantalla[] = ["cargando", "vacio", "error", "sin-conexion"];

const CARGANDO = { texto: "Cargando…" };
const SIN_CONEXION = { texto: /Sin conexión\. Los datos pueden estar desactualizados/ };

export const PANTALLAS_CONSOLA: PantallaConsola[] = [
  {
    id: "ingreso",
    nombre: "Ingreso",
    ruta: "/prototipo/consola/ingreso",
    estados: {
      cargando: { texto: "Entrando…" },
      vacio: NO_APLICA,
      error: { texto: "Correo o contraseña incorrectos" },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "tablero",
    nombre: "Tablero IMILE",
    ruta: "/prototipo/consola/imile",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "No hay envíos pendientes de IMILE" },
      error: { texto: /No pudimos cargar los pendientes de IMILE/ },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "detalle",
    nombre: "Detalle de envío",
    ruta: `/prototipo/consola/envios/${ENVIOS_IMILE[0].guia_lucg}`,
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "Este envío aún no tiene eventos" },
      error: { texto: /No pudimos cargar el envío/ },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "carga",
    nombre: "Carga de archivos IMILE",
    ruta: "/prototipo/consola/imile/carga",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "Aún no hay importaciones" },
      error: { texto: /No pudimos cargar el historial/ },
      "sin-conexion": { texto: "Importar no está disponible sin conexión." },
    },
  },
  {
    id: "equivalencias",
    nombre: "Equivalencias de repartidores",
    ruta: "/prototipo/consola/imile/equivalencias",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "No hay nombres pendientes de confirmar" },
      error: { texto: /No pudimos cargar las equivalencias/ },
      "sin-conexion": { texto: "Confirmar no está disponible sin conexión." },
    },
  },
  {
    id: "liquidacion",
    nombre: "Liquidación",
    ruta: "/prototipo/consola/imile/liquidacion",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: /No hay entregas para liquidar en/ },
      error: { texto: /No pudimos cargar la liquidación/ },
      "sin-conexion": { texto: "Descargar no está disponible sin conexión." },
    },
  },
  {
    id: "cierre",
    nombre: "Cierre de mes IMILE",
    ruta: "/prototipo/consola/imile/cierre",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: /No hay entregas de IMILE en/ },
      error: { texto: /No pudimos cargar el cierre del mes/ },
      "sin-conexion": { texto: "Cerrar el mes no está disponible sin conexión." },
    },
  },
  {
    id: "recepcion",
    nombre: "Recepción por escaneo",
    ruta: "/prototipo/consola/recepcion",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "Aún no has escaneado envíos" },
      error: { texto: /No pudimos cargar la relación de llegada/ },
      "sin-conexion": { texto: /Confirmar la recepción no está disponible sin conexión/ },
    },
  },
];
