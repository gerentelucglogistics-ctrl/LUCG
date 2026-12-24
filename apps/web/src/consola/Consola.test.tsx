import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import Consola from "./Consola";
import { renderConConsulta } from "./lib/prueba";

const CON_CONECTOR = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true, usa_conector: true };
const SIN_CONECTOR = { id: "c3", nombre: "Aliada Uno", tipo: "ALIADO", contrato_vigente: true, usa_conector: false };
const TITULO = "Esta cuenta no usa el conector IMILE";

const lista = (...cuentas: object[]) => () => ({ data: cuentas as unknown });
const fallo = (status: number, title = "ERROR_API") => () => ({ error: { title }, response: { status } });

let respuestaCuentas: () => unknown = lista(CON_CONECTOR);
let respuestaImportaciones: () => unknown = () => ({ data: { total: 0, posicion: 0, limite: 50, items: [] } });
const pedidas: string[] = [];

vi.mock("../lib", () => ({
  api: {
    GET: async (ruta: string) => {
      pedidas.push(ruta);
      if (ruta === "/api/v1/cuentas") return respuestaCuentas();
      if (ruta === "/api/v1/yo") return { data: { usuario: "ana", org_tipo: "lucg" } };
      if (ruta === "/api/v1/conflictos/resumen") return { data: { abiertos: 0 } };
      if (ruta === "/api/v1/liquidacion/periodos") return { data: [] };
      if (ruta === "/api/v1/importaciones") return respuestaImportaciones();
      return { data: {} };
    },
    POST: async () => ({ data: {} }),
  },
  supabase: {
    auth: {
      getSession: async () => ({ data: { session: { access_token: "t" } } }),
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => undefined } } }),
      signOut: vi.fn(),
    },
  },
}));

function Ubicacion() {
  const { pathname } = useLocation();
  return <span data-testid="ubicacion">{pathname}</span>;
}

