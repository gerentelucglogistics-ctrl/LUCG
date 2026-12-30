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

  it("las zonas que la API ofrece se nombran con su municipio y viajan con su id", async () => {
    panel = PANEL_SIN_TARIFAS;
    POST.mockImplementation(async () => ({ data: { id: "t9" } }));
    const zona = { municipio_codigo: "05837", municipio: "Turbo", zona_id: "z1", zona: "Centro" };
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, opciones: never) =>
      ruta === "/api/v1/tarifas/destinos" ? { data: [zona] } : base(ruta, opciones),
    );
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-01");
    await userEvent.type(deArriba("Precio base por envío ($)"), "8000");
    await agregar();
    await elegirDestino(screen.getByRole("combobox", { name: "Destino" }), "Turbo · Centro");
    await revisar();
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Guardar tarifa" }));
    await screen.findByText(/en \/consola\/tarifas\/t9/);
    expect((POST.mock.calls[0]![1] as { body: { excepciones: unknown[] } }).body.excepciones).toEqual([
      expect.objectContaining({ municipio_codigo: "05837", zona_id: "z1", base: 8000 }),
    ]);
  });

  it("un nombre largo de cuenta parte línea en el título y el motivo es un área de varias líneas", async () => {
    tarifas.t1 = { ...DETALLE, cuenta_nombre: "Comercializadora".repeat(8) };
    montar("/consola/tarifas/t1/corregir");
    expect(await titulo(`Corregir tarifa de ${"Comercializadora".repeat(8)}`)).toHaveClass("wrap-anywhere");
    expect(screen.getByRole("textbox", { name: "Motivo" }).tagName).toBe("TEXTAREA");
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

// --- Revisión y guardado -------------------------------------------------------------------------------------

const EFECTO = {
  envios: 42,
  total_antes: 1_260_000,
  total_despues: 126_000,
  congelados: 0,
  cambios: [{ municipio: null, zona: null, tipo: "CAMBIADO", valores: [{ campo: "BASE", antes: 8000, despues: 3000 }] }],
  huella: "a".repeat(64),
};
const MOTIVO = "Quedó mal digitado el precio";
const EFECTO_RUTA = "/api/v1/tarifas/{tarifa_id}/correccion/efecto";
const CORRECCION_RUTA = "/api/v1/tarifas/{tarifa_id}/correccion";

type Envio = { params: { header?: { "Idempotency-Key": string } }; body: Record<string, unknown> };
const enviados = (mock: typeof POST, ruta: string) =>
  mock.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1] as Envio);
const claveDe = (e: Envio) => e.params.header!["Idempotency-Key"];
const falloApi = (title: string, status: number, extra?: Record<string, unknown>) => ({
  error: { title, detail: "Mensaje de la API", extra },
  response: { status },
});
const dialogo = () => screen.getByRole("dialog");
const enDialogo = (name: string) => within(dialogo()).getByRole("button", { name });

async function fecha(valor: string) {
  await userEvent.type(screen.getByLabelText("Vigente desde"), valor);
}
async function cambiar(nombre: string | RegExp, valor: string) {
  const control = nombre === "Precio base por envío ($)" ? deArriba(nombre) : campo(nombre);
  await userEvent.clear(control);
  await userEvent.type(control, valor);
}

/** Abre el formulario de corrección, cambia el precio base y pide el efecto. */
async function prepararCorreccion() {
  montar("/consola/tarifas/t1/corregir");
  await titulo("Corregir tarifa de Tienda La Esquina");
  await cambiar("Precio base por envío ($)", "3000");
  await userEvent.type(screen.getByRole("textbox", { name: "Motivo" }), MOTIVO);
}
const revisarCorreccion = () => userEvent.click(boton("Revisar corrección"));

