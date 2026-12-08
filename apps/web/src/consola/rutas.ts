import { Building2, GitMerge, History, LayoutDashboard, Lock, Search, ShieldAlert, Stethoscope, Upload, UserCog, Users, Wallet, type LucideIcon } from "lucide-react";
import type { ComponentType } from "react";
import Cuenta from "./pantallas/Cuenta";
import Cuentas from "./pantallas/Cuentas";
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
import Usuarios from "./pantallas/Usuarios";

export type RutaConsola = {
  /** Relativo a /consola/. */
  path: string;
  texto: string;
  Icono: LucideIcon;
  seccion: string;
  Pantalla: ComponentType;
  /** Ruta con parámetros: existe en el enrutador pero no en la navegación. */
  oculta?: boolean;
  /** Permiso de `/yo.permisos` que habilita la entrada. Solo comodidad (Pitfall 11): la API responde 403 por sí sola. */
  permiso?: string;
};

/** Única lista: de ella salen la navegación del marco y las rutas del enrutador (D-04). */
export const rutasConsola: RutaConsola[] = [
  { path: "imile", texto: "Tablero IMILE", Icono: LayoutDashboard, seccion: "IMILE", Pantalla: Tablero, permiso: "seguimiento.ver" },
  { path: "imile/carga", texto: "Cargar archivo", Icono: Upload, seccion: "IMILE", Pantalla: Carga, permiso: "importacion.ejecutar" },
  { path: "imile/importaciones", texto: "Importaciones", Icono: History, seccion: "IMILE", Pantalla: ListaImportaciones, permiso: "importacion.ver" },
  {
    path: "imile/importaciones/:id",
    texto: "Detalle de importación",
    Icono: History,
    seccion: "IMILE",
    Pantalla: DetalleImportacion,
    permiso: "importacion.ver",
    oculta: true,
  },
  { path: "imile/hallazgos", texto: "Hallazgos de calidad", Icono: ShieldAlert, seccion: "IMILE", Pantalla: Hallazgos, permiso: "calidad.ver" },
  { path: "imile/equivalencias", texto: "Equivalencias", Icono: GitMerge, seccion: "IMILE", Pantalla: Equivalencias, permiso: "liquidacion.ver" },
  { path: "imile/cierre", texto: "Cierre de mes", Icono: Lock, seccion: "IMILE", Pantalla: CierreMes, permiso: "liquidacion.ver" },
  {
    path: "imile/cierre/:periodo",
    texto: "Cierre de mes",
    Icono: Lock,
    seccion: "IMILE",
    Pantalla: CierreMes,
    permiso: "liquidacion.ver",
    oculta: true,
  },
  { path: "repartidores", texto: "Repartidores", Icono: Users, seccion: "Liquidación", Pantalla: ListaRepartidores, permiso: "liquidacion.ver" },
  {
    path: "repartidores/:id",
    texto: "Tarifas del repartidor",
    Icono: Users,
    seccion: "Liquidación",
    Pantalla: TarifasRepartidor,
    permiso: "liquidacion.ver",
    oculta: true,
  },
  { path: "liquidacion", texto: "Liquidación", Icono: Wallet, seccion: "Liquidación", Pantalla: Liquidacion, permiso: "liquidacion.ver" },
  {
    path: "liquidacion/:periodo",
    texto: "Liquidación del periodo",
    Icono: Wallet,
    seccion: "Liquidación",
    Pantalla: Liquidacion,
    permiso: "liquidacion.ver",
    oculta: true,
  },
  { path: "envios", texto: "Buscar envío", Icono: Search, seccion: "Envíos", Pantalla: BuscarEnvio, permiso: "envios.ver" },
  { path: "envios/:id", texto: "Detalle de envío", Icono: Search, seccion: "Envíos", Pantalla: DetalleEnvio, oculta: true, permiso: "envios.ver" },
  { path: "cuentas", texto: "Cuentas", Icono: Building2, seccion: "Administración", Pantalla: Cuentas, permiso: "cuentas.ver" },
  {
    path: "cuentas/:id",
    texto: "Ficha de cuenta",
    Icono: Building2,
    seccion: "Administración",
    Pantalla: Cuenta,
    permiso: "cuentas.ver",
    oculta: true,
  },
  { path: "usuarios", texto: "Usuarios", Icono: UserCog, seccion: "Administración", Pantalla: Usuarios, permiso: "usuarios.ver" },
  { path: "diagnostico", texto: "Diagnóstico", Icono: Stethoscope, seccion: "Sistema", Pantalla: Diagnostico, permiso: "sistema.diagnostico" },
];
