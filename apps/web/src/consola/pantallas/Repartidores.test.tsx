import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { ListaRepartidores, TarifasRepartidor } from "./Repartidores";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
  },
}));

const ANA = { vinculacion: "POR_ENTREGA", id: "r1", nombre: "Ana Pérez", tipo_documento: "CC", numero_documento: "1001", activo: true, sin_documento: false };
const DOC_VENCIDO = { tipo: "LICENCIA", numero: "L-1", vence: "2026-11-01", estado: "VENCIDO" };
const DOC_POR_VENCER = { tipo: "ARL", numero: "A-9", vence: "2026-12-20", estado: "POR_VENCER" };
const BETO = {
  id: "r3", nombre: "Beto Ríos", tipo_documento: "CC", numero_documento: "2002", activo: true, sin_documento: false,
  vinculacion: "NOMINA", usuario_id: "u1", documentos: [DOC_VENCIDO], alerta_documentos: "VENCIDO",
};
const CARLA = {
  id: "r4", nombre: "Carla Mesa", tipo_documento: "CC", numero_documento: "3003", activo: true, sin_documento: false,
  vinculacion: "POR_ENTREGA", usuario_id: null, documentos: [DOC_POR_VENCER], alerta_documentos: "POR_VENCER",
};
const LUIS = { id: "r2", nombre: "Luis Gómez", tipo_documento: null, numero_documento: null, activo: true, sin_documento: true };
const MUNICIPIOS = [
  { codigo: "05045", nombre: "Apartadó", activo: true },
  { codigo: "05837", nombre: "Turbo", activo: true },
  { codigo: "05999", nombre: "Antiguo", activo: false },
];
const TARIFAS = [
  { id: "t1", repartidor_id: "r1", valor: "3500.00", vigente_desde: "2026-01-01", vigente_hasta: null, municipio_codigo: "05837" },
  { id: "t2", repartidor_id: "r1", valor: "3000.00", vigente_desde: "2025-01-01", vigente_hasta: "2025-12-31", municipio_codigo: null },
];

// Catálogos de la API (regla 8): los nombres salen de aquí, no de una lista del cliente.
const VINCULACIONES = [
  { codigo: "MIXTO", nombre: "Mixto", activo: true },
  { codigo: "NOMINA", nombre: "Nómina", activo: true },
  { codigo: "POR_ENTREGA", nombre: "Por entrega", activo: true },
];
const DOCUMENTOS = [
  { codigo: "ARL", nombre: "Afiliación a ARL", vence: true, activo: true },
  { codigo: "CONTRATO", nombre: "Contrato", vence: false, activo: true },
  { codigo: "LICENCIA", nombre: "Licencia de conducción", vence: true, activo: true },
  { codigo: "PILA", nombre: "Planilla PILA", vence: true, activo: true },
];
const CATALOGOS: Record<string, unknown> = {
  "/api/v1/catalogos/vinculaciones": VINCULACIONES,
  "/api/v1/catalogos/documentos-repartidor": DOCUMENTOS,
};

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/repartidores") return { data: [ANA, LUIS] };
    if (ruta === "/api/v1/catalogos/municipios") return { data: MUNICIPIOS };
    if (ruta === "/api/v1/repartidores/{repartidor_id}/tarifas") return { data: TARIFAS };
    if (ruta in CATALOGOS) return { data: CATALOGOS[ruta] };
    return { data: {} };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

function renderTarifas(consulta = "") {
  return renderConConsulta(
    <Routes>
      <Route path="/consola/repartidores/:id" element={<TarifasRepartidor />} />
    </Routes>,
    { ruta: "/consola/repartidores/r1" + consulta },
  );
}

