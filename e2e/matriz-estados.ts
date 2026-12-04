// Tipos y marcas comunes de las matrices de estados de pantalla (D-03): pantallas-pwa.ts y pantallas-consola.ts.
export type EstadoPantalla = "cargando" | "vacio" | "error" | "sin-conexion";

export const ESTADOS_PANTALLA: EstadoPantalla[] = ["cargando", "vacio", "error", "sin-conexion"];

/** Celda que no aplica (la pantalla no tiene ese estado): no genera prueba ni captura. */
export const NO_APLICA = "N/A" as const;

export type EsperadoEstado = { texto: string | RegExp } | typeof NO_APLICA;

export const CARGANDO = { texto: /Cargando…/ };
