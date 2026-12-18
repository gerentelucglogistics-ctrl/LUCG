import "fake-indexeddb/auto";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ComponentType } from "react";
import { createMemoryRouter, MemoryRouter, RouterProvider, useRoutes, type RouteObject } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reintentarConsulta } from "./hoja/consultas";
import { crearClienteConsultas, crearRutas } from "./main";

const simulado = vi.hoisted(() => ({ getSession: vi.fn(), GET: vi.fn() }));

vi.mock("./lib", () => ({
  supabase: {
    auth: {
      getSession: simulado.getSession,
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
    },
  },
  api: { GET: simulado.GET, POST: vi.fn() },
}));
// Sin cámara ni wasm en jsdom.
vi.mock("./cola/escaner", () => ({ precargarEscaner: async () => {}, iniciarEscaneo: async () => () => {} }));
// Los disparadores de la cola no corren en estas pruebas de rutas.
vi.mock("./cola/sync", async (original) => ({ ...(await original<object>()), iniciarDisparadores: () => () => {} }));

function ListaGuiada() {
  return <p>Lista guiada</p>;
}

// Las mismas rutas con useRoutes: el enrutador de datos de jsdom choca con el AbortSignal de Node al redirigir.
function Rutas({ rutas }: { rutas: RouteObject[] }) {
  return useRoutes(rutas);
}

function montar(ruta: string, listaGuiada: ComponentType | null = null) {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={[ruta]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Rutas rutas={crearRutas(listaGuiada)} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  Object.defineProperty(window.navigator, "onLine", { value: true, configurable: true });
  simulado.getSession.mockResolvedValue({ data: { session: null } });
  simulado.GET.mockImplementation(async (ruta: string) => ({
    data:
      ruta === "/api/v1/dispositivos/mio"
        ? { estado: "ACTIVO", motivo_revocacion: null, autorizacion: { estado: "BORRADOR", texto_codigo: "AUTORIZACION_REPARTIDOR", version: null } }
        : { fecha: "2026-12-12", hoja: null },
    response: new Response(null),
  }));
});

