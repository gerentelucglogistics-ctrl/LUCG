import type { ComponentType } from "react";
import CargaImile from "./pantallas/CargaImile";
import Equivalencias from "./pantallas/Equivalencias";
import DetalleEnvio from "./pantallas/DetalleEnvio";
import Liquidacion from "./pantallas/Liquidacion";
import TableroImile from "./pantallas/TableroImile";

export type RutaConsola = { path: string; Pantalla: ComponentType };

// Pantallas dentro del marco (paths relativos a /prototipo/). El plan 15 agrega las suyas.
export const rutasConsola: RutaConsola[] = [
  { path: "consola/imile", Pantalla: TableroImile },
  { path: "consola/imile/carga", Pantalla: CargaImile },
  { path: "consola/imile/equivalencias", Pantalla: Equivalencias },
  { path: "consola/imile/liquidacion", Pantalla: Liquidacion },
  { path: "consola/envios/:guia", Pantalla: DetalleEnvio },
];
