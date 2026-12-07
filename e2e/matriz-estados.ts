// Tipos y marcas comunes de las matrices de estados de pantalla (D-03): pantallas-pwa.ts y prototipo-pantallas.ts.
export type EstadoPantalla = "cargando" | "vacio" | "error" | "sin-conexion";

export const ESTADOS_PANTALLA: EstadoPantalla[] = ["cargando", "vacio", "error", "sin-conexion"];

/** Celda que no aplica (la pantalla no tiene ese estado): no genera prueba ni captura. */
export const NO_APLICA = "N/A" as const;

export type EsperadoEstado = { texto: string | RegExp } | typeof NO_APLICA;

export const CARGANDO = { texto: /Cargando…/ };

/** Aviso de datos desactualizados de la consola (el marco y cada pantalla lo muestran sin conexión). */
export const AVISO_SIN_CONEXION = /Sin conexión\. Los datos pueden estar desactualizados/;
