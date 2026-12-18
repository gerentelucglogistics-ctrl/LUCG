import React from "react";
import ReactDOM from "react-dom/client";
import * as Sentry from "@sentry/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Aviso, Boton } from "@lucg/ui";
import { createBrowserRouter, Navigate, RouterProvider, useRouteError, type RouteObject } from "react-router-dom";
import { reintentarConsulta } from "./hoja/consultas";
import Entrega from "./entrega/Entrega";
import Novedad from "./entrega/Novedad";
import Parada from "./entrega/Parada";
import { MiHoja } from "./hoja/MiHoja";
import { Guardia } from "./sesion/Guardia";
import { Ingreso } from "./sesion/Ingreso";
import { CompuertaTelefono } from "./dispositivo/CompuertaTelefono";
import { CompuertaInstalacion } from "./instalacion/CompuertaInstalacion";
import { capturarAvisoInstalacion, registrarPersistencia } from "./instalacion/useInstalacion";
import "./index.css";

if (import.meta.env.VITE_SENTRY_DSN) {
  Sentry.init({ dsn: import.meta.env.VITE_SENTRY_DSN, environment: import.meta.env.VITE_APP_ENV, release: __APP_VERSION__ });
}
// Versiones anteriores guardaban respuestas de la API en la caché «api» del service worker (Pitfall 8): se borra.
void globalThis.caches?.delete?.("api");
// Import diferido: obliga a Vite a emitir el chunk del escáner y su wasm, que el service worker precachea. El wasm
// no se compila aquí (lo calientan las pantallas con cámara); un fallo llega a Sentry como rechazo no atendido.
void import("./cola/escaner");

// Ruta de diagnóstico (D-15): error de prueba solo de cliente hacia Sentry; no llama a la API.
function Diagnostico() {
  const [enviado, setEnviado] = React.useState<string | null>(null);
  const enviar = () => {
    if (!window.confirm("¿Enviar un error de prueba a Sentry?")) return;
    if (!import.meta.env.VITE_SENTRY_DSN) {
      setEnviado("Sentry no está configurado");
      return;
    }
    Sentry.captureException(new Error("Error de prueba Sentry (PWA)"));
    setEnviado("Error enviado");
  };
  return (
    <main style={{ padding: 16, paddingTop: "max(16px, env(safe-area-inset-top))" }}>
      <h1>Diagnóstico</h1>
      <button type="button" onClick={enviar} style={{ minHeight: 44, minWidth: 44, padding: "0 16px" }}>
        Enviar error de prueba
      </button>
      {enviado && <p role="status">{enviado}</p>}
    </main>
  );
}

/** Un error de pantalla no deja la app en blanco: se informa a Sentry y se ofrece volver a cargar. */
function ErrorPantalla() {
  const error = useRouteError();
  React.useEffect(() => {
    Sentry.captureException(error);
  }, [error]);
  return (
    <main className="flex min-h-dvh flex-col gap-4 bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))] text-ink">
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" tamano="pwa" onClick={() => window.location.reload()}>
            Volver a cargar
          </Boton>
        }
      >
        Algo falló en la app. Toca «Volver a cargar».
      </Aviso>
    </main>
  );
}

/** Pantalla del repartidor: instalación, sesión y teléfono habilitado, en ese orden (T-3.3-62). */
function conCompuertas(pantalla: React.ReactNode) {
  return (
    <CompuertaInstalacion>
      <Guardia>
        <CompuertaTelefono>{pantalla}</CompuertaTelefono>
      </Guardia>
    </CompuertaInstalacion>
  );
}

/**
 * Rutas del driver en todos los ambientes (D-01): ingreso, «Mi hoja», la parada, su entrega y su novedad detrás de las mismas
 * compuertas, y diagnóstico. La lista guiada de 3.2 se agrega solo si se pasa (`PROTOTIPOS`, D-19); cualquier otra ruta
 * vuelve a «Mi hoja».
 */
export function crearRutas(ListaGuiada: React.ComponentType | null): RouteObject[] {
  const rutas: RouteObject[] = [
    {
      path: "/ingreso",
      element: (
        <CompuertaInstalacion>
          <Ingreso />
        </CompuertaInstalacion>
      ),
      errorElement: <ErrorPantalla />,
    },
    { path: "/", element: conCompuertas(<MiHoja />), errorElement: <ErrorPantalla /> },
    { path: "/parada/:envioId", element: conCompuertas(<Parada />), errorElement: <ErrorPantalla /> },
    { path: "/parada/:envioId/entrega", element: conCompuertas(<Entrega />), errorElement: <ErrorPantalla /> },
    { path: "/parada/:envioId/novedad", element: conCompuertas(<Novedad />), errorElement: <ErrorPantalla /> },
    { path: "/diagnostico", element: <Diagnostico /> },
    { path: "*", element: <Navigate to="/" replace /> },
  ];
  if (ListaGuiada) {
    rutas.push({
      path: "/lista-guiada",
      element: (
        <React.Suspense fallback={null}>
          <ListaGuiada />
        </React.Suspense>
      ),
    });
  }
  return rutas;
}

// D-04 de 0.3: lo de prueba existe solo en dev (lista permitida, nunca "distinto de prod"). Vite resuelve la bandera en
// el build, así que en prod la rama muere y React.lazy no deja ningún fragmento de la lista guiada en el paquete.
const PROTOTIPOS = import.meta.env.DEV || import.meta.env.VITE_APP_ENV === "dev";
/** Cliente de consultas de la app: un 4xx no se reintenta (no mejora y demoraría el aviso varios segundos). */
export function crearClienteConsultas(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: reintentarConsulta } } });
}

const consultas = crearClienteConsultas();
const router = createBrowserRouter(crearRutas(PROTOTIPOS ? React.lazy(() => import("./lista-guiada/ListaGuiada")) : null));

function Raiz() {
  return (
    <QueryClientProvider client={consultas}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  );
}

// Sin #root (pruebas que importan `crearRutas`) no se monta nada.
const raiz = document.getElementById("root");
if (raiz) {
  // Antes de montar React: el aviso de instalación de Android llega una sola vez y muy pronto (D-18).
  capturarAvisoInstalacion();
  void registrarPersistencia().catch(() => undefined);
  ReactDOM.createRoot(raiz).render(<React.StrictMode><Raiz /></React.StrictMode>);
}
