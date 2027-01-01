import {
  Building2,
  CalendarClock,
  ChartColumn,
  CircleAlert,
  CircleDollarSign,
  ClipboardCheck,
  ClipboardList,
  FileCheck,
  Gauge,
  GitCompare,
  GitMerge,
  History,
  LayoutDashboard,
  Lock,
  Mail,
  MessageSquareWarning,
  PackagePlus,
  ReceiptText,
  Route as IconoRuta,
  ScanLine,
  Search,
  Shapes,
  ShieldAlert,
  Stethoscope,
  Tag,
  Truck,
  Upload,
  UserCog,
  Users,
  TriangleAlert,
  Undo2,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import type { ComponentType } from "react";
import Cuenta from "./pantallas/Cuenta";
import Cuentas from "./pantallas/Cuentas";
import CierreMes from "./pantallas/CierreMes";
import CruceDiario from "./pantallas/CruceDiario";
import CrucesDiarios from "./pantallas/CrucesDiarios";
import { DetalleActa } from "./pantallas/Acta";
import DetalleTarifa from "./pantallas/DetalleTarifa";
import { CorregirTarifa, EditarTarifa, NuevaTarifaCuenta, NuevaTarifaGeneral } from "./pantallas/FormularioTarifa";
import { ListaActas } from "./pantallas/Actas";
import Carga from "./pantallas/Carga";
import Clasificar from "./pantallas/Clasificar";
import Conteo from "./pantallas/Conteo";
import { Conflictos, DetalleConflicto } from "./pantallas/Conflictos";
import Conteos from "./pantallas/Conteos";
import { Devoluciones } from "./pantallas/Devoluciones";
import Equivalencias from "./pantallas/Equivalencias";
import Facturables from "./pantallas/Facturables";
import Diagnostico from "./pantallas/Diagnostico";
import { BuscarEnvio, DetalleEnvio } from "./pantallas/Envio";
import Liquidacion from "./pantallas/Liquidacion";
import LoteDevolucion from "./pantallas/LoteDevolucion";
import Hallazgos from "./pantallas/Hallazgos";
import { DetalleImportacion, ListaImportaciones } from "./pantallas/Importaciones";
import { HojaRuta } from "./pantallas/HojaRuta";
import { HojasRuta } from "./pantallas/HojasRuta";
import Indicadores from "./pantallas/Indicadores";
import Novedades from "./pantallas/Novedades";
import NuevaPqr from "./pantallas/NuevaPqr";
import NuevoEnvio from "./pantallas/NuevoEnvio";
import Operacion from "./pantallas/Operacion";
import Pendientes from "./pantallas/Pendientes";
import Pqr from "./pantallas/Pqr";
import Pqrs from "./pantallas/Pqrs";
import PreciosPorResolver from "./pantallas/PreciosPorResolver";
import Recepcion from "./pantallas/Recepcion";
import ReciboDevolucion from "./pantallas/ReciboDevolucion";
import Relacion from "./pantallas/Relacion";
import Relaciones from "./pantallas/Relaciones";
import ReporteDiario from "./pantallas/ReporteDiario";
import ReportesDiarios from "./pantallas/ReportesDiarios";
import { ListaRepartidores, TarifasRepartidor } from "./pantallas/Repartidores";
import Retenidos from "./pantallas/Retenidos";
import Tablero from "./pantallas/Tablero";
import TarifaGeneral from "./pantallas/TarifaGeneral";
import Usuarios from "./pantallas/Usuarios";
import { Vehiculos } from "./pantallas/Vehiculos";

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
  /**
   * Conector que la cuenta elegida debe usar para que la entrada se muestre (D-03 de 3.5.1). Se suma al permiso, no lo
   * reemplaza; también es comodidad: la API rechaza por sí sola.
   */
  conector?: "IMILE";
  /**
   * Contador que el menú pinta junto al texto (identificador, no una consulta: `rutas.ts` no conoce React Query). Solo
   * se pide con el `permiso` de la entrada (Pitfall 11).
   */
  contador?: "conflictos" | "plazos";
};

