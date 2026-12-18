import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "./lib/prueba";
import Marco, { IndiceConsola } from "./Marco";

const CUENTAS = [
  { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true },
  { id: "c2", nombre: "IMILE Norte", tipo: "ALIADO", contrato_vigente: true },
];
const signOut = vi.fn();
let yoPrueba: Record<string, unknown> = { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg" };
let abiertos = 0;
const pedidas: string[] = [];
vi.mock("../lib", () => ({
  api: {
    GET: async (ruta: string) => {
      pedidas.push(ruta);
      if (ruta === "/api/v1/cuentas") return { data: CUENTAS };
      if (ruta === "/api/v1/conflictos/resumen") return { data: { abiertos } };
      return { data: yoPrueba };
    },
  },
  supabase: { auth: { signOut: (...a: unknown[]) => signOut(...a) } },
}));

function Contenido() {
  const { pathname, search } = useLocation();
  return <p>{`contenido ${pathname}${search}`}</p>;
}

const ui = (
  <Routes>
    <Route element={<Marco />}>
      <Route path="/consola/imile" element={<Contenido />} />
      <Route path="/consola/imile/importaciones/:id" element={<Contenido />} />
    </Route>
  </Routes>
);

// Índice real de la consola: rutas relativas a /consola como en Consola.tsx.
const conIndice = (
  <Routes>
    <Route path="/consola" element={<Marco />}>
      <Route index element={<IndiceConsola />} />
      <Route path="imile" element={<Contenido />} />
      <Route path="envios" element={<Contenido />} />
    </Route>
  </Routes>
);

afterEach(() => {
  yoPrueba = { usuario: "ana", rol_db: "lucg_api", org_tipo: "lucg" };
  abiertos = 0;
  pedidas.length = 0;
  act(() => onlineManager.setOnline(true));
});

describe("Marco", () => {
  it("muestra la navegación desde rutas.ts y el usuario de /yo", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Tablero IMILE" })).not.toHaveLength(0);
    expect(await screen.findByText("ana")).toBeInTheDocument();
    expect(screen.queryByText(/Sin conexión/)).not.toBeInTheDocument();
  });

  it("no lista en la navegación las rutas con parámetros", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Buscar envío" })).not.toHaveLength(0);
    expect(screen.queryByRole("link", { name: "Detalle de envío" })).not.toBeInTheDocument();
  });

  it("sin conexión muestra el aviso de datos desactualizados", async () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findByText(/Sin conexión\. Los datos pueden estar desactualizados/)).toBeInTheDocument();
  });

  it("cambiar de cuenta actualiza ?cuenta= y conserva la ruta y la página sin recargar", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c1&rango=3-5&posicion=50" });
    const selector = await screen.findByLabelText("Cuenta");
    expect(selector).toHaveTextContent("IMILE");
    await userEvent.click(selector);
    await userEvent.click(await screen.findByRole("option", { name: "IMILE Norte" }));
    expect(await screen.findByText("contenido /consola/imile?cuenta=c2&rango=3-5")).toBeInTheDocument();
  });

  it("los enlaces del menú conservan ?cuenta= para no volver a la cuenta por defecto", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c2" });
    const enlaces = await screen.findAllByRole("link", { name: "Cargar archivo" });
    expect(enlaces[0]).toHaveAttribute("href", "/consola/imile/carga?cuenta=c2");
  });

  it("en una página de detalle queda resaltada su sección y no el tablero", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile/importaciones/abc?cuenta=c1" });
    const [importaciones] = await screen.findAllByRole("link", { name: "Importaciones" });
    const [tablero] = screen.getAllByRole("link", { name: "Tablero IMILE" });
    expect(importaciones).toHaveAttribute("aria-current", "page");
    expect(tablero).not.toHaveAttribute("aria-current");
  });

  it("sin liquidacion.ver no lista las entradas de liquidación; con el permiso aparecen", async () => {
    yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver", "envios.ver"] };
    const { unmount } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("ana");
    await waitFor(() => expect(screen.queryByRole("link", { name: "Liquidación" })).not.toBeInTheDocument());
    expect(screen.queryByRole("link", { name: "Repartidores" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Tablero IMILE" })).not.toHaveLength(0);
    unmount();

    yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver", "liquidacion.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Liquidación" })).not.toHaveLength(0);
  });

  it("«Cuentas» de la sección «Administración» aparece solo con cuentas.ver", async () => {
    yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver"] };
    const { unmount } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("ana");
    await waitFor(() => expect(screen.queryByRole("link", { name: "Cuentas" })).not.toBeInTheDocument());
    unmount();

    yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver", "cuentas.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Cuentas" })).not.toHaveLength(0);
  });

  it("la bodega ve Relaciones y Actas en «Recepción» y no ve IMILE (D-06)", async () => {
    yoPrueba = { usuario: "beto", permisos: ["envios.ver", "envios.recibir", "relaciones.ver", "actas.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("beto");
    expect(await screen.findAllByRole("link", { name: "Relaciones" })).not.toHaveLength(0);
    expect(screen.getAllByRole("link", { name: "Actas" })).not.toHaveLength(0);
    expect(screen.getAllByText("Recepción")).not.toHaveLength(0);
    await waitFor(() => expect(screen.queryByRole("link", { name: "Tablero IMILE" })).not.toBeInTheDocument());
    expect(screen.queryByRole("link", { name: "Cargar archivo" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Detalle de relación" })).not.toBeInTheDocument();
  });

  it("mientras /yo carga no filtra las entradas existentes", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(screen.getAllByRole("link", { name: "Repartidores" })).not.toHaveLength(0);
    expect(await screen.findByText("ana")).toBeInTheDocument();
  });

  it("al salir cierra la sesión y vacía la caché de consultas", async () => {
    const { cliente } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("ana");
    expect(cliente.getQueryCache().getAll().length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Salir" }));
    expect(signOut).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(cliente.getQueryCache().getAll()).toHaveLength(0));
  });

  describe("contador de conflictos (fase 3.5, D-04)", () => {
    const resumenPedido = () => pedidas.includes("/api/v1/conflictos/resumen");

    it("con conflictos.ver la entrada «Conflictos» muestra los abiertos que da /conflictos/resumen", async () => {
      yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver", "conflictos.ver"] };
      abiertos = 3;
      renderConConsulta(ui, { ruta: "/consola/imile" });
      const [entrada] = await screen.findAllByRole("link", { name: /^Conflictos/ });
      expect(await within(entrada!).findByText("3")).toBeInTheDocument();
      expect(entrada).toHaveAccessibleName("Conflictos 3 conflictos abiertos");
      expect(entrada).toHaveAttribute("href", expect.stringMatching(/^\/consola\/rutas\/conflictos(\?|$)/));
    });

    it("con 0 abiertos no hay insignia", async () => {
      yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver", "conflictos.ver"] };
      renderConConsulta(ui, { ruta: "/consola/imile" });
      await waitFor(() => expect(resumenPedido()).toBe(true));
      const [entrada] = await screen.findAllByRole("link", { name: "Conflictos" });
      expect(entrada).toHaveTextContent(/^Conflictos$/);
    });

    it("bodega (sin conflictos.ver) no ve la entrada ni pide el contador", async () => {
      yoPrueba = { usuario: "beto", permisos: ["envios.ver", "hojas_ruta.ver", "novedades.ver"] };
      abiertos = 3;
      renderConConsulta(ui, { ruta: "/consola/imile" });
      await screen.findByText("beto");
      await waitFor(() => expect(screen.queryByRole("link", { name: /^Conflictos/ })).not.toBeInTheDocument());
      expect(screen.getAllByRole("link", { name: "Novedades" })).not.toHaveLength(0);
      expect(resumenPedido()).toBe(false);
    });

    it("mientras /yo carga la entrada se ve, pero el contador no se pide", () => {
      renderConConsulta(ui, { ruta: "/consola/imile" });
      expect(screen.getAllByRole("link", { name: "Conflictos" })).not.toHaveLength(0);
      expect(resumenPedido()).toBe(false);
    });
  });

  describe("índice de la consola (Pitfall 10)", () => {
    it("un usuario de bodega aterriza en la primera pantalla que su rol permite, nunca en imile", async () => {
      yoPrueba = { usuario: "beto", permisos: ["envios.ver", "envios.recibir", "relaciones.ver", "actas.ver"] };
      renderConConsulta(conIndice, { ruta: "/consola" });
      expect(await screen.findByText(/^contenido \/consola\/envios(\?|$)/)).toBeInTheDocument();
      expect(screen.queryByText(/^contenido \/consola\/imile/)).not.toBeInTheDocument();
    });

    it("el coordinador sigue aterrizando en el tablero IMILE", async () => {
      yoPrueba = { usuario: "ana", permisos: ["seguimiento.ver", "envios.ver", "liquidacion.ver", "cuentas.ver"] };
      renderConConsulta(conIndice, { ruta: "/consola" });
      expect(await screen.findByText(/^contenido \/consola\/imile(\?|$)/)).toBeInTheDocument();
    });

    it("sin ninguna pantalla permitida muestra «Sin permiso» en vez de navegar", async () => {
      yoPrueba = { usuario: "eva", permisos: [] };
      renderConConsulta(conIndice, { ruta: "/consola" });
      expect(await screen.findByText("No tienes permiso para ver esta pantalla.")).toBeInTheDocument();
      expect(screen.queryByText(/^contenido/)).not.toBeInTheDocument();
    });
  });
});
