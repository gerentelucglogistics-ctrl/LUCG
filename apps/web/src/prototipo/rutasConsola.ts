import type { ComponentType } from "react";
import CargaImile from "./pantallas/CargaImile";
import DetalleEnvio from "./pantallas/DetalleEnvio";
import TableroImile from "./pantallas/TableroImile";

export type RutaConsola = { path: string; Pantalla: ComponentType };

// Pantallas dentro del marco (paths relativos a /prototipo/). El plan 15 agrega las suyas.
export const rutasConsola: RutaConsola[] = [
  { path: "consola/imile", Pantalla: TableroImile },
  { path: "consola/imile/carga", Pantalla: CargaImile },
  { path: "consola/envios/:guia", Pantalla: DetalleEnvio },
];
