import { onlineManager, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import DetalleTarifa from "./DetalleTarifa";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) } }));

const MOTIVO = "El precio base quedó mal digitado: decía treinta mil y lo acordado con la cuenta eran tres mil pesos.";
const CREADA = {
  numero: 1,
  tipo: "CREADA",
  autor: "Sara Pérez",
  creado_en: "2027-01-01T13:00:00Z",
  motivo: null,
  envios_cambiados: 0,
  vigente_desde: null,
  cambios: [],
};
const corregida = (envios_cambiados: number) => ({
  ...CREADA,
  numero: 2,
  tipo: "CORREGIDA",
  autor: "Ana Ruiz",
  creado_en: "2027-01-03T15:30:00Z",
  motivo: MOTIVO,
  envios_cambiados,
  cambios: [
    { municipio: null, zona: null, tipo: "CAMBIADO", valores: [{ campo: "BASE", antes: 30000, despues: 3000 }] },
    { municipio: "Turbo", zona: null, tipo: "CAMBIADO", valores: [{ campo: "DEVOLUCION", antes: null, despues: 4000 }] },
  ],
});
const TARIFA = {
  id: "t1",
  cuenta_id: "c1",
  cuenta_nombre: "Tienda La Esquina",
  servicio: "ULTIMA_MILLA",
  servicio_nombre: "Última milla",
  vigente_desde: "2027-01-01",
  vigente_hasta: null,
  estado: "VIGENTE",
  revision_actual: 2,
  valores: { base: 3000, kilos_incluidos: null, kilo_adicional: 0, bulto_adicional: 0, devolucion: null },
  excepciones: [],
  acciones_permitidas: ["CORREGIR"],
  fecha_minima: null,
  revisiones: [corregida(42), CREADA],
};

let respuesta: () => unknown;

