import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { CorregirTarifa, EditarTarifa, NuevaTarifaCuenta, NuevaTarifaGeneral } from "./FormularioTarifa";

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

// Montos ficticios.
const VALORES = { base: 8000, kilos_incluidos: 5, kilo_adicional: 500, bulto_adicional: 2000, devolucion: 4000 };
const EN_TURBO = {
  municipio_codigo: "05837",
  municipio: "Turbo",
  zona_id: null,
  zona: null,
  base: 9000,
  kilos_incluidos: null,
  kilo_adicional: 0,
  bulto_adicional: 0,
  devolucion: null,
};
const DESTINOS = [
  { municipio_codigo: "05045", municipio: "Apartadó", zona_id: null, zona: null },
  { municipio_codigo: "05837", municipio: "Turbo", zona_id: null, zona: null },
];
const VIGENTE = {
  id: "t1",
  cuenta_id: "c1",
  servicio: "ULTIMA_MILLA",
  servicio_nombre: "Última milla",
  vigente_desde: "2027-01-01",
  vigente_hasta: null,
  estado: "VIGENTE",
  revision_actual: 1,
  valores: VALORES,
  excepciones: [EN_TURBO],
};
const resumen = (id: string, vigente_desde: string, estado: string) => ({
  id,
  vigente_desde,
  vigente_hasta: null,
  estado,
  base: 8000,
  excepciones: 1,
  corregida_en: null,
});
const PANEL = {
  situacion: "CON_TARIFA",
  envios_sin_tarifa: 0,
  cuentas_que_la_usan: null as number | null,
  fecha_minima: { fecha: "2027-01-02", razon: "SIGUIENTE" },
  vigente: VIGENTE,
  historial: [resumen("t1", "2027-01-01", "VIGENTE")],
};
const PANEL_SIN_TARIFAS = {
  ...PANEL,
  situacion: "ALIADO_SIN_TARIFA",
  fecha_minima: { fecha: "2027-01-01", razon: "PRIMERA" },
  vigente: null,
  historial: [],
};
const DETALLE = {
  ...VIGENTE,
  cuenta_nombre: "Tienda La Esquina",
  acciones_permitidas: ["CORREGIR"],
  fecha_minima: null as null | { fecha: string; razon: string },
  revisiones: [],
};
const PROGRAMADA = {
  ...DETALLE,
  id: "t2",
  estado: "PROGRAMADA",
  vigente_desde: "2027-02-01",
  revision_actual: 3,
  acciones_permitidas: ["EDITAR"],
  fecha_minima: { fecha: "2027-01-02", razon: "SIGUIENTE" },
};

let permisos: string[];
let panel: unknown;
let general: unknown;
let tarifas: Record<string, unknown>;

