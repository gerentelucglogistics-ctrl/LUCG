/* eslint-disable react-refresh/only-export-components -- `rutasPrototipo` es el arreglo donde los planes 11 y 12 agregan sus pantallas. */
import { useEffect } from "react";
import { Navigate, useRoutes, type RouteObject } from "react-router-dom";
import { iniciarDisparadores } from "../cola/sync";
import Cola from "./Cola";
import CierreRuta from "./CierreRuta";
import Dispositivo from "./Dispositivo";
import Entrega from "./Entrega";
import Ingreso from "./Ingreso";
import ListaGuiada from "./ListaGuiada";
import Novedad from "./Novedad";
import Parada from "./Parada";
import Recepcion from "./Recepcion";
import RutaDelDia from "./RutaDelDia";

/** Rutas relativas a `/prototipo`. Los planes 11 y 12 agregan aquí recepción, entrega, novedad, cierre, cola y prueba. */
export const rutasPrototipo: RouteObject[] = [
  { path: "ingreso", element: <Ingreso /> },
  { path: "dispositivo", element: <Dispositivo /> },
  { path: "ruta", element: <RutaDelDia /> },
  { path: "recepcion", element: <Recepcion /> },
  { path: "parada/:id", element: <Parada /> },
  { path: "parada/:id/entrega", element: <Entrega /> },
  { path: "parada/:id/novedad", element: <Novedad /> },
  { path: "cierre", element: <CierreRuta /> },
  { path: "cola", element: <Cola /> },
  { path: "prueba", element: <ListaGuiada /> },
  { path: "*", element: <Navigate to="/prototipo/ruta" replace /> },
];

export default function RutasPrototipo() {
  // Disparadores de sincronización de la skill pwa-offline: una sola vez mientras la PWA está montada.
  useEffect(() => iniciarDisparadores(), []);
  return useRoutes(rutasPrototipo);
}