describe("formulario de tarifa: guardar", () => {
  beforeEach(() => {
    POST.mockImplementation(async (ruta: string) => ({ data: ruta === EFECTO_RUTA ? EFECTO : { id: "t9" } }));
    PATCH.mockImplementation(async () => ({ data: { id: "t2" } }));
  });

  it("la primera: los opcionales vacíos viajan como «No se cobra» y abre el detalle con el aviso", async () => {
    panel = PANEL_SIN_TARIFAS;
    montar("/consola/cuentas/c1/tarifas/nueva?cuenta=c9");
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-01");
    await userEvent.type(deArriba("Precio base por envío ($)"), "8.000");
    await revisar();
    expect(screen.getByRole("dialog", { name: "Guardar tarifa" })).toHaveTextContent("Devolución: No se cobra");
    await userEvent.click(enDialogo("Guardar tarifa"));
    expect(
      await screen.findByText("en /consola/tarifas/t9?cuenta=c9 Tarifa guardada. Rige desde el 1 ene 2027."),
    ).toBeInTheDocument();
    const [envio] = enviados(POST, "/api/v1/cuentas/{cuenta_id}/tarifas");
    expect(envio!.params).toMatchObject({ path: { cuenta_id: "c1" } });
    expect(claveDe(envio!)).toBeTruthy();
    expect(envio!.body).toEqual({
      vigente_desde: "2027-01-01",
      valores: { base: 8000, kilos_incluidos: null, kilo_adicional: 0, bulto_adicional: 0, devolucion: null },
      excepciones: [],
    });
  });

  it("la siguiente lista solo lo que cambia, también las excepciones", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-02");
    await cambiar("Precio base por envío ($)", "8500");
    await userEvent.click(boton("Quitar excepción de Turbo"));
    await revisar();
    const caja = screen.getByRole("dialog", { name: "Programar tarifa" });
    expect(caja).toHaveTextContent("La tarifa vigente se cierra el 1 ene 2027 y la nueva rige desde el 2 ene 2027.");
    expect(caja).toHaveTextContent("Todos los destinos · Precio base: de $ 8.000 → a $ 8.500");
    expect(caja).toHaveTextContent("Turbo: sin excepción");
    expect(caja).not.toHaveTextContent("Devolución");
    await userEvent.click(enDialogo("Volver"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(deArriba("Precio base por envío ($)")).toHaveValue("8.500");
    await waitFor(() => expect(boton("Revisar tarifa")).toHaveFocus());
    expect(POST).not.toHaveBeenCalled();
  });

  it("una excepción nueva viaja con su municipio y la revisión la nombra", async () => {
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-02");
    await agregar();
    await elegirDestino(screen.getAllByRole("combobox", { name: "Destino" })[1]!, "Apartadó");
    await revisar();
    expect(dialogo()).toHaveTextContent("Apartadó: excepción nueva");
    await userEvent.click(enDialogo("Programar tarifa"));
    await screen.findByText(/en \/consola\/tarifas\/t9/);
    const [envio] = enviados(POST, "/api/v1/cuentas/{cuenta_id}/tarifas");
    expect(envio!.body.excepciones).toEqual([
      expect.objectContaining({ municipio_codigo: "05837", zona_id: null, base: 9000 }),
      { municipio_codigo: "05045", zona_id: null, ...VALORES },
    ]);
  });

  it("con una programada dice cuál se cierra", async () => {
    panel = {
      ...PANEL,
      fecha_minima: { fecha: "2027-02-02", razon: "CON_PROGRAMADA" },
      historial: [resumen("t2", "2027-02-01", "PROGRAMADA"), ...PANEL.historial],
    };
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-03-01");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    expect(dialogo()).toHaveTextContent(
      "La tarifa programada desde el 1 feb 2027 se cierra el 28 feb 2027 y la nueva rige desde el 1 mar 2027.",
    );
  });

  it("la general se guarda en su ruta y dice a cuántas cuentas aplica", async () => {
    montar("/consola/tarifas/general/nueva");
    await titulo("Nueva tarifa general");
    await fecha("2027-01-02");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    expect(await within(dialogo()).findByText("Aplica a 3 cuentas sin tarifa propia.")).toBeInTheDocument();
    await userEvent.click(enDialogo("Programar tarifa"));
    await screen.findByText(/en \/consola\/tarifas\/t9/);
    expect(enviados(POST, "/api/v1/tarifas/general")).toHaveLength(1);
    expect(enviados(POST, "/api/v1/cuentas/{cuenta_id}/tarifas")).toHaveLength(0);
  });

  it.each([
    ["/consola/cuentas/c1/tarifas/nueva", "Nueva tarifa de Tienda La Esquina", "Revisar tarifa"],
    ["/consola/tarifas/t2/editar", "Editar tarifa programada de Tienda La Esquina", "Revisar tarifa"],
    ["/consola/tarifas/t1/corregir", "Corregir tarifa de Tienda La Esquina", "Revisar corrección"],
  ])("%s sin cambios lo dice y no abre el diálogo", async (ruta, h1, accion) => {
    montar(ruta);
    await titulo(h1);
    if (ruta.endsWith("nueva")) await fecha("2027-01-02");
    if (ruta.endsWith("corregir")) await userEvent.type(screen.getByRole("textbox", { name: "Motivo" }), MOTIVO);
    await userEvent.click(boton(accion));
    expect(screen.getByText("No cambiaste ningún valor.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    await userEvent.type(deArriba("Precio base por envío ($)"), "1");
    expect(screen.queryByText("No cambiaste ningún valor.")).not.toBeInTheDocument();
  });

  it("mover solo la fecha de una programada es un cambio y lleva la revisión que se vio", async () => {
    montar("/consola/tarifas/t2/editar");
    await titulo("Editar tarifa programada de Tienda La Esquina");
    await userEvent.clear(screen.getByLabelText("Vigente desde"));
    await fecha("2027-02-05");
    await revisar();
    const caja = screen.getByRole("dialog", { name: "Guardar cambios" });
    expect(caja).toHaveTextContent("Vigente desde: de 1 feb 2027 → a 5 feb 2027");
    expect(caja).toHaveTextContent("La tarifa anterior se cierra el 4 feb 2027.");
    await userEvent.click(enDialogo("Guardar cambios"));
    expect(
      await screen.findByText("en /consola/tarifas/t2 Tarifa guardada. Rige desde el 5 feb 2027."),
    ).toBeInTheDocument();
    const [envio] = enviados(PATCH, "/api/v1/tarifas/{tarifa_id}");
    expect(envio!.body).toMatchObject({ vigente_desde: "2027-02-05", revision_vista: 3, valores: VALORES });
  });

  it("si la tarifa cambia mientras se edita, se guarda con lo que se cargó y se pide recargar", async () => {
    PATCH.mockImplementation(async () => {
      tarifas.t2 = { ...PROGRAMADA, revision_actual: 4, valores: { ...VALORES, base: 7000 } };
      return falloApi("TARIFA_CAMBIO", 409);
    });
    montar("/consola/tarifas/t2/editar");
    await titulo("Editar tarifa programada de Tienda La Esquina");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    await userEvent.click(enDialogo("Guardar cambios"));
    expect(
      await within(dialogo()).findByText("Otra persona cambió esta tarifa. Recarga la página y revisa los valores."),
    ).toBeInTheDocument();
    await userEvent.click(enDialogo("Guardar cambios"));
    await waitFor(() => expect(PATCH).toHaveBeenCalledTimes(2));
    expect(enviados(PATCH, "/api/v1/tarifas/{tarifa_id}").map((e) => e.body.revision_vista)).toEqual([3, 3]);
    expect(screen.getByDisplayValue("8.500")).toBeInTheDocument();
  });

  it("un fallo de red conserva lo escrito y reintentar usa la misma clave, aunque la tarifa haya quedado", async () => {
    POST.mockImplementationOnce(async () => {
      // La API la guardó, pero la respuesta no llegó: el panel ya la trae al refrescar.
      panel = {
        ...PANEL,
        fecha_minima: { fecha: "2027-01-03", razon: "CON_PROGRAMADA" },
        historial: [resumen("t9", "2027-01-02", "PROGRAMADA"), ...PANEL.historial],
      };
      throw new TypeError("Failed to fetch");
    });
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-02");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    await userEvent.click(enDialogo("Programar tarifa"));
    expect(
      await within(dialogo()).findByText("No pudimos guardar la tarifa. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    // El diálogo sigue diciendo lo que se revisó.
    expect(dialogo()).toHaveTextContent("La tarifa vigente se cierra el 1 ene 2027");
    expect(screen.getByDisplayValue("8.500")).toBeInTheDocument();
    await userEvent.click(enDialogo("Programar tarifa"));
    await screen.findByText(/en \/consola\/tarifas\/t9/);
    const envios = enviados(POST, "/api/v1/cuentas/{cuenta_id}/tarifas");
    expect(envios).toHaveLength(2);
    expect(claveDe(envios[1]!)).toBe(claveDe(envios[0]!));
    expect(envios[1]!.body).toEqual(envios[0]!.body);
  });

  it.each([
    ["otra tarifa", () => PANEL, "Programar tarifa"],
    ["la primera tarifa", () => PANEL_SIN_TARIFAS, "Guardar tarifa"],
  ])("si alguien programa una mientras se escribe %s, no compara con la anterior: pide recargar", async (_, antes, guardar) => {
    panel = antes();
    POST.mockImplementationOnce(async () => {
      panel = {
        ...PANEL,
        fecha_minima: { fecha: "2027-02-02", razon: "CON_PROGRAMADA" },
        historial: [resumen("t2", "2027-02-01", "PROGRAMADA"), ...PANEL.historial],
      };
      return falloApi("TARIFA_RETROACTIVA", 422, { campo: "vigente_desde", fecha_minima: "2027-02-02" });
    });
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-02-01");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    await userEvent.click(enDialogo(guardar));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await userEvent.clear(screen.getByLabelText("Vigente desde"));
    await fecha("2027-03-01");
    await revisar();
    expect(
      screen.getByText("Las tarifas cambiaron mientras escribías. Recarga la página y revisa los valores."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByDisplayValue("8.500")).toBeInTheDocument();
    expect(POST).toHaveBeenCalledOnce();
  });

  it("si alguien edita solo el kilo de la programada que se copió, también pide recargar", async () => {
    panel = {
      ...PANEL,
      fecha_minima: { fecha: "2027-02-02", razon: "CON_PROGRAMADA" },
      historial: [resumen("t2", "2027-02-01", "PROGRAMADA"), ...PANEL.historial],
    };
    POST.mockImplementationOnce(async () => {
      tarifas.t2 = { ...PROGRAMADA, revision_actual: 4, valores: { ...VALORES, kilo_adicional: 700 } };
      return falloApi("TARIFAS_OCUPADAS", 409);
    });
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-03-01");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    await userEvent.click(enDialogo("Programar tarifa"));
    await within(dialogo()).findByText(/Hay envíos registrándose/);
    await userEvent.click(enDialogo("Volver"));
    await revisar();
    expect(screen.getByText(/^Las tarifas cambiaron mientras escribías/)).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("una fecha anterior a la mínima cierra el diálogo y sale junto a la fecha", async () => {
    POST.mockImplementation(async () =>
      falloApi("TARIFA_RETROACTIVA", 422, { campo: "vigente_desde", fecha_minima: "2027-01-02", razon: "SIGUIENTE" }),
    );
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-01");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    await userEvent.click(enDialogo("Programar tarifa"));
    await waitFor(() => expect(screen.getByLabelText("Vigente desde")).toHaveFocus());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Vigente desde")).toHaveAccessibleDescription(
      /La tarifa no puede empezar antes del 2 ene 2027\./,
    );
  });

  it("un destino que la API ya no acepta se señala en las excepciones", async () => {
    POST.mockImplementation(async () => falloApi("TARIFA_DESTINO_INVALIDO", 422, { campo: "excepciones" }));
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-02");
    await cambiar("Precio base por envío ($)", "8500");
    await revisar();
    await userEvent.click(enDialogo("Programar tarifa"));
    const grupo = screen.getByRole("group", { name: "Excepciones por destino" });
    expect(
      await within(grupo).findByText("Una excepción tiene un municipio o una zona que no está en los catálogos."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("un valor que la API rechaza por campo se dice en español junto a él", async () => {
    POST.mockImplementation(async () => ({
      error: { title: "DATOS_INVALIDOS", detail: [{ loc: ["body", "excepciones", 0, "base"], msg: "Input should be…" }] },
      response: { status: 422 },
    }));
    montar();
    await titulo("Nueva tarifa de Tienda La Esquina");
    await fecha("2027-01-02");
    await cambiar("Precio base por envío ($) de Turbo", "9999999999");
    await revisar();
    await userEvent.click(enDialogo("Programar tarifa"));
    await waitFor(() => expect(campo("Precio base por envío ($) de Turbo")).toHaveFocus());
    expect(campo("Precio base por envío ($) de Turbo")).toHaveAccessibleDescription(
      "Escribe un valor en pesos, sin decimales.",
    );
  });
});

describe("formulario de tarifa: corregir", () => {
  beforeEach(() => {
    POST.mockImplementation(async (ruta: string) => ({ data: ruta === EFECTO_RUTA ? EFECTO : { id: "t1" } }));
  });

  it("pide el efecto, lo muestra y aplica con su huella y la revisión que se vio", async () => {
    await prepararCorreccion();
    await revisarCorreccion();
    const caja = await screen.findByRole("dialog", { name: "Corregir tarifa" });
    expect(caja).toHaveTextContent("Cambia el precio de 42 envíos.");
    expect(enviados(POST, CORRECCION_RUTA)).toHaveLength(0);
    const [efecto] = enviados(POST, EFECTO_RUTA);
    expect(efecto!.body).toEqual({
      valores: { ...VALORES, base: 3000 },
      excepciones: [expect.objectContaining({ municipio_codigo: "05837", base: 9000 })],
    });
    await userEvent.click(enDialogo("Corregir y recalcular"));
    expect(
      await screen.findByText("en /consola/tarifas/t1 Tarifa corregida. Cambió el precio de 42 envíos."),
    ).toBeInTheDocument();
    const [envio] = enviados(POST, CORRECCION_RUTA);
    expect(envio!.body).toMatchObject({ motivo: MOTIVO, huella: EFECTO.huella, revision_vista: 1 });
    expect(claveDe(envio!)).toBeTruthy();
  });

  it("mientras calcula, «Revisar corrección» queda ocupado y no se pide dos veces", async () => {
    let soltar!: (r: unknown) => void;
    POST.mockImplementation(() => new Promise((r) => (soltar = r)));
    await prepararCorreccion();
    await revisarCorreccion();
    expect(boton("Revisar corrección")).toBeDisabled();
    expect(boton("Revisar corrección")).toHaveAttribute("aria-busy", "true");
    expect(deArriba("Precio base por envío ($)")).toBeDisabled();
    await revisarCorreccion();
    expect(POST).toHaveBeenCalledOnce();
    await act(async () => soltar({ data: EFECTO }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  it("doble clic en «Corregir y recalcular» hace una sola petición", async () => {
    await prepararCorreccion();
    await revisarCorreccion();
    await screen.findByRole("dialog");
    POST.mockImplementation(() => new Promise(() => {}));
    await userEvent.dblClick(enDialogo("Corregir y recalcular"));
    expect(enDialogo("Corregir y recalcular")).toHaveAttribute("aria-busy", "true");
    expect(enviados(POST, CORRECCION_RUTA)).toHaveLength(1);
  });

  it("si el efecto cambió, no aplica solo: lo dice, pide el efecto de nuevo y muestra las cifras nuevas", async () => {
    await prepararCorreccion();
    await revisarCorreccion();
    await screen.findByRole("dialog");
    const nuevo = { ...EFECTO, envios: 43, huella: "b".repeat(64) };
    POST.mockImplementation(async (ruta: string) =>
      ruta === EFECTO_RUTA ? { data: nuevo } : falloApi("EFECTO_CAMBIO", 409),
    );
    await userEvent.click(enDialogo("Corregir y recalcular"));
    expect(await within(dialogo()).findByText("Cambia el precio de 43 envíos.")).toBeInTheDocument();
    expect(dialogo()).toHaveTextContent(
      "Los envíos cambiaron mientras revisabas y no se aplicó nada. Revisa las cifras nuevas.",
    );
    expect(enviados(POST, CORRECCION_RUTA)).toHaveLength(1);
    expect(enviados(POST, EFECTO_RUTA)).toHaveLength(2);
    await userEvent.click(enDialogo("Corregir y recalcular"));
    await waitFor(() => expect(enviados(POST, CORRECCION_RUTA)).toHaveLength(2));
    const [primera, segunda] = enviados(POST, CORRECCION_RUTA);
    expect(segunda!.body.huella).toBe(nuevo.huella);
    expect(claveDe(segunda!)).not.toBe(claveDe(primera!));
  });

  it.each([
    [
      "TARIFAS_OCUPADAS",
      "Hay envíos registrándose en este momento y no se cambió nada. Intenta de nuevo.",
      () => Promise.resolve(falloApi("TARIFAS_OCUPADAS", 409)),
    ],
    [
      "un fallo de red",
      "No sabemos si la corrección quedó guardada. Revisa la conexión e inténtalo de nuevo: no se aplica dos veces.",
      () => Promise.reject(new TypeError("Failed to fetch")),
    ],
    [
      "un 502",
      "No sabemos si la corrección quedó guardada. Revisa la conexión e inténtalo de nuevo: no se aplica dos veces.",
      () => Promise.resolve({ error: "Bad Gateway", response: { status: 502 } }),
    ],
    [
      "un rechazo sin texto propio",
      "No pudimos corregir la tarifa y ningún precio cambió. Revisa la conexión e inténtalo de nuevo.",
      () => Promise.resolve({ error: { title: "OTRO_CODIGO" }, response: { status: 422 } }),
    ],
  ])("%s: mensaje en el diálogo, lo escrito intacto y la misma clave al reintentar", async (_, texto, fallo) => {
    await prepararCorreccion();
    await revisarCorreccion();
    await screen.findByRole("dialog");
    POST.mockImplementation(fallo);
    await userEvent.click(enDialogo("Corregir y recalcular"));
    expect(await within(dialogo()).findByText(texto)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Motivo", hidden: true })).toHaveValue(MOTIVO);
    await userEvent.click(enDialogo("Corregir y recalcular"));
    await waitFor(() => expect(enviados(POST, CORRECCION_RUTA)).toHaveLength(2));
    const [primera, segunda] = enviados(POST, CORRECCION_RUTA);
    expect(claveDe(segunda!)).toBe(claveDe(primera!));
    expect(enviados(POST, EFECTO_RUTA)).toHaveLength(1);
  });

  it("si no se puede calcular, lo dice sobre los botones y no abre el diálogo", async () => {
    POST.mockImplementation(async () => Promise.reject(new TypeError("Failed to fetch")));
    await prepararCorreccion();
    await revisarCorreccion();
    expect(
      await screen.findByText(
        "No pudimos calcular qué envíos cambian. Revisa la conexión e inténtalo de nuevo.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(deArriba("Precio base por envío ($)")).toHaveValue("3.000");
  });
});
