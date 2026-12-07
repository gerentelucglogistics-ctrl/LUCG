import { LayoutDashboard, Stethoscope, type LucideIcon } from "lucide-react";
import type { ComponentType } from "react";
import Diagnostico from "./pantallas/Diagnostico";
import Tablero from "./pantallas/Tablero";

export type RutaConsola = {
  /** Relativo a /consola/. */
  path: string;
  texto: string;
  Icono: LucideIcon;
  seccion: string;
  Pantalla: ComponentType;
};

/** Única lista: de ella salen la navegación del marco y las rutas del enrutador (D-04). */
export const rutasConsola: RutaConsola[] = [
  { path: "imile", texto: "Tablero IMILE", Icono: LayoutDashboard, seccion: "IMILE", Pantalla: Tablero },
  { path: "diagnostico", texto: "Diagnóstico", Icono: Stethoscope, seccion: "Sistema", Pantalla: Diagnostico },
];
