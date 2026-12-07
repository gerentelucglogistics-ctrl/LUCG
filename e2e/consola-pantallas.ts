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
  /** Texto exacto del enlace en la navegación del marco. */
  enlace: string;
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

const CONTROLES = [
  "WEB_SIN_APP",
  "SIN_COORDENADAS",
  "MISMO_PUNTO",
  "RAFAGA",
  "RECEPTOR_OTROS_SIN_NOMBRE",
  "FUERA_HORARIO",
  "OFFLINE_TARDIO",
  "MUNICIPIO_DISTINTO",
];

/** Orden del coordinador: carga → importaciones → tablero → hallazgos → equivalencias → repartidores → liquidación → cierre → envío. */
export const PANTALLAS_REALES: PantallaReal[] = [
  {
    id: "carga",
    enlace: "Cargar archivo",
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
    id: "importaciones",
    enlace: "Importaciones",
    nombre: "Importaciones",
    ruta: (c) => `/consola/imile/importaciones?cuenta=${c}`,
    encabezado: /Importaciones IMILE/,
    contenido: (page) => page.getByRole("table").or(page.getByText("Aún no hay importaciones de esta cuenta")),
    api: /\/api\/v1\/importaciones(\?|$)/,
    vacio: { cuerpo: { total: 0, posicion: 0, limite: 50, items: [] }, texto: /Aún no hay importaciones de esta cuenta/ },
    textoError: /No pudimos cargar las importaciones/,
    escribe: [],
    datosGlobales: false,
  },
  {
    id: "tablero",
    enlace: "Tablero IMILE",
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
  {
    id: "hallazgos",
    enlace: "Hallazgos de calidad",
    nombre: "Hallazgos de calidad",
    ruta: (c) => `/consola/imile/hallazgos?cuenta=${c}`,
    encabezado: /Hallazgos de calidad IMILE/,
    contenido: (page) => page.getByTestId("conteo-RAFAGA"),
    api: /\/api\/v1\/calidad\/hallazgos/,
    vacio: {
      cuerpo: {
        total: 0,
        posicion: 0,
        limite: 50,
        items: [],
        conteos_por_control: Object.fromEntries(CONTROLES.map((c) => [c, 0])),
        calculado_hasta: "2026-12-02T03:30:00Z",
        dias_calculados: 30,
      },
      texto: /No hay hallazgos para estos filtros/,
    },
    textoError: /No pudimos cargar los hallazgos/,
    escribe: [],
    datosGlobales: false,
  },
  {
    id: "equivalencias",
    enlace: "Equivalencias",
    nombre: "Equivalencias",
    ruta: (c) => `/consola/imile/equivalencias?cuenta=${c}`,
    encabezado: /Equivalencias de repartidores/,
    contenido: (page) => page.getByRole("tab", { name: /^Pendientes/ }),
    api: /\/api\/v1\/equivalencias(\?|$)/,
    vacio: {
      cuerpo: { total: 0, posicion: 0, limite: 50, items: [], conteos: { PENDIENTE: 0, CONFIRMADA: 0, NO_LIQUIDABLE: 0 } },
      texto: /No hay nombres pendientes de confirmar/,
    },
    textoError: /No pudimos cargar las equivalencias/,
    escribe: [
      { nombre: "Confirmar", exacto: true },
      { nombre: "Confirmar con otro repartidor", exacto: true },
      { nombre: "No liquidable", exacto: true },
    ],
    textoSinConexion: /Las acciones no están disponibles sin conexión/,
    datosGlobales: false,
  },
  {
    id: "repartidores",
    enlace: "Repartidores",
    nombre: "Repartidores",
    ruta: (c) => `/consola/repartidores?cuenta=${c}`,
    encabezado: /^Repartidores$/,
    contenido: (page) => page.getByRole("table").or(page.getByText("Aún no hay repartidores")),
    api: /\/api\/v1\/repartidores(\?|$)/,
    vacio: { cuerpo: [], texto: /Aún no hay repartidores/ },
    textoError: /No pudimos cargar los repartidores/,
    escribe: [{ nombre: "Nuevo repartidor", exacto: true }],
    textoSinConexion: /Las acciones no están disponibles sin conexión/,
    datosGlobales: true,
  },
  {
    id: "liquidacion",
    enlace: "Liquidación",
    nombre: "Liquidación",
    ruta: (c) => `/consola/liquidacion?cuenta=${c}`,
    encabezado: /^Liquidación/,
    contenido: (page) => page.getByRole("heading", { level: 1, name: /^Liquidación · / }),
    api: /\/api\/v1\/liquidacion\/periodos(\?|$)/,
    vacio: { cuerpo: [], texto: /Aún no hay periodos de liquidación/ },
    textoError: /No pudimos cargar los periodos/,
    escribe: [{ nombre: /^Descargar / }],
    textoSinConexion: /La descarga no está disponible sin conexión/,
    datosGlobales: true,
  },
  {
    id: "cierre",
    enlace: "Cierre de mes",
    nombre: "Cierre de mes",
    ruta: (c) => `/consola/imile/cierre?cuenta=${c}`,
    encabezado: /Cierre de mes IMILE/,
    contenido: (page) => page.getByRole("heading", { level: 1, name: /^Cierre de mes IMILE · / }),
    api: /\/api\/v1\/liquidacion\/periodos(\?|$)/,
    vacio: { cuerpo: [], texto: /Aún no hay periodos de liquidación/ },
    textoError: /No pudimos cargar los periodos/,
    // «Cerrar mes» solo se comprueba aquí (deshabilitado sin red) y en el spec; nunca se pulsa (Pitfall 6).
    escribe: [{ nombre: "Cerrar mes", exacto: true }],
    textoSinConexion: /El cierre no está disponible sin conexión/,
    datosGlobales: true,
  },
  {
    id: "envio",
    enlace: "Buscar envío",
    nombre: "Buscar envío",
    ruta: (c) => `/consola/envios?cuenta=${c}`,
    rutaEstados: (c) => `/consola/envios?cuenta=${c}&ref=E2E-SIN-ENVIO-0000`,
    encabezado: /Buscar envío/,
    contenido: (page) => page.getByRole("textbox", { name: "Referencia" }),
    api: /\/api\/v1\/envios\/resolver/,
    vacio: { estado: 404, cuerpo: { title: "NO_ENCONTRADO", status: 404 }, texto: /No encontramos un envío con esa referencia/ },
    textoError: /No pudimos buscar el envío/,
    escribe: [],
    datosGlobales: false,
  },
];
