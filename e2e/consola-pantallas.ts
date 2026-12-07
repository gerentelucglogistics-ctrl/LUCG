import type { Locator, Page } from "@playwright/test";

// Matriz de las pantallas REALES de la consola (fase 1.5, D-01 y D-05) que recorre consola-imile.spec.ts.
// Los textos se copian de las pantallas de apps/web/src/consola/pantallas; no es la matriz del prototipo de 0.3
// (esa vive en pantallas-consola.ts y solo cubre ingreso y recepción).

export type PantallaReal = {
  id: string;
  nombre: string;
  /** Ruta de la pantalla con datos, con la cuenta en la URL (?cuenta=). */
  ruta: (cuenta: string) => string;
  /** Ruta para forzar error y vacío cuando la pantalla necesita un estado previo (p. ej. una referencia buscada). */
  rutaEstados?: (cuenta: string) => string;
  encabezado: RegExp;
  /** Contenido propio de la pantalla cuando hay datos (o su instrucción de vacío si la cuenta aún no tiene). */
  contenido: (page: Page) => Locator;
  /** Lectura de la API que la pantalla hace y que el spec simula (solo GET). */
  api: RegExp;
  /** Cuerpo JSON que la API devolvería sin datos, y la instrucción que la pantalla debe mostrar. */
  vacio: { estado?: number; cuerpo: unknown; texto: RegExp };
  textoError: RegExp;
  /** Botones de escritura: sin conexión no pueden quedar habilitados (D-05). */
  escribe: { nombre: string | RegExp; exacto?: boolean }[];
  /** Texto que la propia pantalla agrega sin conexión además del aviso del marco. */
  textoSinConexion?: RegExp;
  /** Pantallas con datos globales (nombres reales): sin capturas por fallo (T-01.5-48). */
  datosGlobales: boolean;
};

export const AVISO_SIN_CONEXION = /Sin conexión\. Los datos pueden estar desactualizados/;

export const PANTALLAS_REALES: PantallaReal[] = [
  {
    id: "carga",
    nombre: "Carga de archivos",
    ruta: (c) => `/consola/imile/carga?cuenta=${c}`,
    encabezado: /Carga de archivos IMILE/,
    contenido: (page) => page.locator('input[type="file"]'),
    api: /\/api\/v1\/cuentas(\?|$)/,
    vacio: { cuerpo: [], texto: /No hay una cuenta IMILE configurada/ },
    textoError: /No pudimos cargar la cuenta IMILE/,
    escribe: [{ nombre: "Cargar", exacto: true }],
    textoSinConexion: /La carga no está disponible sin conexión/,
    datosGlobales: false,
  },
  {
    id: "tablero",
    nombre: "Tablero IMILE",
    ruta: (c) => `/consola/imile?cuenta=${c}`,
    encabezado: /Tablero IMILE/,
    contenido: (page) => page.getByTestId("indicador-pendientes").or(page.getByText("Aún no hay envíos de IMILE")),
    api: /\/api\/v1\/seguimiento\/resumen/,
    vacio: {
      cuerpo: {
        calculado_en: "2026-12-07T15:00:00Z",
        ultima_entrega_importada: null,
        ultima_importacion_entregas: null,
        pendientes: 0,
        pendientes_por_rango: {},
        pendientes_sin_llegada: 0,
        vencidos: 0,
        entregados_tarde: 0,
        sin_plazo: 0,
        multa: { estado: "POR_CONFIRMAR", tipo: null, total: null, leyenda: "por confirmar: gerencia" },
        riesgo_perdido: null,
      },
      texto: /Aún no hay envíos de IMILE/,
    },
    textoError: /No pudimos cargar el resumen de IMILE/,
    escribe: [],
    datosGlobales: false,
  },
];