describe("Lista de repartidores", () => {
  it("muestra nombre, documento, estado e insignia «sin documento»", async () => {
    renderConConsulta(<ListaRepartidores />);
    expect((await screen.findAllByText("Ana Pérez")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("CC 1001").length).toBeGreaterThan(0);
    expect(screen.getAllByText("sin documento").length).toBeGreaterThan(0);
  });

  it.each([
    ["/", "/consola/repartidores/r1"],
    ["/?cuenta=c1", "/consola/repartidores/r1?cuenta=c1"],
  ])("desde %s el enlace del nombre es %s (D-16)", async (ruta, href) => {
    renderConConsulta(<ListaRepartidores />, { ruta });
    await screen.findAllByText("Ana Pérez");
    for (const enlace of screen.getAllByRole("link", { name: "Ana Pérez" })) expect(enlace).toHaveAttribute("href", href);
  });

  it("crea un repartidor con tipo y número de documento", async () => {
    POST.mockResolvedValue({ data: { ...ANA, id: "r9", nombre: "Nuevo Rep" } });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getByRole("button", { name: "Nuevo repartidor" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Nuevo Rep");
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Tipo de documento" }));
    await userEvent.click(await screen.findByRole("option", { name: "Cédula de extranjería" }));
    await userEvent.type(within(dialogo).getByLabelText("Número de documento"), "777");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));

    expect(POST).toHaveBeenCalledWith("/api/v1/repartidores", {
      body: { nombre: "Nuevo Rep", activo: true, tipo_documento: "CE", numero_documento: "777", vinculacion: "POR_ENTREGA" },
    });
    expect(await screen.findByText("Repartidor creado.")).toBeInTheDocument();
  });

  it("editar manda solo los campos cambiados", async () => {
    PATCH.mockResolvedValue({ data: { ...ANA, nombre: "Ana María" } });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getAllByRole("button", { name: "Editar Ana Pérez" })[0]!);
    const dialogo = screen.getByRole("dialog");
    const nombre = within(dialogo).getByLabelText("Nombre");
    await userEvent.clear(nombre);
    await userEvent.type(nombre, "Ana María");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));

    expect(PATCH).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}", {
      params: { path: { repartidor_id: "r1" } },
      body: { nombre: "Ana María" },
    });
    expect(await screen.findByText("Repartidor actualizado.")).toBeInTheDocument();
  });

  it("un 409 de la API se muestra con su detalle y el formulario sigue abierto", async () => {
    POST.mockResolvedValue({
      error: { title: "REPARTIDOR_DUPLICADO", detail: "Ya existe un repartidor con ese documento" },
      response: { status: 409 },
    });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getByRole("button", { name: "Nuevo repartidor" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Otro");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(await within(dialogo).findByRole("alert")).toHaveTextContent("Ya existe un repartidor con ese documento");
  });

  it("sin conexión deshabilita las escrituras y lo explica", async () => {
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Ana Pérez");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nuevo repartidor" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Editar Ana Pérez" })) expect(b).toBeDisabled();
  });
});