/** Única lista: de ella salen la navegación del marco y las rutas del enrutador (D-04). */
export const rutasConsola: RutaConsola[] = [
  // Inicio (fase 4.3, D-06): va primera, es donde aterriza el coordinador. Sin conector, vale para cualquier cuenta.
  { path: "operacion", texto: "Operación", Icono: Gauge, seccion: "Inicio", Pantalla: Operacion, permiso: "operacion.ver" },
  {
    path: "operacion/pendientes",
    texto: "Pendientes",
    Icono: CalendarClock,
    seccion: "Inicio",
    Pantalla: Pendientes,
    permiso: "operacion.ver",
    contador: "plazos",
  },
  { path: "operacion/indicadores", texto: "Indicadores", Icono: ChartColumn, seccion: "Inicio", Pantalla: Indicadores, permiso: "indicadores.ver" },
  { path: "pqr", texto: "PQR", Icono: MessageSquareWarning, seccion: "Inicio", Pantalla: Pqrs, permiso: "pqr.ver" },
  { path: "pqr/nueva", texto: "Registrar PQR", Icono: MessageSquareWarning, seccion: "Inicio", Pantalla: NuevaPqr, permiso: "pqr.gestionar", oculta: true },
  { path: "pqr/:id", texto: "Detalle de la PQR", Icono: MessageSquareWarning, seccion: "Inicio", Pantalla: Pqr, permiso: "pqr.ver", oculta: true },
  { path: "imile", texto: "Tablero IMILE", Icono: LayoutDashboard, seccion: "IMILE", conector: "IMILE", Pantalla: Tablero, permiso: "seguimiento.ver" },
  { path: "imile/carga", texto: "Cargar archivo", Icono: Upload, seccion: "IMILE", conector: "IMILE", Pantalla: Carga, permiso: "importacion.ejecutar" },
  { path: "imile/importaciones", texto: "Importaciones", Icono: History, seccion: "IMILE", conector: "IMILE", Pantalla: ListaImportaciones, permiso: "importacion.ver" },
  {
    path: "imile/importaciones/:id",
    texto: "Detalle de importación",
    Icono: History,
    seccion: "IMILE", conector: "IMILE",
    Pantalla: DetalleImportacion,
    permiso: "importacion.ver",
    oculta: true,
  },
  // Cruce diario (4.4, ADR-038): el archivo se carga, se importa y se cruza.
  { path: "imile/cruce", texto: "Cruce diario", Icono: GitCompare, seccion: "IMILE", conector: "IMILE", Pantalla: CrucesDiarios, permiso: "cruce.ver" },
  {
    path: "imile/cruce/:dia",
    texto: "Cruce del día",
    Icono: GitCompare,
    seccion: "IMILE", conector: "IMILE",
    Pantalla: CruceDiario,
    permiso: "cruce.ver",
    oculta: true,
  },
  { path: "imile/hallazgos",texto: "Hallazgos de calidad", Icono: ShieldAlert, seccion: "IMILE", conector: "IMILE", Pantalla: Hallazgos, permiso: "calidad.ver" },
  { path: "imile/equivalencias", texto: "Equivalencias", Icono: GitMerge, seccion: "IMILE", conector: "IMILE", Pantalla: Equivalencias, permiso: "liquidacion.ver" },
  { path: "imile/cierre", texto: "Cierre de mes", Icono: Lock, seccion: "IMILE", conector: "IMILE", Pantalla: CierreMes, permiso: "liquidacion.ver" },
  {
    path: "imile/cierre/:periodo",
    texto: "Cierre de mes",
    Icono: Lock,
    seccion: "IMILE", conector: "IMILE",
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
  // Captura rápida (fase 2.4, D-03): después de «Buscar envío», que sigue siendo el índice de la bodega (Pitfall 10).
  { path: "envios/nuevo", texto: "Nuevo envío", Icono: PackagePlus, seccion: "Envíos", Pantalla: NuevoEnvio, permiso: "envios.capturar" },
  { path: "envios/:id", texto: "Detalle de envío", Icono: Search, seccion: "Envíos", Pantalla: DetalleEnvio, oculta: true, permiso: "envios.ver" },
  // Recepción (fase 2.3, D-06): después de Envíos para que la bodega siga aterrizando en «Buscar envío» (Pitfall 10).
  { path: "relaciones", texto: "Relaciones", Icono: ClipboardList, seccion: "Recepción", Pantalla: Relaciones, permiso: "relaciones.ver" },
  {
    path: "relaciones/:id",
    texto: "Detalle de relación",
    Icono: ClipboardList,
    seccion: "Recepción",
    Pantalla: Relacion,
    permiso: "relaciones.ver",
    oculta: true,
  },
  {
    path: "recepcion/:id",
    texto: "Recepción por escaneo",
    Icono: ScanLine,
    seccion: "Recepción",
    Pantalla: Recepcion,
    permiso: "envios.recibir",
    oculta: true,
  },
  { path: "actas", texto: "Actas", Icono: FileCheck, seccion: "Recepción", Pantalla: ListaActas, permiso: "actas.ver" },
  {
    path: "actas/:id",
    texto: "Detalle del acta",
    Icono: FileCheck,
    seccion: "Recepción",
    Pantalla: DetalleActa,
    permiso: "actas.ver",
    oculta: true,
  },
  // Bodega (fase 2.5, D-01, D-07, D-18): clasificación, retenidos e inventario, después de Recepción para que la bodega
  // siga aterrizando en «Buscar envío» (Pitfall 10).
  { path: "bodega/clasificar", texto: "Clasificar", Icono: Shapes, seccion: "Bodega", Pantalla: Clasificar, permiso: "envios.clasificar" },
  { path: "bodega/retenidos", texto: "Retenidos", Icono: ShieldAlert, seccion: "Bodega", Pantalla: Retenidos, permiso: "envios.bloquear" },
  { path: "bodega/conteos", texto: "Inventario", Icono: ClipboardCheck, seccion: "Bodega", Pantalla: Conteos, permiso: "inventario.contar" },
  {
    path: "bodega/conteos/:id",
    texto: "Conteo de inventario",
    Icono: ClipboardCheck,
    seccion: "Bodega",
    Pantalla: Conteo,
    permiso: "inventario.contar",
    oculta: true,
  },
  // Devoluciones (4.1, D-07): vale para cualquier cuenta, por eso no lleva conector. Las de detalle van ocultas.
  { path: "bodega/devoluciones", texto: "Devoluciones", Icono: Undo2, seccion: "Bodega", Pantalla: Devoluciones, permiso: "devoluciones.ver" },
  {
    path: "bodega/devoluciones/lotes/:id",
    texto: "Lote de devolución",
    Icono: Undo2,
    seccion: "Bodega",
    Pantalla: LoteDevolucion,
    permiso: "devoluciones.ver",
    oculta: true,
  },
  {
    path: "bodega/devoluciones/lotes/:id/recibo",
    texto: "Confirmar recibo",
    Icono: Undo2,
    seccion: "Bodega",
    Pantalla: ReciboDevolucion,
    permiso: "devoluciones.confirmar",
    oculta: true,
  },
  // Rutas (fase 3.1, hojas de ruta y vehículos (ADR-029)): después de Bodega, con la que comparte el armado de las hojas;
  // «Buscar envío» sigue siendo el índice de la bodega (Pitfall 10).
  { path: "rutas/hojas", texto: "Hojas de ruta", Icono: IconoRuta, seccion: "Rutas", Pantalla: HojasRuta, permiso: "hojas_ruta.ver" },
  {
    path: "rutas/hojas/:id",
    texto: "Hoja de ruta",
    Icono: IconoRuta,
    seccion: "Rutas",
    Pantalla: HojaRuta,
    permiso: "hojas_ruta.ver",
    oculta: true,
  },
  // Novedades (fase 3.4, D-15): envíos con novedad y decisiones del coordinador; no es la bandeja de conflictos de 3.5.
  { path: "rutas/novedades", texto: "Novedades", Icono: CircleAlert, seccion: "Rutas", Pantalla: Novedades, permiso: "novedades.ver" },
  // Conflictos (fase 3.5, D-04): bandeja de conflictos; no se mezcla con Novedades.
  {
    path: "rutas/conflictos",
    texto: "Conflictos",
    Icono: TriangleAlert,
    seccion: "Rutas",
    Pantalla: Conflictos,
    permiso: "conflictos.ver",
    contador: "conflictos",
  },
  {
    path: "rutas/conflictos/:id",
    texto: "Detalle del conflicto",
    Icono: TriangleAlert,
    seccion: "Rutas",
    Pantalla: DetalleConflicto,
    permiso: "conflictos.ver",
    oculta: true,
  },
  { path: "rutas/vehiculos", texto: "Vehículos", Icono: Truck, seccion: "Rutas", Pantalla: Vehiculos, permiso: "vehiculos.ver" },
  // Reportes (4.2, D-05): sin conector, valen para cualquier cuenta.
  { path: "reportes/diario", texto: "Reporte diario", Icono: Mail, seccion: "Reportes", Pantalla: ReportesDiarios, permiso: "reportes.ver" },
  {
    path: "reportes/diario/:id",
    texto: "Detalle del reporte diario",
    Icono: Mail,
    seccion: "Reportes",
    Pantalla: ReporteDiario,
    permiso: "reportes.ver",
    oculta: true,
  },
  // Antes de «Facturables» (5.1, D-12): se atiende antes de confirmar el mes.
  { path: "reportes/precios", texto: "Precios por resolver", Icono: CircleDollarSign, seccion: "Reportes", Pantalla: PreciosPorResolver, permiso: "tarifas.ver" },
  { path: "reportes/facturables", texto: "Facturables", Icono: ReceiptText, seccion: "Reportes", Pantalla: Facturables, permiso: "facturables.ver" },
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
  {
    path: "cuentas/:id/tarifas/nueva",
    texto: "Nueva tarifa",
    Icono: Building2,
    seccion: "Administración",
    Pantalla: NuevaTarifaCuenta,
    permiso: "tarifas.editar",
    oculta: true,
  },
  // Tarifas de cuenta (5.1, D-05): la general no pertenece a ninguna cuenta, por eso tiene entrada propia.
  { path: "tarifas/general", texto: "Tarifa general", Icono: Tag, seccion: "Administración", Pantalla: TarifaGeneral, permiso: "tarifas.ver" },
  // Ruta propia para la general: sin cuenta en una ruta compartida se crearía una tarifa para todos (T-5.1-44).
  {
    path: "tarifas/general/nueva",
    texto: "Nueva tarifa general",
    Icono: Tag,
    seccion: "Administración",
    Pantalla: NuevaTarifaGeneral,
    permiso: "tarifas.editar",
    oculta: true,
  },
  // `tarifas/general` va antes: el path fijo gana al parámetro.
  {
    path: "tarifas/:id",
    texto: "Detalle de la tarifa",
    Icono: Tag,
    seccion: "Administración",
    Pantalla: DetalleTarifa,
    permiso: "tarifas.ver",
    oculta: true,
  },
  {
    path: "tarifas/:id/editar",
    texto: "Editar tarifa programada",
    Icono: Tag,
    seccion: "Administración",
    Pantalla: EditarTarifa,
    permiso: "tarifas.editar",
    oculta: true,
  },
  {
    path: "tarifas/:id/corregir",
    texto: "Corregir tarifa",
    Icono: Tag,
    seccion: "Administración",
    Pantalla: CorregirTarifa,
    permiso: "tarifas.editar",
    oculta: true,
  },
  { path: "usuarios", texto: "Usuarios", Icono: UserCog, seccion: "Administración", Pantalla: Usuarios, permiso: "usuarios.ver" },
  { path: "diagnostico", texto: "Diagnóstico", Icono: Stethoscope, seccion: "Sistema", Pantalla: Diagnostico, permiso: "sistema.diagnostico" },
];
