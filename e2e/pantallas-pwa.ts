// Matriz declarativa de las pantallas de la PWA por estado (D-03). No es un spec: la importan
// e2e/prototipo-pwa.spec.ts y e2e/acta-pantallas.spec.ts (plan 16). Refleja la «Matriz de estados de la PWA»
// del plan 00.3-10: 10 pantallas x 4 estados - 5 celdas N/A = 35 combinaciones.
export type EstadoPantalla = "cargando" | "vacio" | "error" | "sin-conexion";

/** Celda que no aplica (la pantalla no tiene ese estado): no genera prueba ni captura. */
type NoAplica = `N${"/"}A`;

export interface PantallaPwa {
  id: string;
  nombre: string;
  /** Ruta relativa a la raíz de la app; `:id` se resuelve abriendo la primera parada desde «Mi ruta de hoy». */
  ruta: string;
  estados: Partial<Record<EstadoPantalla, { texto: string | RegExp } | NoAplica>>;
}

export const ESTADOS_PANTALLA: EstadoPantalla[] = ["cargando", "vacio", "error", "sin-conexion"];

const CARGANDO = { texto: /Cargando…/ };
const SIN_CONEXION = { texto: /Sin conexión\./ };

export const PANTALLAS_PWA: PantallaPwa[] = [
  {
    id: "ingreso",
    nombre: "Iniciar sesión",
    ruta: "/prototipo/ingreso",
    estados: {
      cargando: { texto: "Entrando…" },
      vacio: "N/A",
      error: { texto: "Correo o contraseña incorrectos" },
      "sin-conexion": { texto: "Necesitas señal para iniciar sesión." },
    },
  },
  {
    id: "dispositivo",
    nombre: "Tu teléfono",
    ruta: "/prototipo/dispositivo",
    estados: {
      cargando: CARGANDO,
      vacio: "N/A",
      error: { texto: "No pudimos leer los datos del teléfono." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "ruta",
    nombre: "Mi ruta de hoy",
    ruta: "/prototipo/ruta",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "No tienes envíos asignados hoy" },
      error: { texto: "No pudimos descargar tu ruta." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "recepcion",
    nombre: "Recibir bultos",
    ruta: "/prototipo/recepcion",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "No tienes bultos por recibir" },
      error: { texto: "No pudimos abrir la cámara." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "parada",
    nombre: "Parada",
    ruta: "/prototipo/parada/:id",
    estados: {
      cargando: CARGANDO,
      vacio: "N/A",
      error: { texto: "No pudimos cargar la parada." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "entrega",
    nombre: "Entregar",
    ruta: "/prototipo/parada/:id/entrega",
    estados: {
      cargando: CARGANDO,
      vacio: "N/A",
      error: { texto: "No pudimos guardar la entrega en el teléfono." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "novedad",
    nombre: "Reportar novedad",
    ruta: "/prototipo/parada/:id/novedad",
    estados: {
      cargando: CARGANDO,
      vacio: "N/A",
      error: { texto: "No pudimos guardar la novedad en el teléfono." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "cierre",
    nombre: "Cerrar ruta",
    ruta: "/prototipo/cierre",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "No tienes bultos por devolver" },
      error: { texto: "No pudimos cargar el resumen de la ruta." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "cola",
    nombre: "Sincronización",
    ruta: "/prototipo/cola",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "No hay nada por sincronizar" },
      error: { texto: "No pudimos leer la cola del teléfono." },
      "sin-conexion": SIN_CONEXION,
    },
  },
  {
    id: "prueba",
    nombre: "Prueba de campo",
    ruta: "/prototipo/prueba",
    estados: {
      cargando: CARGANDO,
      vacio: { texto: "Aún no hay lecturas" },
      error: { texto: "No pudimos leer los datos del teléfono." },
      "sin-conexion": SIN_CONEXION,
    },
  },
];