describe("Vinculación y documentos", () => {
  beforeEach(() => {
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/repartidores") return { data: [BETO, CARLA] };
      if (ruta in CATALOGOS) return { data: CATALOGOS[ruta] };
      return { data: [] };
    });
  });

  it("cuenta los repartidores con alerta y muestra insignias, vinculación y acceso", async () => {
    renderConConsulta(<ListaRepartidores />);
    expect(await screen.findByText("2 repartidores con documentos vencidos o por vencer")).toBeInTheDocument();
    expect(screen.getAllByText("Vencido").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Vence el 20 dic 2026").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Nómina").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Con acceso a la app").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin acceso").length).toBeGreaterThan(0);
  });

  it("editar manda los documentos como lista y la vinculación cambiada", async () => {
    PATCH.mockResolvedValue({ data: BETO });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Beto Ríos");
    await userEvent.click(screen.getAllByRole("button", { name: "Editar Beto Ríos" })[0]!);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByLabelText("Número de Licencia de conducción")).toHaveValue("L-1");
    await userEvent.type(within(dialogo).getByLabelText("Número de Planilla PILA"), "P-5");
    await userEvent.type(within(dialogo).getByLabelText("Vencimiento de Planilla PILA"), "2027-01-31");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(PATCH).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}", {
      params: { path: { repartidor_id: "r3" } },
      body: {
        documentos: [
          { tipo: "LICENCIA", numero: "L-1", vence: "2026-11-01" },
          { tipo: "PILA", numero: "P-5", vence: "2027-01-31" },
        ],
      },
    });
  });

  it("toma vinculaciones y documentos de los catálogos de la API: nombres editables, sin inactivos ni vencimiento donde no aplica", async () => {
    CATALOGOS["/api/v1/catalogos/vinculaciones"] = [
      { codigo: "MIXTO", nombre: "Mixto", activo: false },
      { codigo: "NOMINA", nombre: "Nómina directa", activo: true },
      { codigo: "POR_ENTREGA", nombre: "Por entrega", activo: true },
    ];
    try {
      renderConConsulta(<ListaRepartidores />);
      expect((await screen.findAllByText("Nómina directa")).length).toBeGreaterThan(0);
      await userEvent.click(screen.getAllByRole("button", { name: "Editar Carla Mesa" })[0]!);
      const dialogo = screen.getByRole("dialog");
      expect(within(dialogo).getByLabelText("Número de Contrato")).toBeInTheDocument();
      expect(within(dialogo).queryByLabelText("Vencimiento de Contrato")).not.toBeInTheDocument();
      expect(within(dialogo).getByLabelText("Vencimiento de Afiliación a ARL")).toBeInTheDocument();
      await userEvent.click(within(dialogo).getByRole("combobox", { name: "Vinculación" }));
      expect(screen.getByRole("option", { name: "Nómina directa" })).toBeInTheDocument();
      expect(screen.queryByRole("option", { name: "Mixto" })).not.toBeInTheDocument();
    } finally {
      CATALOGOS["/api/v1/catalogos/vinculaciones"] = VINCULACIONES;
    }
  });

  it("sin catálogos no deja guardar (la lista de documentos saldría vacía) y avisa", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/repartidores" ? { data: [BETO, CARLA] } : { error: { title: "X" }, response: { status: 500 } },
    );
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Beto Ríos");
    await userEvent.click(screen.getAllByRole("button", { name: "Editar Beto Ríos" })[0]!);
    const dialogo = screen.getByRole("dialog");
    expect(await within(dialogo).findByText(/No pudimos cargar las vinculaciones y los documentos/)).toBeInTheDocument();
    expect(within(dialogo).getByRole("button", { name: "Guardar" })).toBeDisabled();
  });

  it("un 422 de documento se muestra en el diálogo", async () => {
    PATCH.mockResolvedValue({
      error: { title: "VENCIMIENTO_REQUERIDO", detail: "Este tipo de documento exige fecha de vencimiento" },
      response: { status: 422 },
    });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Carla Mesa");
    await userEvent.click(screen.getAllByRole("button", { name: "Editar Carla Mesa" })[0]!);
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Número de Contrato"), "C-1");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(await within(dialogo).findByRole("alert")).toHaveTextContent("exige fecha de vencimiento");
  });
});

