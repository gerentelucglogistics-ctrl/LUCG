import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import type { ComponentType } from "react";
import { createMemoryRouter, MemoryRouter, RouterProvider, useRoutes, type RouteObject } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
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

function Prototipo() {
  return <p>Prototipo</p>;
}

// Las mismas rutas con useRoutes: el enrutador de datos de jsdom choca con el AbortSignal de Node al redirigir.
function Rutas({ rutas }: { rutas: RouteObject[] }) {
  return useRoutes(rutas);
}

function montar(ruta: string, prototipo: ComponentType | null = null) {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={cliente}>
      <MemoryRouter initialEntries={[ruta]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <Rutas rutas={crearRutas(prototipo)} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  Object.defineProperty(window.navigator, "onLine", { value: true, configurable: true });
  simulado.getSession.mockResolvedValue({ data: { session: null } });
  simulado.GET.mockResolvedValue({ data: { fecha: "2026-12-12", hoja: null }, response: new Response(null) });
});

describe("enrutador del driver", () => {
  it("sin prototipos tiene ingreso, Mi hoja y diagnóstico, y no /prototipo", () => {
    const rutas = crearRutas(null).map((r) => r.path);
    expect(rutas).toEqual(expect.arrayContaining(["/ingreso", "/", "/diagnostico"]));
    expect(rutas).not.toContain("/prototipo/*");
  });

  it("con prototipos agrega /prototipo/*", async () => {
    expect(crearRutas(Prototipo).map((r) => r.path)).toContain("/prototipo/*");
    montar("/prototipo/ruta", Prototipo);
    expect(await screen.findByText("Prototipo")).toBeInTheDocument();
  });

  it("/ sin sesión lleva al ingreso", async () => {
    montar("/");
    expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
  });

  it("/ con sesión muestra Mi hoja", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: { access_token: "t", user: { id: "u1" } } } });
    montar("/");
    expect(await screen.findByRole("heading", { name: "Mi hoja de hoy" })).toBeInTheDocument();
    expect(await screen.findByText("No tienes hoja de ruta para hoy. Pregunta al coordinador.")).toBeInTheDocument();
    expect(simulado.GET).toHaveBeenCalledWith("/api/v1/hojas-ruta/mia");
  });

  it("un error de pantalla muestra «Volver a cargar» en vez de dejar la app en blanco (WR-06)", async () => {
    const rutas = crearRutas(null);
    for (const path of ["/", "/ingreso"]) expect(rutas.find((r) => r.path === path)?.errorElement).toBeTruthy();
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

  it("sin prototipos, /prototipo/* vuelve a Mi hoja (y sin sesión, al ingreso)", async () => {
    montar("/prototipo/ruta");
    expect(await screen.findByRole("heading", { name: "Iniciar sesión" })).toBeInTheDocument();
    expect(screen.queryByText("Prototipo")).not.toBeInTheDocument();
  });
});