beforeEach(() => {
  GET.mockReset();
  GET.mockImplementation(async () => respuesta());
  respuesta = () => ({ data: TARIFA });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

function Destino() {
  const { pathname, search } = useLocation();
  return <p>{`en ${pathname}${search}`}</p>;
}

const rutas = (
  <Routes>
    <Route path="/consola/tarifas/:id" element={<DetalleTarifa />} />
    <Route path="*" element={<Destino />} />
  </Routes>
);
const montar = (ruta = "/consola/tarifas/t1") => renderConConsulta(rutas, { ruta });

const cambios = async () => {
  const titulo = await screen.findByRole("heading", { name: "Cambios de esta tarifa" });
  return within(titulo.parentElement!).getAllByRole("listitem");
};

describe("detalle de la tarifa: encabezado y valores", () => {
  it("dice de quién es, su situación, vigencia y servicio, y sus valores", async () => {
    montar("/consola/tarifas/t1?cuenta=c9");
    expect(await screen.findByRole("heading", { level: 1, name: "Tarifa de Tienda La Esquina" })).toBeInTheDocument();
    expect(screen.getByText("Vigente")).toBeInTheDocument();
    expect(screen.getByText("Desde el 1 ene 2027")).toBeInTheDocument();
    expect(screen.getByText("Última milla")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a las tarifas de Tienda La Esquina" })).toHaveAttribute(
      "href",
      "/consola/cuentas/c1?cuenta=c9&pestana=tarifas",
    );
    const valores = screen.getByRole("table", { name: "Valores de la tarifa" });
    expect(valores).toHaveTextContent("$ 3.000");
    expect(valores).toHaveTextContent("El peso no cambia el precio");
    expect(valores).toHaveTextContent("No se cobra");
    expect(GET).toHaveBeenCalledWith("/api/v1/tarifas/{tarifa_id}", { params: { path: { tarifa_id: "t1" } } });
  });

  it("los cinco valores salen en «Todos los destinos» y en cada excepción", async () => {
    const valores = { base: 8000, kilos_incluidos: 5, kilo_adicional: 500, bulto_adicional: 2000, devolucion: 4000 };
    const turbo = { base: 9500, kilos_incluidos: 7, kilo_adicional: 600, bulto_adicional: 2500, devolucion: 4500 };
    const destino = { municipio_codigo: "05837", municipio: "Turbo", zona_id: null, zona: null };
    respuesta = () => ({ data: { ...TARIFA, valores, excepciones: [{ ...turbo, ...destino }] } });
    montar();
    const filas = within(await screen.findByRole("table", { name: "Valores de la tarifa" })).getAllByRole("row").slice(1);
    const textos = filas.map((f) => within(f).getAllByRole("cell").map((c) => c.textContent));
    expect(textos).toEqual([
      ["Todos los destinos", "$ 8.000", "5 kg", "$ 500", "$ 2.000", "$ 4.000"],
      ["Turbo", "$ 9.500", "7 kg", "$ 600", "$ 2.500", "$ 4.500"],
    ]);
  });

  it("la general lo dice en el título y vuelve a «Tarifa general»", async () => {
    respuesta = () => ({ data: { ...TARIFA, cuenta_id: null, cuenta_nombre: null, vigente_hasta: "2027-03-31" } });
    montar();
    expect(await screen.findByRole("heading", { level: 1, name: "Tarifa general" })).toBeInTheDocument();
    expect(screen.getByText("Del 1 ene 2027 al 31 mar 2027")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a la tarifa general" })).toHaveAttribute(
      "href",
      "/consola/tarifas/general",
    );
  });
});

describe("detalle de la tarifa: acciones según la API", () => {
  it.each([
    ["EDITAR", "PROGRAMADA", "Editar tarifa", "editar"],
    ["CORREGIR", "VIGENTE", "Corregir tarifa", "corregir"],
    ["CORREGIR", "CERRADA", "Corregir tarifa", "corregir"],
  ])("%s en una %s ofrece «%s»", async (accion, estado, boton, ruta) => {
    respuesta = () => ({ data: { ...TARIFA, estado, acciones_permitidas: [accion] } });
    montar();
    await userEvent.click(await screen.findByRole("button", { name: boton }));
    expect(await screen.findByText(`en /consola/tarifas/t1/${ruta}`)).toBeInTheDocument();
  });

  it("la ayuda de corregir solo acompaña a «Corregir tarifa»", async () => {
    respuesta = () => ({ data: { ...TARIFA, estado: "PROGRAMADA", acciones_permitidas: ["EDITAR"] } });
    montar();
    await screen.findByRole("button", { name: "Editar tarifa" });
    expect(screen.queryByText(/Corregir es para un valor mal digitado/)).not.toBeInTheDocument();
  });

  it("sin acciones (coordinador) no hay botones", async () => {
    respuesta = () => ({ data: { ...TARIFA, acciones_permitidas: [] } });
    montar();
    await screen.findByRole("heading", { level: 1 });
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it("sin conexión la acción queda deshabilitada", async () => {
    montar();
    const boton = await screen.findByRole("button", { name: "Corregir tarifa" });
    act(() => onlineManager.setOnline(false));
    expect(boton).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});

describe("detalle de la tarifa: cambios", () => {
  it.each([
    [1, "Corregida: cambió el precio de 1 envío"],
    [42, "Corregida: cambió el precio de 42 envíos"],
  ])("corregida con %i: la más reciente arriba, valores «de … a …», motivo y autor", async (n, titulo) => {
    respuesta = () => ({ data: { ...TARIFA, revisiones: [corregida(n), CREADA] } });
    montar();
    const [primera, segunda] = await cambios();
    expect(primera).toHaveTextContent(titulo);
    expect(primera).toHaveTextContent("Todos los destinos · Precio base: de $ 30.000 → a $ 3.000");
    expect(primera).toHaveTextContent("Turbo · Devolución: de No se cobra → a $ 4.000");
    expect(within(primera!).getAllByText("→", { exact: false })[0]).toHaveAttribute("aria-hidden", "true");
    expect(primera).toHaveTextContent(`Motivo: ${MOTIVO}`);
    expect(primera).toHaveTextContent("Ana Ruiz · 3 ene 2027, 10:30");
    expect(segunda).toHaveTextContent("Creada");
    expect(segunda).toHaveTextContent("Sara Pérez");
  });

  it("editada antes de empezar: la fecha que se movió y las excepciones nuevas o quitadas", async () => {
    const editada = {
      ...CREADA,
      numero: 2,
      tipo: "EDITADA",
      vigente_desde: { antes: "2027-02-01", despues: "2027-02-05" },
      cambios: [
        { municipio: "Apartadó", zona: null, tipo: "NUEVO", valores: [] },
        { municipio: "Turbo", zona: "Centro", tipo: "QUITADO", valores: [] },
      ],
    };
    respuesta = () => ({ data: { ...TARIFA, revisiones: [editada, CREADA] } });
    montar();
    const [primera] = await cambios();
    expect(primera).toHaveTextContent("Editada antes de empezar");
    expect(primera).toHaveTextContent("Vigente desde: de 1 feb 2027 → a 5 feb 2027");
    expect(primera).toHaveTextContent("Apartadó: excepción nueva");
    expect(primera).toHaveTextContent("Turbo · Centro: sin excepción");
  });
});

describe("detalle de la tarifa: motivo largo", () => {
  it("un motivo de varias líneas sale completo y parte línea", async () => {
    const motivo = `Primera línea del motivo.\n${"palabralarga".repeat(12)}`;
    respuesta = () => ({ data: { ...TARIFA, revisiones: [{ ...corregida(2), motivo }, CREADA] } });
    montar();
    const texto = await screen.findByText((_, e) => e?.tagName === "SPAN" && e.textContent === `Motivo: ${motivo}`);
    expect(texto).toHaveClass("whitespace-pre-line", "wrap-anywhere");
  });
});

describe("detalle de la tarifa: estados", () => {
  it("una que no existe dice «No encontramos esa tarifa.»", async () => {
    respuesta = () => ({ error: { title: "TARIFA_CUENTA_NO_ENCONTRADA" }, response: { status: 404 } });
    montar();
    expect(await screen.findByText("No encontramos esa tarifa.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("con 403 muestra «Sin permiso»", async () => {
    respuesta = () => ({ error: { title: "NO_AUTORIZADO" }, response: { status: 403 } });
    montar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin datos muestra el esqueleto y, si falla, «Reintentar»", async () => {
    respuesta = () => ({ error: { title: "ERROR_API" }, response: { status: 500 } });
    montar();
    expect(screen.getByText("Cargando…")).toBeInTheDocument();
    expect(await screen.findByText(/No pudimos cargar la tarifa\./)).toBeInTheDocument();
    respuesta = () => ({ data: TARIFA });
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("heading", { level: 1 })).toBeInTheDocument();
  });

  it("un refresco que falla deja los datos y agrega el aviso", async () => {
    const { cliente } = montar();
    await screen.findByRole("heading", { level: 1 });
    respuesta = () => ({ error: { title: "ERROR_API" }, response: { status: 500 } });
    await act(() => cliente.refetchQueries());
    expect(await screen.findByText(/No pudimos actualizar la tarifa\./)).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Valores de la tarifa" })).toBeInTheDocument();
  });

  it("el aviso de éxito que llega al navegar recibe el foco", async () => {
    const aviso = "Tarifa guardada. Rige desde el 1 ene 2027.";
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={[{ pathname: "/consola/tarifas/t1", state: { aviso } }]}>{rutas}</MemoryRouter>
      </QueryClientProvider>,
    );
    const texto = await screen.findByText(aviso);
    expect(texto.closest("[tabindex='-1']")).toHaveFocus();
  });
});