function montar(ruta: string) {
  return renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/*" element={<Consola />} />
      </Routes>
      <Ubicacion />
    </>,
    { ruta },
  );
}

const PETICION_IMILE = /^\/api\/v1\/(seguimiento|importaciones|calidad|equivalencias|cierres)/;
const RUTAS_IMILE = [
  "/consola/imile",
  "/consola/imile/carga",
  "/consola/imile/importaciones",
  "/consola/imile/importaciones/abc",
  "/consola/imile/hallazgos",
  "/consola/imile/equivalencias",
  "/consola/imile/cierre",
  "/consola/imile/cierre/2026-11",
];

beforeEach(() => {
  pedidas.length = 0;
  respuestaCuentas = lista(CON_CONECTOR);
  respuestaImportaciones = () => ({ data: { total: 0, posicion: 0, limite: 50, items: [] } });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("rutas IMILE según la cuenta (fase 3.5.1, D-08)", () => {
  it.each(RUTAS_IMILE)("%s con una cuenta sin conector lo explica y no pide datos IMILE", async (ruta) => {
    respuestaCuentas = lista(SIN_CONECTOR);
    montar(`${ruta}?cuenta=c3`);
    expect(await screen.findByText(TITULO)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Envíos" })).toHaveAttribute("href", "/consola/envios?cuenta=c3");
    expect(screen.getByTestId("ubicacion").textContent).toBe(ruta);
    expect(pedidas.filter((p) => PETICION_IMILE.test(p))).toEqual([]);
  });

  it("Liquidación no depende del conector (D-04)", async () => {
    respuestaCuentas = lista(SIN_CONECTOR);
    montar("/consola/liquidacion?cuenta=c3");
    expect(await screen.findByText(/Aún no hay periodos de liquidación\. Se crean/)).toBeInTheDocument();
    expect(screen.queryByText(TITULO)).not.toBeInTheDocument();
  });

  it("sin el campo usa_conector muestra el estado sin conector y no pide datos IMILE", async () => {
    respuestaCuentas = lista({ ...CON_CONECTOR, usa_conector: undefined });
    montar("/consola/imile/carga?cuenta=c1");
    expect(await screen.findByText(TITULO)).toBeInTheDocument();
    expect(pedidas.filter((p) => PETICION_IMILE.test(p))).toEqual([]);
  });

  it("con conector monta la pantalla", async () => {
    montar("/consola/imile/carga?cuenta=c1");
    expect(await screen.findByRole("heading", { name: "Carga de archivos IMILE" })).toBeInTheDocument();
    expect(screen.queryByText(TITULO)).not.toBeInTheDocument();
  });

  it("un 409 CUENTA_SIN_CONECTOR en una pantalla abierta muestra el mismo estado, sin «Reintentar»", async () => {
    respuestaImportaciones = fallo(409, "CUENTA_SIN_CONECTOR");
    montar("/consola/imile/importaciones?cuenta=c1");
    expect(await screen.findByText(TITULO)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Envíos" })).toHaveAttribute("href", "/consola/envios?cuenta=c1");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });
});

describe("la pantalla abierta no se desmonta", () => {
  async function elegirArchivo() {
    const montaje = montar("/consola/imile/carga?cuenta=c1");
    await userEvent.upload(
      await screen.findByLabelText("Archivo de IMILE"),
      new File([new Uint8Array([1])], "llegada.xlsx"),
    );
    expect(screen.getByTestId("archivo-nombre")).toHaveTextContent("llegada.xlsx");
    return montaje;
  }

  it("si falla un refresco de la lista de cuentas, el archivo elegido sigue", async () => {
    const { cliente } = await elegirArchivo();
    respuestaCuentas = fallo(500);
    await act(() => cliente.invalidateQueries({ queryKey: ["cuentas"] }));
    await waitFor(() => expect(cliente.getQueryState(["cuentas", "aliados"])?.status).toBe("error"));
    expect(screen.getByTestId("archivo-nombre")).toHaveTextContent("llegada.xlsx");
  });

  it("si se pierde la conexión, el archivo elegido sigue", async () => {
    await elegirArchivo();
    act(() => onlineManager.setOnline(false));
    expect(screen.getByTestId("archivo-nombre")).toHaveTextContent("llegada.xlsx");
  });
});

describe("rutas IMILE sin lista de cuentas", () => {
  const RUTA = "/consola/imile/carga?cuenta=c1";

  it("con un 500 ofrece un solo «Reintentar» y al volver la API monta la pantalla", async () => {
    respuestaCuentas = fallo(500);
    montar(RUTA);
    expect(await screen.findByText(/No pudimos cargar las cuentas/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Reintentar" })).toHaveLength(1);
    respuestaCuentas = lista(CON_CONECTOR);
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("heading", { name: "Carga de archivos IMILE" })).toBeInTheDocument();
  });

  it("con un 403 dice «Sin permiso»", async () => {
    respuestaCuentas = fallo(403, "NO_AUTORIZADO");
    montar(RUTA);
    expect(await screen.findByText("No tienes permiso para ver esta pantalla.")).toBeInTheDocument();
  });

  it("sin conexión lo dice en vez de dejar el esqueleto", async () => {
    act(() => onlineManager.setOnline(false));
    montar(RUTA);
    // El aviso del marco y el estado de la ruta.
    await waitFor(() => expect(screen.getAllByText(/Sin conexión/)).toHaveLength(2));
    expect(screen.queryByText("Cargando…")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Archivo de IMILE")).not.toBeInTheDocument();
  });

  it("sin cuentas aliadas activas lo dice", async () => {
    respuestaCuentas = lista();
    montar(RUTA);
    expect(await screen.findByText("No hay cuentas aliadas activas")).toBeInTheDocument();
    expect(screen.queryByLabelText("Archivo de IMILE")).not.toBeInTheDocument();
  });
});