describe("Categoría de la licencia y municipios (D-16, D-10)", () => {
  const CATEGORIAS = { tipos: [], categorias: [{ codigo: "A2", nombre: "A2 · Motos" }, { codigo: "B1", nombre: "B1 · Carros" }] };
  const AVISO = "Falta la categoría de la licencia: sin ella no se le puede asignar vehículo";
  const DORA = {
    ...CARLA,
    id: "r5",
    nombre: "Dora Vélez",
    documentos: [{ tipo: "LICENCIA", numero: "L-7", vence: "2027-05-01", categoria: "A2", estado: "VIGENTE" }],
    alerta_documentos: "VIGENTE",
    municipios: ["05045"],
  };

  beforeEach(() => {
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/repartidores") return { data: [BETO, DORA] };
      if (ruta === "/api/v1/catalogos/municipios") return { data: MUNICIPIOS };
      if (ruta === "/api/v1/vehiculos/catalogos") return { data: CATEGORIAS };
      if (ruta in CATALOGOS) return { data: CATALOGOS[ruta] };
      return { data: [] };
    });
  });

  async function editar(nombre: string) {
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText(nombre);
    await userEvent.click(screen.getAllByRole("button", { name: "Editar " + nombre })[0]!);
    return screen.getByRole("dialog");
  }

  it("la licencia tiene «Categoría» con las opciones de la API y se manda en documentos; otros documentos no", async () => {
    PATCH.mockResolvedValue({ data: BETO });
    const dialogo = await editar("Beto Ríos");
    expect(within(dialogo).getAllByRole("combobox", { name: /Categoría/ })).toHaveLength(1);
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Categoría de la licencia" }));
    expect(screen.getByRole("option", { name: "A2 · Motos" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("option", { name: "B1 · Carros" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(PATCH).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}", {
      params: { path: { repartidor_id: "r3" } },
      body: { documentos: [{ tipo: "LICENCIA", numero: "L-1", vence: "2026-11-01", categoria: "B1" }] },
    });
  });

  it("una licencia sin categoría muestra el aviso (Pitfall 10); con categoría no", async () => {
    const dialogo = await editar("Beto Ríos");
    expect(within(dialogo).getByText(AVISO)).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Categoría de la licencia" }));
    await userEvent.click(screen.getByRole("option", { name: "A2 · Motos" }));
    expect(within(dialogo).queryByText(AVISO)).not.toBeInTheDocument();
  });

  it("si las categorías no cargan, lo avisa junto a la licencia (IN-07)", async () => {
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === "/api/v1/vehiculos/catalogos"
        ? { error: { title: "ERROR" }, response: new Response(null, { status: 500 }) }
        : base(ruta, ...resto),
    );
    const dialogo = await editar("Beto Ríos");
    expect(
      await within(dialogo).findByText("No pudimos cargar las categorías de la licencia. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
  });

  it("el multiselector «Municipios» manda los códigos elegidos", async () => {
    PATCH.mockResolvedValue({ data: DORA });
    const dialogo = await editar("Dora Vélez");
    const grupo = within(dialogo).getByRole("group", { name: "Municipios" });
    expect(within(grupo).getByRole("checkbox", { name: "Apartadó" })).toBeChecked();
    expect(within(grupo).queryByRole("checkbox", { name: "Antiguo" })).not.toBeInTheDocument();
    await userEvent.type(within(grupo).getByLabelText("Buscar municipio"), "tur");
    expect(within(grupo).queryByRole("checkbox", { name: "Apartadó" })).not.toBeInTheDocument();
    await userEvent.click(within(grupo).getByRole("checkbox", { name: "Turbo" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(PATCH).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}", {
      params: { path: { repartidor_id: "r5" } },
      body: { municipios: ["05045", "05837"] },
    });
  });

  it("editar sin tocar categoría ni municipios no los manda", async () => {
    PATCH.mockResolvedValue({ data: DORA });
    const dialogo = await editar("Dora Vélez");
    expect(within(dialogo).queryByText(AVISO)).not.toBeInTheDocument();
    const nombre = within(dialogo).getByLabelText("Nombre");
    await userEvent.clear(nombre);
    await userEvent.type(nombre, "Dora V.");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(PATCH).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}", {
      params: { path: { repartidor_id: "r5" } },
      body: { nombre: "Dora V." },
    });
  });

  it("al crear, los municipios elegidos van en el alta", async () => {
    POST.mockResolvedValue({ data: DORA });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Dora Vélez");
    await userEvent.click(screen.getByRole("button", { name: "Nuevo repartidor" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Eva Ruiz");
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Turbo" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(POST).toHaveBeenCalledWith("/api/v1/repartidores", {
      body: { nombre: "Eva Ruiz", activo: true, vinculacion: "POR_ENTREGA", municipios: ["05837"] },
    });
  });
});

