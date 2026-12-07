import type { ComponentType } from "react";
import RecepcionEscaneo from "./pantallas/RecepcionEscaneo";

export type RutaConsola = { path: string; Pantalla: ComponentType };

// Pantallas dentro del marco (paths relativos a /prototipo/). D-03 de 1.5: el resto de la consola ya es real
// (/consola/...); solo se conserva la recepción por escaneo (H2) con su ingreso.
export const rutasConsola: RutaConsola[] = [{ path: "consola/recepcion", Pantalla: RecepcionEscaneo }];
