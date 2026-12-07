import { GitMerge, History, LayoutDashboard, Lock, Search, ShieldAlert, Stethoscope, Upload, Users, Wallet, type LucideIcon } from "lucide-react";
import type { ComponentType } from "react";
import CierreMes from "./pantallas/CierreMes";
import Carga from "./pantallas/Carga";
import Equivalencias from "./pantallas/Equivalencias";
import Diagnostico from "./pantallas/Diagnostico";
import { BuscarEnvio, DetalleEnvio } from "./pantallas/Envio";
import Liquidacion from "./pantallas/Liquidacion";
import Hallazgos from "./pantallas/Hallazgos";
import { DetalleImportacion, ListaImportaciones } from "./pantallas/Importaciones";
import { ListaRepartidores, TarifasRepartidor } from "./pantallas/Repartidores";
import Tablero from "./pantallas/Tablero";

export type RutaConsola = {
  /** Relativo a /consola/. */
  path: string;
  texto: string;
  Icono: LucideIcon;
  seccion: string;
  Pantalla: ComponentType;
  /** Ruta con parámetros: existe en el enrutador pero no en la navegación. */
  oculta?: boolean;
};

/** Única lista: de ella salen la navegación del marco y las rutas del enrutador (D-04). */
export const rutasConsola: RutaConsola[] = [
  { path: "imile", texto: "Tablero IMILE", Icono: LayoutDashboard, seccion: "IMILE", Pantalla: Tablero },
  { path: "imile/carga", texto: "Cargar archivo", Icono: Upload, seccion: "IMILE", Pantalla: Carga },
  { path: "imile/importaciones", texto: "Importaciones", Icono: History, seccion: "IMILE", Pantalla: ListaImportaciones },
  {
    path: "imile/importaciones/:id",
    texto: "Detalle de importación",
    Icono: History,
    seccion: "IMILE",
    Pantalla: DetalleImportacion,
    oculta: true,
  },
  { path: "imile/hallazgos", texto: "Hallazgos de calidad", Icono: ShieldAlert, seccion: "IMILE", Pantalla: Hallazgos },
  { path: "imile/equivalencias", texto: "Equivalencias", Icono: GitMerge, seccion: "IMILE", Pantalla: Equivalencias },
  { path: "imile/cierre", texto: "Cierre de mes", Icono: Lock, seccion: "IMILE", Pantalla: CierreMes },
  {
    path: "imile/cierre/:periodo",
    texto: "Cierre de mes",
    Icono: Lock,
    seccion: "IMILE",
    Pantalla: CierreMes,
    oculta: true,
  },
  { path: "repartidores", texto: "Repartidores", Icono: Users, seccion: "Liquidación", Pantalla: ListaRepartidores },
  {
    path: "repartidores/:id",
    texto: "Tarifas del repartidor",
    Icono: Users,
    seccion: "Liquidación",
    Pantalla: TarifasRepartidor,
    oculta: true,
  },
  { path: "liquidacion", texto: "Liquidación", Icono: Wallet, seccion: "Liquidación", Pantalla: Liquidacion },
  {
    path: "liquidacion/:periodo",
    texto: "Liquidación del periodo",
    Icono: Wallet,
    seccion: "Liquidación",
    Pantalla: Liquidacion,
    oculta: true,
  },
  { path: "envios", texto: "Buscar envío", Icono: Search, seccion: "Envíos", Pantalla: BuscarEnvio },
  { path: "envios/:id", texto: "Detalle de envío", Icono: Search, seccion: "Envíos", Pantalla: DetalleEnvio, oculta: true },
  { path: "diagnostico", texto: "Diagnóstico", Icono: Stethoscope, seccion: "Sistema", Pantalla: Diagnostico },
];
