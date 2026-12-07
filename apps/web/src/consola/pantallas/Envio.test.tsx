import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { BuscarEnvio, DetalleEnvio } from "./Envio";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const ENVIO = {
  id: "e1",
  guia_lucg: "LUCG-0001",
  estado_operativo: "RECIBIDO_BODEGA",
  estado_nombre: "Recibido sin clasificar",
  grupo_panel: "en-inventario",
  marcas: ["Entrega urgente"],
  municipio_codigo: "05045",
  creado_en: "2026-12-01T15:00:00Z",
  fecha_limite: null,
  referencias: [{ tipo: "GUIA_ALIADO", valor: "IM123" }],
  bultos: [{ id: "b1", codigo: "LUCG-0001-1" }],
  eventos: [
    { id: "v1", tipo: "IMILE_LLEGADA", actor_tipo: "CONECTOR", hora_servidor: "2026-12-01T15:00:00Z", payload: {} },
    { id: "v2", tipo: "CORRECCION", actor_tipo: "USUARIO", hora_servidor: "2026-12-02T03:30:00Z", payload: { motivo: "Dato mal digitado" } },
  ],
};

function responder(resolver: unknown, detalle: unknown = { data: ENVIO }) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/envios/resolver") return resolver;
    if (ruta === "/api/v1/envios/{envio_id}") return detalle;
    return { data: {} };
  });
}

const ui = (
  <Routes>
    <Route path="/consola/envios" element={<BuscarEnvio />} />
    <Route path="/consola/envios/:id" element={<DetalleEnvio />} />
  </Routes>
);

beforeEach(() => GET.mockReset());
afterEach(() => act(() => onlineManager.setOnline(true)));

async function buscar(texto: string) {
  await userEvent.type(await screen.findByLabelText("Referencia"), texto);
  await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
}

describe("Buscar envío", () => {
  it("ENCONTRADO navega al detalle y lo muestra con la línea de eventos en hora de Bogotá", async () => {
    responder({ data: { resultado: "ENCONTRADO", nivel: "referencia", candidatos: [{ envio_id: "e1", cuenta_id: "c1", guia_lucg: "LUCG-0001", estado_operativo: "RECIBIDO_BODEGA" }], truncado: false } });
    renderConConsulta(ui, { ruta: "/consola/envios" });
    await buscar("IM123");
    expect(await screen.findByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
    expect(screen.getByText("Recibido sin clasificar")).toBeInTheDocument();
    expect(GET).toHaveBeenCalledWith("/api/v1/envios/resolver", { params: { query: { ref: "IM123", cuenta_id: "c1" } } });
    const eventos = screen.getAllByRole("listitem").filter((li) => within(li).queryByText(/IMILE_LLEGADA|CORRECCION/));
    expect(eventos).toHaveLength(2);
    expect(screen.getAllByText("2026-12-01 10:00")).toHaveLength(2);
    expect(screen.getByText("2026-12-01 22:30")).toBeInTheDocument();
    expect(screen.getByText(/Dato mal digitado/)).toBeInTheDocument();
    expect(screen.getByText("IM123")).toBeInTheDocument();
    expect(screen.getByText("LUCG-0001-1")).toBeInTheDocument();
  });

  it("AMBIGUO lista los candidatos con enlace a cada detalle", async () => {
    responder({
      data: {
        resultado: "AMBIGUO",
        nivel: "referencia",
        candidatos: [
          { envio_id: "e1", cuenta_id: "c1", guia_lucg: "LUCG-0001", estado_operativo: "RECIBIDO_BODEGA" },
          { envio_id: "e2", cuenta_id: "c1", guia_lucg: "LUCG-0002", estado_operativo: "ENTREGADO" },
        ],
        truncado: false,
      },
    });
    renderConConsulta(ui, { ruta: "/consola/envios" });
    await buscar("PED-9");
    const enlace = await screen.findByRole("link", { name: "LUCG-0002" });
    expect(enlace).toHaveAttribute("href", expect.stringContaining("/consola/envios/e2"));
    expect(screen.getByRole("link", { name: "LUCG-0001" })).toBeInTheDocument();
  });

  it("404 muestra el vacío con instrucción", async () => {
    responder({ data: undefined, error: { title: "NO_ENCONTRADO" }, response: { status: 404 } });
    renderConConsulta(ui, { ruta: "/consola/envios" });
    await buscar("XXX");
    expect(await screen.findByText("No encontramos un envío con esa referencia")).toBeInTheDocument();
    expect(screen.getByText(/prueba con otra referencia/)).toBeInTheDocument();
  });

  it("un 500 en la búsqueda muestra el error con Reintentar", async () => {
    responder({ data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(ui, { ruta: "/consola/envios" });
    await buscar("XXX");
    const aviso = await screen.findByRole("alert");
    expect(within(aviso).getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder({ data: undefined });
    renderConConsulta(ui, { ruta: "/consola/envios?ref=IM123" });
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});

describe("Detalle de envío", () => {
  it("un 500 muestra el error con Reintentar y reintenta", async () => {
    responder({ data: undefined }, { data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const aviso = await screen.findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar el envío/);
    responder({ data: undefined }, { data: ENVIO });
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder({ data: undefined });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});