describe("enrutador del driver", () => {
  it("sin la bandera de dev tiene ingreso, Mi hoja y diagnóstico, y no /lista-guiada", () => {
    const rutas = crearRutas(null).map((r) => r.path);
    expect(rutas).toEqual(expect.arrayContaining(["/ingreso", "/", "/diagnostico"]));
    expect(rutas).not.toContain("/lista-guiada");
  });

  it("con la bandera de dev agrega /lista-guiada y ninguna ruta del prototipo", async () => {
    const rutas = crearRutas(ListaGuiada).map((r) => r.path);
    expect(rutas).toContain("/lista-guiada");
    expect(rutas.filter((p) => p?.startsWith("/prototipo"))).toEqual([]);
    montar("/lista-guiada", ListaGuiada);
    expect(await screen.findByText("Lista guiada")).toBeInTheDocument();
  });

  it("/ sin sesión lleva al ingreso", async () => {
    montar("/");
    expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
  });

  it("/ con sesión muestra Mi hoja desde el teléfono (D-07)", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: { access_token: "t", user: { id: "u1" } } } });
    montar("/");
    expect(await screen.findByRole("heading", { name: "Mi hoja de hoy" })).toBeInTheDocument();
    // Sin disparadores no se baja la ruta: «Mi hoja» se dibuja de Dexie y nunca pide la hoja en línea.
    expect(await screen.findByText("Aún no tienes tu ruta en este teléfono. Toca «Actualizar».")).toBeInTheDocument();
    expect(simulado.GET).not.toHaveBeenCalledWith("/api/v1/hojas-ruta/mia");
  });

  it("registra la parada, su entrega y su novedad envueltas como «Mi hoja» (T-3.3-62)", () => {
    const rutas = crearRutas(null);
    const envoltorio = (path: string) => {
      const el = rutas.find((r) => r.path === path)?.element as { type: unknown; props: { children: { type: unknown; props: { children: { type: unknown } } } } };
      return [el.type, el.props.children.type, el.props.children.props.children.type];
    };
    const paradas = ["/parada/:envioId", "/parada/:envioId/entrega", "/parada/:envioId/novedad"];
    expect(rutas.map((r) => r.path)).toEqual(expect.arrayContaining(paradas));
    for (const path of paradas) expect(envoltorio(path)).toEqual(envoltorio("/"));
  });

  it.each(["/parada/e1", "/parada/e1/entrega", "/parada/e1/novedad"])("%s sin sesión lleva al ingreso", async (ruta) => {
    montar(ruta);
    expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
    expect(screen.queryByText("Esta parada no está en tu ruta")).not.toBeInTheDocument();
  });

  it("/parada/:envioId con sesión muestra la parada desde el teléfono", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: { access_token: "t", user: { id: "u1" } } } });
    montar("/parada/e1");
    expect(await screen.findByRole("heading", { name: "Parada" })).toBeInTheDocument();
    expect(await screen.findByText("Esta parada no está en tu ruta")).toBeInTheDocument();
  });

  it("/parada/:envioId/entrega con sesión muestra la entrega", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: { access_token: "t", user: { id: "u1" } } } });
    montar("/parada/e1/entrega");
    expect(await screen.findByRole("heading", { name: "Entregar" })).toBeInTheDocument();
    expect(await screen.findByText("Esta parada no está en tu ruta")).toBeInTheDocument();
  });

  it("/parada/:envioId/novedad con sesión muestra «Reportar novedad»", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: { access_token: "t", user: { id: "u1" } } } });
    montar("/parada/e1/novedad");
    expect(await screen.findByRole("heading", { name: "Reportar novedad" })).toBeInTheDocument();
    expect(await screen.findByText("Esta parada no está en tu ruta")).toBeInTheDocument();
  });

  it("un error de pantalla muestra «Volver a cargar» en vez de dejar la app en blanco (WR-06)", async () => {
    const rutas = crearRutas(null);
    for (const path of ["/", "/ingreso", "/parada/:envioId", "/parada/:envioId/entrega", "/parada/:envioId/novedad"]) expect(rutas.find((r) => r.path === path)?.errorElement).toBeTruthy();
    function Falla(): never {
      throw new Error("pantalla rota");
    }
    const errorElement = rutas.find((r) => r.path === "/")!.errorElement;
    const router = createMemoryRouter([{ path: "/", element: <Falla />, errorElement }], { initialEntries: ["/"] });
    vi.spyOn(console, "error").mockImplementation(() => {});
    render(<RouterProvider router={router} />);
    expect(await screen.findByText("Algo falló en la app. Toca «Volver a cargar».")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Volver a cargar" })).toBeInTheDocument();
  });

  it("el cliente de consultas no reintenta los 4xx (WR-08)", () => {
    expect(crearClienteConsultas().getDefaultOptions().queries?.retry).toBe(reintentarConsulta);
  });

  it("/diagnostico sigue disponible", () => {
    montar("/diagnostico");
    expect(screen.getByRole("heading", { name: "Diagnóstico" })).toBeInTheDocument();
  });

  it("sin la bandera de dev, /lista-guiada vuelve a Mi hoja (y sin sesión, al ingreso)", async () => {
    montar("/lista-guiada");
    expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
    expect(screen.queryByText("Lista guiada")).not.toBeInTheDocument();
  });
});

describe("instalación en iPhone antes del ingreso (D-18)", () => {
  const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1";

  beforeEach(() => {
    Object.defineProperty(window.navigator, "userAgent", { value: IPHONE, configurable: true });
  });
  afterEach(() => {
    for (const nombre of ["userAgent", "standalone"]) delete (window.navigator as unknown as Record<string, unknown>)[nombre];
  });

  it.each(["/ingreso", "/", "/parada/e1", "/parada/e1/entrega", "/parada/e1/novedad"])("%s sin instalar muestra «Instala la app para trabajar» y no el ingreso", async (ruta) => {
    montar(ruta);
    expect(await screen.findByRole("heading", { name: "Instala la app para trabajar" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Iniciar sesión" })).not.toBeInTheDocument();
  });

  it("/diagnostico no se bloquea", () => {
    montar("/diagnostico");
    expect(screen.getByRole("heading", { name: "Diagnóstico" })).toBeInTheDocument();
  });

  it("con la app instalada, /ingreso muestra el ingreso", async () => {
    Object.defineProperty(window.navigator, "standalone", { value: true, configurable: true });
    montar("/ingreso");
    expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
  });
});
