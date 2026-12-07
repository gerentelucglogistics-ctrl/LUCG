import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import * as Sentry from "@sentry/react";
import { esError4xx } from "./consola/lib/errores";
import "./index.css";

const Consola = React.lazy(() => import("./consola/Consola"));
const Portal = React.lazy(() => import("./portal/Portal"));
const Tracking = React.lazy(() => import("./tracking/Tracking"));
const Login = React.lazy(() => import("./Login"));
const Clave = React.lazy(() => import("./Clave"));

// D-04: los prototipos solo existen en desarrollo y en el ambiente dev (lista permitida, nunca "distinto de prod").
const PROTOTIPOS = import.meta.env.DEV || import.meta.env.VITE_APP_ENV === "dev";
const RutasPrototipo = PROTOTIPOS ? React.lazy(() => import("./prototipo/Rutas")) : null;

if (import.meta.env.VITE_SENTRY_DSN) {
  Sentry.init({ dsn: import.meta.env.VITE_SENTRY_DSN, environment: import.meta.env.VITE_APP_ENV, release: __APP_VERSION__ });
}

// Un 4xx no se arregla reintentando; el resto se reintenta como máximo 2 veces.
const clienteConsultas = new QueryClient({ defaultOptions: { queries: { retry: (n, e) => !esError4xx(e) && n < 2 } } });

const router = createBrowserRouter([
  { path: "/", element: <Login /> },
  { path: "/login", element: <Login /> },
  { path: "/clave", element: <Clave /> },
  { path: "/consola/*", element: <Consola /> },
  { path: "/portal/*", element: <Portal /> },
  { path: "/t/:guia", element: <Tracking /> },
  ...(RutasPrototipo ? [{ path: "/prototipo/*", element: <RutasPrototipo /> }] : []),
]);

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={clienteConsultas}>
      <React.Suspense fallback={<p>Cargando…</p>}>
        <RouterProvider router={router} />
      </React.Suspense>
    </QueryClientProvider>
  </React.StrictMode>,
);