beforeEach(() => {
  permisos = ["tarifas.ver", "tarifas.editar"];
  panel = PANEL;
  general = { ...PANEL, cuentas_que_la_usan: 3 };
  tarifas = { t1: DETALLE, t2: PROGRAMADA };
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
  GET.mockImplementation(async (ruta: string, opciones?: { params: { path: { tarifa_id?: string } } }) => {
    if (ruta === "/api/v1/yo") return { data: { permisos } };
    if (ruta === "/api/v1/cuentas/{cuenta_id}") return { data: { id: "c1", nombre: "Tienda La Esquina" } };
    if (ruta === "/api/v1/cuentas/{cuenta_id}/tarifas") return { data: panel };
    if (ruta === "/api/v1/tarifas/general") return { data: general };
    if (ruta === "/api/v1/tarifas/destinos") return { data: DESTINOS };
    return { data: tarifas[opciones!.params.path.tarifa_id!] };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

function Destino() {
  const { pathname, search, state } = useLocation();
  return <p>{`en ${pathname}${search} ${(state as { aviso?: string } | null)?.aviso ?? ""}`}</p>;
}

const rutas = (
  <Routes>
    <Route path="/consola/cuentas/:id/tarifas/nueva" element={<NuevaTarifaCuenta />} />
    <Route path="/consola/tarifas/general/nueva" element={<NuevaTarifaGeneral />} />
    <Route path="/consola/tarifas/:id/editar" element={<EditarTarifa />} />
    <Route path="/consola/tarifas/:id/corregir" element={<CorregirTarifa />} />
    <Route path="*" element={<Destino />} />
  </Routes>
);
const montar = (ruta = "/consola/cuentas/c1/tarifas/nueva") => renderConConsulta(rutas, { ruta });

const titulo = (name: string) => screen.findByRole("heading", { level: 1, name });
const campo = (name: string | RegExp) => screen.getByRole("textbox", { name });
const todos = () => screen.getByRole("group", { name: "Todos los destinos" });
const deArriba = (name: string) => within(todos()).getByRole("textbox", { name });
const boton = (name: string) => screen.getByRole("button", { name });
const revisar = () => userEvent.click(boton("Revisar tarifa"));
const agregar = () => userEvent.click(boton("Agregar excepción"));
async function elegirDestino(selector: HTMLElement, opcion: string) {
  await userEvent.click(selector);
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

describe("formulario de tarifa: de dónde parte", () => {
  it("la primera empieza en blanco", async () => {
    panel = PANEL_SIN_TARIFAS;
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    expect(deArriba("Precio base por envío ($)")).toHaveValue("");
    expect(deArriba("Kilos incluidos en el precio base")).toHaveValue("");
    expect(screen.getByLabelText("Vigente desde")).toHaveValue("");
    expect(screen.getByText("Puede empezar hoy.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Quitar excepción de Turbo" })).not.toBeInTheDocument();
  });

  it("las siguientes copian la última, con miles, y dejan vacía la fecha", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    expect(deArriba("Precio base por envío ($)")).toHaveValue("8.000");
    expect(deArriba("Bulto adicional ($, opcional)")).toHaveValue("2.000");
    expect(deArriba("Kilo adicional ($, opcional)")).toHaveValue("500");
    expect(deArriba("Kilos incluidos en el precio base")).toHaveValue("5");
    expect(deArriba("Devolución ($, opcional)")).toHaveValue("4.000");
    expect(campo("Precio base por envío ($) de Turbo")).toHaveValue("9.000");
    expect(campo("Kilo adicional ($, opcional) de Turbo")).toHaveValue("");
    expect(screen.getByLabelText("Vigente desde")).toHaveValue("");
    expect(screen.getByText("Puede empezar desde mañana, 2 ene 2027.")).toBeInTheDocument();
  });

  it("con una programada, la última es la programada y se trae su detalle", async () => {
    panel = {
      ...PANEL,
      fecha_minima: { fecha: "2027-02-02", razon: "CON_PROGRAMADA" },
      historial: [resumen("t2", "2027-02-01", "PROGRAMADA"), ...PANEL.historial],
    };
    tarifas.t2 = { ...PROGRAMADA, valores: { ...VALORES, base: 8500 } };
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    expect(deArriba("Precio base por envío ($)")).toHaveValue("8.500");
    expect(
      screen.getByText("Ya hay una tarifa programada desde el 1 feb 2027. La nueva puede empezar desde el 2 feb 2027."),
    ).toBeInTheDocument();
  });

  it("la general va por su ruta y no pide ninguna cuenta", async () => {
    montar("/consola/tarifas/general/nueva");
    await titulo("Nueva tarifa general");
    expect(screen.getByRole("link", { name: "Volver a la tarifa general" })).toHaveAttribute(
      "href",
      "/consola/tarifas/general",
    );
    expect(GET.mock.calls.map((c) => c[0]).filter((r) => String(r).includes("cuentas"))).toEqual([]);
  });

  it("al editar una programada, parte de ella y la fecha mínima es la de su detalle", async () => {
    panel = { ...PANEL, fecha_minima: { fecha: "2027-02-02", razon: "CON_PROGRAMADA" } };
    montar("/consola/tarifas/t2/editar");
    await titulo("Editar tarifa programada de Tienda La Esquina");
    expect(screen.getByLabelText("Vigente desde")).toHaveValue("2027-02-01");
    expect(screen.getByText("Puede empezar desde mañana, 2 ene 2027.")).toBeInTheDocument();
    expect(screen.queryByText(/Ya hay una tarifa programada/)).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Motivo" })).not.toBeInTheDocument();
    expect(boton("Revisar tarifa")).toBeEnabled();
  });

  it("al corregir, la vigencia es texto y pide motivo", async () => {
    montar("/consola/tarifas/t1/corregir");
    await titulo("Corregir tarifa de Tienda La Esquina");
    expect(screen.queryByLabelText("Vigente desde")).not.toBeInTheDocument();
    expect(screen.getByText("Desde el 1 ene 2027")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Motivo" })).toBeInTheDocument();
    expect(screen.getByText("Escribe al menos 10 caracteres.")).toBeInTheDocument();
    expect(boton("Revisar corrección")).toBeEnabled();
  });

  it("sin `tarifas.editar` no hay formulario", async () => {
    permisos = ["tarifas.ver"];
    montar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it.each([
    ["/consola/tarifas/t1/editar", "Solo se edita una tarifa que aún no empieza."],
    ["/consola/tarifas/t2/corregir", "Una tarifa que aún no empieza se edita."],
  ])("%s, que la API no ofrece, no abre el formulario", async (ruta, texto) => {
    montar(ruta);
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("una tarifa que no existe lo dice", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/yo"
        ? { data: { permisos } }
        : { error: { title: "TARIFA_CUENTA_NO_ENCONTRADA" }, response: { status: 404 } },
    );
    montar("/consola/tarifas/zz/editar");
    expect(await screen.findByText("No encontramos esa tarifa.")).toBeInTheDocument();
  });

  it("«Cancelar» vuelve a donde estaba", async () => {
    montar("/consola/cuentas/c1/tarifas/nueva?cuenta=c9");
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.click(boton("Cancelar"));
    expect(screen.getByText(/en \/consola\/cuentas\/c1\?cuenta=c9&pestana=tarifas/)).toBeInTheDocument();
  });

  it("sin conexión el botón principal se deshabilita", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    act(() => onlineManager.setOnline(false));
    expect(boton("Revisar tarifa")).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});

describe("formulario de tarifa: faltas", () => {
  it("salen todas a la vez, cada una junto a su campo, y el foco va a la primera", async () => {
    panel = PANEL_SIN_TARIFAS;
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.type(deArriba("Kilo adicional ($, opcional)"), "500");
    await userEvent.type(deArriba("Devolución ($, opcional)"), "3,50");
    await revisar();
    expect(screen.getByLabelText("Vigente desde")).toHaveAccessibleDescription(/Elige la fecha\./);
    expect(deArriba("Precio base por envío ($)")).toHaveAccessibleDescription("Escribe el precio base.");
    expect(deArriba("Kilos incluidos en el precio base")).toHaveAccessibleDescription(
      /Escribe cuántos kilos incluye el precio base\./,
    );
    expect(deArriba("Devolución ($, opcional)")).toHaveAccessibleDescription(
      /Escribe un valor en pesos, sin decimales\./,
    );
    await waitFor(() => expect(screen.getByLabelText("Vigente desde")).toHaveFocus());
  });

  it("precio base en 0 y kilos sin kilo adicional", async () => {
    panel = PANEL_SIN_TARIFAS;
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-02");
    await userEvent.type(deArriba("Precio base por envío ($)"), "0");
    await userEvent.type(deArriba("Kilos incluidos en el precio base"), "5");
    await revisar();
    expect(deArriba("Precio base por envío ($)")).toHaveAccessibleDescription("Escribe un valor mayor que 0.");
    expect(deArriba("Kilo adicional ($, opcional)")).toHaveAccessibleDescription(
      /Escribe el valor del kilo adicional o deja vacíos los kilos\./,
    );
    await waitFor(() => expect(deArriba("Precio base por envío ($)")).toHaveFocus());
  });

  it("dentro de una excepción también, y el foco va allí", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-02");
    await userEvent.clear(campo("Precio base por envío ($) de Turbo"));
    await revisar();
    expect(campo("Precio base por envío ($) de Turbo")).toHaveAccessibleDescription("Escribe el precio base.");
    await waitFor(() => expect(campo("Precio base por envío ($) de Turbo")).toHaveFocus());
  });

  it("una excepción sin destino", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-02");
    await agregar();
    await revisar();
    const selector = screen.getAllByRole("combobox", { name: "Destino" })[1]!;
    expect(selector).toHaveAccessibleDescription("Elige el destino.");
    await waitFor(() => expect(selector).toHaveFocus());
  });

  it("al corregir, el motivo corto", async () => {
    montar("/consola/tarifas/t1/corregir");
    await titulo("Corregir tarifa de Tienda La Esquina");
    await userEvent.type(screen.getByRole("textbox", { name: "Motivo" }), "  mal   ");
    await userEvent.click(boton("Revisar corrección"));
    const motivo = screen.getByRole("textbox", { name: "Motivo" });
    expect(motivo).toHaveAccessibleDescription(/Escribe al menos 10 caracteres\./);
    expect(motivo).toHaveAttribute("aria-invalid", "true");
    await waitFor(() => expect(motivo).toHaveFocus());
  });

  it("escribir en un campo quita su falta, y al salir quedan los miles", async () => {
    panel = PANEL_SIN_TARIFAS;
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await revisar();
    await userEvent.type(deArriba("Precio base por envío ($)"), "30000");
    expect(deArriba("Precio base por envío ($)")).not.toHaveAttribute("aria-invalid");
    await userEvent.tab();
    expect(deArriba("Precio base por envío ($)")).toHaveValue("30.000");
  });
});

describe("formulario de tarifa: excepciones", () => {
  it("«Agregar excepción» copia los valores de arriba y enfoca «Destino»", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await agregar();
    expect(campo("Precio base por envío ($) de la excepción 2")).toHaveValue("8.000");
    expect(campo("Bulto adicional ($, opcional) de la excepción 2")).toHaveValue("2.000");
    expect(campo("Kilo adicional ($, opcional) de la excepción 2")).toHaveValue("500");
    expect(campo("Kilos incluidos en el precio base de la excepción 2")).toHaveValue("5");
    expect(campo("Devolución ($, opcional) de la excepción 2")).toHaveValue("4.000");
    const selector = screen.getAllByRole("combobox", { name: "Destino" })[1]!;
    expect(selector).toHaveTextContent("Elige el destino");
    await waitFor(() => expect(selector).toHaveFocus());
  });

  it("un destino ya usado no se ofrece en otra, y los nombres lo dicen", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await agregar();
    await userEvent.click(screen.getAllByRole("combobox", { name: "Destino" })[1]!);
    expect(screen.getByRole("option", { name: "Apartadó" })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: "Turbo" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("option", { name: "Apartadó" }));
    expect(screen.getByRole("group", { name: "Apartadó" })).toBeInTheDocument();
    expect(campo("Devolución ($, opcional) de Apartadó")).toBeInTheDocument();
    expect(boton("Quitar excepción de Apartadó")).toBeInTheDocument();
    // Ya están los dos destinos.
    expect(boton("Agregar excepción")).toBeDisabled();
  });

  it("quitar una enfoca «Agregar excepción» y libera su destino", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.click(boton("Quitar excepción de Turbo"));
    expect(screen.queryByRole("group", { name: "Turbo" })).not.toBeInTheDocument();
    await waitFor(() => expect(boton("Agregar excepción")).toHaveFocus());
    await agregar();
    await elegirDestino(screen.getByRole("combobox", { name: "Destino" }), "Turbo");
    expect(screen.getByRole("group", { name: "Turbo" })).toBeInTheDocument();
  });
});