describe("Tarifas de un repartidor", () => {
  it("lista valor en pesos, vigencia y municipio por nombre o «Todos»", async () => {
    renderTarifas();
    expect(await screen.findByRole("heading", { name: "Tarifas de Ana Pérez" })).toBeInTheDocument();
    expect(screen.getAllByText("$ 3.500").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Turbo").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Todos").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin fin").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2025-12-31").length).toBeGreaterThan(0);
  });

  it.each([
    ["", "/consola/repartidores"],
    ["?cuenta=c1", "/consola/repartidores?cuenta=c1"],
  ])("con «%s», «Volver a los repartidores» apunta a %s (D-16)", async (consulta, href) => {
    renderTarifas(consulta);
    await screen.findAllByText("$ 3.500");
    expect(screen.getByRole("link", { name: "Volver a los repartidores" })).toHaveAttribute("href", href);
  });

  it("nueva tarifa manda el valor como texto con 2 decimales y el municipio del catálogo", async () => {
    POST.mockResolvedValue({ data: TARIFAS[0] });
    renderTarifas();
    await screen.findAllByText("$ 3.500");
    await userEvent.click(screen.getByRole("button", { name: "Nueva tarifa" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Valor por entrega (COP)"), "4000");
    await userEvent.type(within(dialogo).getByLabelText("Vigente desde"), "2026-06-01");
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Municipio" }));
    expect(screen.queryByRole("option", { name: "Antiguo" })).toBeNull();
    await userEvent.click(await screen.findByRole("option", { name: "Apartadó" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar tarifa" }));

    expect(POST).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}/tarifas", {
      params: { path: { repartidor_id: "r1" } },
      body: {
        valor: "4000.00",
        vigente_desde: "2026-06-01",
        vigente_hasta: null,
        municipio_codigo: "05045",
        motivo: undefined,
        corregir: false,
      },
    });
    expect(await screen.findByText("Tarifa creada. Los cargos se generan en unos segundos.")).toBeInTheDocument();
  });

  it("un 409 de la API (vigencias) se muestra tal cual, sin validación en la web", async () => {
    POST.mockResolvedValue({
      error: { title: "TARIFA_SOLAPADA", detail: "Detalle de la API sobre la vigencia" },
      response: { status: 409 },
    });
    renderTarifas();
    await screen.findAllByText("$ 3.500");
    await userEvent.click(screen.getByRole("button", { name: "Nueva tarifa" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Valor por entrega (COP)"), "4000,5");
    await userEvent.type(within(dialogo).getByLabelText("Vigente desde"), "2026-01-01");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar tarifa" }));
    expect(await within(dialogo).findByRole("alert")).toHaveTextContent("Detalle de la API sobre la vigencia");
    expect(POST.mock.calls[0]![1].body.valor).toBe("4000.50");
  });

  it("corregir exige motivo de 10 caracteres y manda corregir=true con el motivo", async () => {
    PATCH.mockResolvedValue({ data: { ...TARIFAS[0], valor: "3800.00" } });
    renderTarifas();
    await screen.findAllByText("$ 3.500");
    await userEvent.click(screen.getAllByRole("button", { name: "Corregir tarifa" })[0]!);
    const dialogo = screen.getByRole("dialog");
    const valor = within(dialogo).getByLabelText("Valor por entrega (COP)");
    await userEvent.clear(valor);
    await userEvent.type(valor, "3800");
    const guardar = within(dialogo).getByRole("button", { name: "Corregir tarifa" });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "123456789");
    expect(guardar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "0");
    expect(guardar).toBeEnabled();
    await userEvent.click(guardar);

    expect(PATCH).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}/tarifas/{tarifa_id}", {
      params: { path: { repartidor_id: "r1", tarifa_id: "t1" } },
      body: { valor: "3800.00", vigente_hasta: undefined, corregir: true, motivo: "1234567890" },
    });
    expect(await screen.findByText("Tarifa corregida. Los cargos se regeneran en unos segundos.")).toBeInTheDocument();
  });

  it("sin conexión deshabilita las escrituras y lo explica", async () => {
    renderTarifas();
    await screen.findAllByText("$ 3.500");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Nueva tarifa" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Corregir tarifa" })) expect(b).toBeDisabled();
  });
});

describe("Teléfono del repartidor (D-02)", () => {
  const COORDINADOR = ["repartidores.telefono_ver", "repartidores.telefono_revocar"];
  const TELEFONO_ANA = {
    id: "d1",
    repartidor_id: "r1",
    modelo: "Moto G",
    sistema: "Android 14",
    navegador: "Chrome",
    instalada: true,
    almacenamiento_persistente: true,
    registrado_en: "2026-12-12T15:00:00Z",
    ultima_sincronizacion_en: "2026-12-16T12:42:00Z",
  };

  function preparar(permisos: string[], telefonos: () => Promise<unknown> = async () => ({ data: [TELEFONO_ANA] })) {
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/repartidores") return { data: [ANA, LUIS] };
      if (ruta === "/api/v1/yo") return { data: { usuario: "coord", permisos } };
      if (ruta === "/api/v1/dispositivos/telefonos") return telefonos();
      if (ruta in CATALOGOS) return { data: CATALOGOS[ruta] };
      return { data: [] };
    });
  }

  it("muestra el teléfono activo de cada repartidor en hora de Bogotá o «Sin teléfono»", async () => {
    preparar(COORDINADOR);
    renderConConsulta(<ListaRepartidores />);
    expect((await screen.findAllByText("Moto G · Instalada")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("desde 12 dic 2026").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Última sincronización 16 dic 2026, 07:42").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin teléfono").length).toBeGreaterThan(0);
    for (const b of screen.getAllByRole("button", { name: "Revocar teléfono de Ana Pérez" })) expect(b).toBeEnabled();
    for (const b of screen.getAllByRole("button", { name: "Revocar teléfono de Luis Gómez" })) expect(b).toBeDisabled();
  });

  it("sin conexión «Revocar teléfono» queda deshabilitado", async () => {
    preparar(COORDINADOR);
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Moto G · Instalada");
    act(() => onlineManager.setOnline(false));
    await screen.findByText("Las acciones no están disponibles sin conexión.");
    for (const b of screen.getAllByRole("button", { name: "Revocar teléfono de Ana Pérez" })) expect(b).toBeDisabled();
  });

  it("bodega no ve la columna ni el botón y no consulta los teléfonos", async () => {
    preparar(["hojas_ruta.asignar"]);
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Ana Pérez");
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: /Revocar teléfono/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Sin teléfono")).not.toBeInTheDocument();
    expect(GET.mock.calls.some((c) => c[0] === "/api/v1/dispositivos/telefonos")).toBe(false);
  });

  it("solo con permiso de ver: muestra la columna pero no el botón", async () => {
    preparar(["repartidores.telefono_ver"]);
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Moto G · Instalada");
    expect(screen.queryByRole("button", { name: /Revocar teléfono/ })).not.toBeInTheDocument();
  });

  it("mientras carga muestra un esqueleto y si falla lo dice sin romper la lista", async () => {
    let fallar: (v: unknown) => void = () => {};
    preparar(COORDINADOR, () => new Promise((resolver) => (fallar = resolver)));
    const { container } = renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Ana Pérez");
    await waitFor(() => expect(container.querySelector("[data-esqueleto]")).not.toBeNull());
    act(() => fallar({ error: { title: "ERROR", detail: "falló" }, response: { status: 500 } }));
    expect((await screen.findAllByText("No se pudo cargar el teléfono")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Ana Pérez").length).toBeGreaterThan(0);
  });

  it("revocar con motivo cierra el diálogo y avisa «Teléfono revocado»", async () => {
    preparar(COORDINADOR);
    POST.mockResolvedValue({ data: { id: "d1", revocado_en: "2026-12-16T13:00:00Z" } });
    renderConConsulta(<ListaRepartidores />);
    await screen.findAllByText("Moto G · Instalada");
    await userEvent.click(screen.getAllByRole("button", { name: "Revocar teléfono de Ana Pérez" })[0]!);
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Cambio de equipo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Revocar" }));

    expect(POST).toHaveBeenCalledWith("/api/v1/repartidores/{repartidor_id}/telefono/revocar", {
      params: { path: { repartidor_id: "r1" }, header: { "Idempotency-Key": expect.any(String) } },
      body: { motivo: "Cambio de equipo" },
    });
    expect(await screen.findByText("Teléfono revocado")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
