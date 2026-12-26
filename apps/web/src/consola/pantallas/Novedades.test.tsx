import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Novedades from "./Novedades";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

function novedad(extra: Record<string, unknown> = {}) {
  return {
    envio_id: "e1",
    guia: "LUCG-0001",
    cuenta_id: "c1",
    cuenta_nombre: "IMILE",
    fecha_limite: null,
    nivel: null,
    calculado_en: "2026-12-18T15:00:00Z",
    estado_envio: "CON_NOVEDAD",
    bultos: [{ bulto_id: "b1", codigo_mostrado: "LUCG-0001-1", posicion: "1 de 1", estado: "CON_NOVEDAD" }],
    causa: "AUSENTE",
    causa_nombre: "Destinatario ausente",
    intentos_usados: 1,
    intentos_maximo: 3,
    ventana_vence: "2026-12-19",
    reprogramar_hasta: "2026-12-21",
    agotado: false,
    fecha_acordada: null,
    repartidor_nombre: "Ana Ruiz",
    hoja_ruta_id: "h1",
    ultimo_intento_en: "2026-12-17T15:00:00Z",
    // La API calcula qué decisiones acepta el POST (WR-08): CON_NOVEDAD no agotado solo admite reprogramar.
    decisiones_permitidas: ["REPROGRAMAR"],
    por_devolver: false,
    acciones_devolucion: [],
    ...extra,
  };
}

const AGOTADA = novedad({
  envio_id: "e2",
  guia: "LUCG-0002",
  estado_envio: "DEVUELTO_BODEGA",
  bultos: [{ bulto_id: "b2", codigo_mostrado: "LUCG-0002-1", posicion: "1 de 1", estado: "DEVUELTO_BODEGA" }],
  causa: "RECHAZADO",
  causa_nombre: "Rechazado",
  intentos_usados: 3,
  agotado: true,
  decisiones_permitidas: ["INTENTO_EXTRA"],
});
const REPROGRAMADA = novedad({
  envio_id: "e3",
  guia: "LUCG-0003",
  estado_envio: "REPROGRAMADO",
  bultos: [{ bulto_id: "b3", codigo_mostrado: "LUCG-0003-1", posicion: "1 de 1", estado: "REPROGRAMADO" }],
  intentos_usados: 2,
  fecha_acordada: "2026-12-20",
  decisiones_permitidas: [], // sigue con el repartidor: toda decisión daría NO_REINTENTABLE
});
const DEVUELTA = novedad({
  envio_id: "e4",
  guia: "LUCG-0004",
  estado_envio: "DEVUELTO_BODEGA",
  bultos: [{ bulto_id: "b4", codigo_mostrado: "LUCG-0004-1", posicion: "1 de 1", estado: "DEVUELTO_BODEGA" }],
  decisiones_permitidas: ["REINTENTAR", "REPROGRAMAR"],
});
// Agotado y todavía con el repartidor: la API no ofrece nada (antes la consola ofrecía el intento extra).
const AGOTADA_EN_LA_CALLE = novedad({
  envio_id: "e5",
  guia: "LUCG-0005",
  intentos_usados: 3,
  agotado: true,
  decisiones_permitidas: [],
});

let permisos: string[] = [];
const PROPUESTA = { data: { envio_id: "e1", guia: "LUCG-0001", cuenta: "IMILE", total_bultos: 1, bultos_que_entran: [{}], bultos_que_no: [], motivo_derivado: { motivo: "Rechazado", motivo_crc: "Rehusado", texto: "Rechazado · CRC: Rehusado" }, motivos: [], lote: null } };

function responder(lista: () => unknown = () => ({ data: [novedad(), AGOTADA, REPROGRAMADA] })) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/novedades") return lista();
    if (ruta === "/api/v1/cuentas") return { data: [{ id: "c1", nombre: "IMILE" }, { id: "c2", nombre: "Tienda Uno" }] };
    if (ruta === "/api/v1/devoluciones/envios/{envio_id}/propuesta") return PROPUESTA;
    return { data: {} };
  });
}

const consultasPedidas = () => GET.mock.calls.filter((c) => c[0] === "/api/v1/novedades").map((c) => c[1].params.query);

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{l.pathname + l.search}</output>;
}

function abrir(ruta = "/consola/rutas/novedades") {
  return renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/rutas/novedades" element={<Novedades />} />
        <Route path="/consola/envios/:id" element={<p>Detalle del envío</p>} />
      </Routes>
      <Ubicacion />
    </>,
    { ruta },
  );
}

const fila = (tabla: HTMLElement, guia: string) => within(tabla).getByRole("link", { name: guia }).closest("tr")!;

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = [];
  act(() => onlineManager.setOnline(true));
});

afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Novedades (D-15)", () => {
  it("cada fila muestra guía con enlace, causa, «1 de 3», ventana, fecha acordada, repartidor y estado", async () => {
    responder();
    abrir("/consola/rutas/novedades?cuenta=imile");
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    const celdas = within(fila(tabla, "LUCG-0001")).getAllByRole("cell").map((c) => c.textContent);
    expect(celdas).toEqual([
      "LUCG-0001",
      "IMILE",
      "Destinatario ausente",
      "Sin plazo",
      "1 de 3",
      "Vence el 19 dic 2026",
      "—",
      "Ana Ruiz",
      "Novedad reportada",
    ]);
    expect(within(fila(tabla, "LUCG-0003")).getByText("20 dic 2026")).toBeInTheDocument();
    expect(within(tabla).getByRole("link", { name: "LUCG-0001" })).toHaveAttribute("href", "/consola/envios/e1?cuenta=imile");
  });

  it("la insignia «Intentos agotados» solo va en la fila agotada, con texto en ink", async () => {
    responder();
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    const insignia = within(fila(tabla, "LUCG-0002")).getByText("Intentos agotados");
    expect(insignia).toHaveClass("text-ink");
    expect(within(fila(tabla, "LUCG-0001")).queryByText("Intentos agotados")).not.toBeInTheDocument();
    expect(within(fila(tabla, "LUCG-0003")).queryByText("Intentos agotados")).not.toBeInTheDocument();
  });

  const elegir = async (selector: string, opcion: string) => {
    await userEvent.click(screen.getByRole("combobox", { name: selector }));
    await userEvent.click(await screen.findByRole("option", { name: opcion }));
  };

  it("«Intentos», «Solo sin decidir» y el estado actualizan la URL y la consulta; «Limpiar filtros» los quita", async () => {
    responder();
    abrir();
    await screen.findByRole("table", { name: "Novedades" });
    expect(consultasPedidas()).toEqual([{}]);

    await elegir("Intentos", "Agotados");
    await waitFor(() => expect(consultasPedidas()).toContainEqual({ agotados: true }));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/rutas/novedades?agotados=si");

    await elegir("Intentos", "Con intentos");
    await waitFor(() => expect(consultasPedidas()).toContainEqual({ agotados: false }));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("agotados=no");

    await userEvent.click(screen.getByRole("checkbox", { name: "Solo sin decidir" }));
    await waitFor(() => expect(consultasPedidas()).toContainEqual({ agotados: false, decision: "pendiente" }));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("decision=pendiente");

    await elegir("Estado", "Devuelto a bodega");
    await waitFor(() =>
      expect(consultasPedidas()).toContainEqual({ estado: "DEVUELTO_BODEGA", agotados: false, decision: "pendiente" }),
    );

    await elegir("Intentos", "Todos");
    await waitFor(() => expect(consultasPedidas()).toContainEqual({ estado: "DEVUELTO_BODEGA", decision: "pendiente" }));

    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent(/\/consola\/rutas\/novedades$/);
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
  });

  it.each([
    ["decision=pendiente&agotados=no", { agotados: false, decision: "pendiente" }],
    ["agotados=si", { agotados: true }],
    ["cuenta_id=c2", { cuenta_id: "c2" }],
    ["decision=otra&agotados=quizas", {}],
  ])("al abrir con `?%s` la consulta lleva ese filtro", async (query, pedido) => {
    responder();
    abrir(`/consola/rutas/novedades?${query}`);
    await screen.findByRole("table", { name: "Novedades" });
    expect(consultasPedidas()).toEqual([pedido]);
  });

  it("el filtro «Cuenta» es propio: no usa la cuenta de trabajo y viaja como `cuenta_id`", async () => {
    permisos = ["novedades.ver", "cuentas.ver"];
    responder();
    abrir("/consola/rutas/novedades?cuenta=c2");
    await screen.findByRole("table", { name: "Novedades" });
    expect(consultasPedidas()).toEqual([{}]);
    await screen.findByRole("combobox", { name: "Cuenta" });
    await elegir("Cuenta", "Tienda Uno");
    await waitFor(() => expect(consultasPedidas()).toContainEqual({ cuenta_id: "c2" }));
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("cuenta=c2&cuenta_id=c2");
    await elegir("Cuenta", "Todas");
    expect(screen.getByTestId("ubicacion")).toHaveTextContent(/\?cuenta=c2$/);
  });

  it("bodega (sin cuentas.ver) no ve el filtro «Cuenta» ni pide las cuentas", async () => {
    permisos = ["novedades.ver"];
    responder();
    abrir("/consola/rutas/novedades?cuenta_id=c1");
    await screen.findByRole("table", { name: "Novedades" });
    await waitFor(() => expect(GET.mock.calls.some(([r]) => r === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("combobox", { name: "Cuenta" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(GET.mock.calls.some(([r]) => r === "/api/v1/cuentas")).toBe(false);
    // El filtro de la URL sigue aplicado y se puede quitar.
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeEnabled();
  });

  it("«Plazo de entrega» va después de «Causa», compacto, contra `calculado_en`, en una tabla desplazable", async () => {
    responder(() => ({ data: [novedad({ fecha_limite: "2026-12-18T20:00:00Z", nivel: "alerta" })] }));
    abrir();
    const region = await screen.findByRole("region", { name: "Novedades" });
    const tabla = within(region).getByRole("table", { name: "Novedades" });
    const titulos = within(tabla).getAllByRole("columnheader").map((c) => c.textContent);
    expect(titulos.slice(2, 4)).toEqual(["Causa", "Plazo de entrega"]);
    const celda = within(fila(tabla, "LUCG-0001")).getAllByRole("cell")[3]!;
    expect(within(celda).getByText("Por vencer")).toBeInTheDocument();
    expect(within(celda).getByText("Límite: 18 dic 2026, 15:00")).toBeInTheDocument();
    expect(within(celda).getByText("quedan 5 h")).toBeInTheDocument();
    expect(celda.firstElementChild).toHaveClass("flex-col");
  });

  it("un estado desconocido en la URL no llega a la API", async () => {
    responder();
    abrir("/consola/rutas/novedades?estado=ENTREGADO");
    await screen.findByRole("table", { name: "Novedades" });
    expect(consultasPedidas()).toEqual([{}]);
  });

  it("bodega (sin novedades.decidir) no ve acciones", async () => {
    permisos = ["novedades.ver"];
    responder(() => ({ data: [novedad(), AGOTADA, REPROGRAMADA, DEVUELTA] }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await waitFor(() => expect(GET.mock.calls.some(([r]) => r === "/api/v1/yo")).toBe(true));
    expect(within(tabla).queryByRole("columnheader", { name: "Acciones" })).not.toBeInTheDocument();
    expect(within(tabla).queryByRole("button")).not.toBeInTheDocument();
  });

  it("coordinador: cada fila ofrece exactamente las `decisiones_permitidas` de la API (WR-08)", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder(() => ({ data: [novedad(), AGOTADA, REPROGRAMADA, DEVUELTA, AGOTADA_EN_LA_CALLE] }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    const botones = (guia: string) =>
      within(fila(tabla, guia))
        .queryAllByRole("button")
        .map((b) => b.textContent);
    await waitFor(() => expect(botones("LUCG-0004")).toEqual(["Reintentar", "Reprogramar"]));
    expect(botones("LUCG-0001")).toEqual(["Reprogramar"]);
    expect(botones("LUCG-0003")).toEqual([]); // REPROGRAMADO: la API respondería NO_REINTENTABLE
    expect(botones("LUCG-0002")).toEqual(["Autorizar intento extra"]);
    expect(botones("LUCG-0005")).toEqual([]); // agotado aún en la calle: ni el intento extra
  });

  it("el navegador no deduce decisiones: una fila devuelta solo con REPROGRAMAR permitido no ofrece «Reintentar» (WR-08)", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder(() => ({ data: [{ ...DEVUELTA, decisiones_permitidas: ["REPROGRAMAR"] }] }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await within(tabla).findByRole("button", { name: "Reprogramar LUCG-0004" });
    expect(within(tabla).queryByRole("button", { name: "Reintentar LUCG-0004" })).not.toBeInTheDocument();
  });

  it("autorizar intento extra: sin motivo avisa junto al campo; con motivo decide y muestra el éxito", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder();
    POST.mockResolvedValue({ data: { envio_id: "e2", decision: "INTENTO_EXTRA", bultos: [] }, response: new Response() });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await userEvent.click(await within(fila(tabla, "LUCG-0002")).findByRole("button", { name: "Autorizar intento extra LUCG-0002" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Autorizar intento extra" }));
    expect(within(dialogo).getByText("Escribe el motivo del intento extra.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();

    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "El destinatario llamó y estará en casa");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Autorizar intento extra" }));
    expect(await screen.findByText("Intento extra autorizado para el envío LUCG-0002.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    const [ruta, opciones] = POST.mock.calls[0]!;
    expect(ruta).toBe("/api/v1/novedades/decisiones");
    expect(opciones.body).toEqual({ envio_id: "e2", decision: "INTENTO_EXTRA", motivo: "El destinatario llamó y estará en casa" });
    expect(opciones.params.header["Idempotency-Key"]).toEqual(expect.any(String));
  });

  it("un INTENTOS_AGOTADOS al reintentar se muestra con su texto", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder(() => ({ data: [DEVUELTA] }));
    POST.mockResolvedValue({ data: undefined, error: { title: "INTENTOS_AGOTADOS" }, response: new Response(null, { status: 409 }) });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await userEvent.click(await within(tabla).findByRole("button", { name: "Reintentar LUCG-0004" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reintentar" }));
    expect(
      await within(dialogo).findByText("El envío agotó sus intentos: autoriza un intento extra antes de reintentar o reprogramar."),
    ).toBeInTheDocument();
  });

  it("NO_AGOTADO al autorizar el intento extra se muestra con su texto, sin el código", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder(() => ({ data: [AGOTADA] }));
    POST.mockResolvedValue({ data: undefined, error: { title: "NO_AGOTADO" }, response: new Response(null, { status: 409 }) });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await userEvent.click(await within(tabla).findByRole("button", { name: "Autorizar intento extra LUCG-0002" }));
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Llamó el destinatario");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Autorizar intento extra" }));
    expect(
      await within(dialogo).findByText("El envío todavía tiene intentos: el intento extra solo se autoriza cuando los agota. Revisa la lista."),
    ).toBeInTheDocument();
  });

  it("FECHA_FUERA_DE_VENTANA: el selector llega hasta reprogramar_hasta de la fila y el rechazo dice hasta qué día (D-15)", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder(() => ({ data: [DEVUELTA] }));
    POST.mockResolvedValue({
      data: undefined,
      error: { title: "FECHA_FUERA_DE_VENTANA", detail: "fuera", extra: { ventana_vence: "2026-12-19" } },
      response: new Response(null, { status: 422 }),
    });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await userEvent.click(await within(tabla).findByRole("button", { name: "Reprogramar LUCG-0004" }));
    const dialogo = screen.getByRole("dialog");
    const campo = within(dialogo).getByLabelText("Fecha acordada");
    // El tope lo da la API en la fila (ADR-034 §11), no el `ventana_vence` que solo se muestra.
    expect(campo).toHaveAttribute("max", "2026-12-21");
    await userEvent.type(campo, "2026-12-21");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reprogramar" }));
    expect(
      await within(dialogo).findByText(
        "La fecha acordada queda fuera de la ventana de intentos, que vence el 19 dic 2026. Elige una fecha hasta ese día.",
      ),
    ).toBeInTheDocument();
  });

  it("sin novedades muestra el vacío con instrucción", async () => {
    responder(() => ({ data: [] }));
    abrir();
    expect(await screen.findByText("No hay novedades.")).toBeInTheDocument();
    expect(screen.getByText("Las novedades del repartidor aparecen aquí cuando suben.")).toBeInTheDocument();
  });

  it("un error muestra «Reintentar» y vuelve a pedir", async () => {
    let fallar = true;
    responder(() =>
      fallar ? { data: undefined, error: { title: "ERROR" }, response: new Response(null, { status: 500 }) } : { data: [novedad()] },
    );
    abrir();
    const reintentar = await screen.findByRole("button", { name: "Reintentar" });
    fallar = false;
    await userEvent.click(reintentar);
    expect(await screen.findByRole("table", { name: "Novedades" })).toBeInTheDocument();
  });

  it("sin conexión y sin datos muestra sin conexión", async () => {
    act(() => onlineManager.setOnline(false));
    responder();
    abrir();
    expect(await screen.findByText(/Sin conexión/)).toBeInTheDocument();
  });
});

describe("Novedades: devolver (4.1, D-05)", () => {
  const POR_DEVOLVER = novedad({
    envio_id: "e6",
    guia: "LUCG-0006",
    por_devolver: true,
    decisiones_permitidas: [],
    acciones_devolucion: ["CANCELAR"],
  });
  const filas = () => [novedad({ acciones_devolucion: ["DEVOLVER"] }), POR_DEVOLVER];
  const boton = (nombre: string) => screen.findAllByRole("button", { name: nombre }).then((b) => b[0]!);

  it("con devoluciones.decidir y sin novedades.decidir la columna «Acciones» sale, solo con las de devolución", async () => {
    permisos = ["novedades.ver", "devoluciones.decidir"];
    responder(() => ({ data: filas() }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await within(tabla).findByRole("button", { name: "Devolver LUCG-0001" });
    expect(within(tabla).getByRole("columnheader", { name: "Acciones" })).toBeInTheDocument();
    expect(within(fila(tabla, "LUCG-0001")).getAllByRole("button").map((b) => b.textContent)).toEqual(["Devolver"]);
    expect(within(fila(tabla, "LUCG-0006")).getAllByRole("button").map((b) => b.textContent)).toEqual(["Cancelar devolución"]);
    expect(within(fila(tabla, "LUCG-0006")).getByRole("button", { name: "Cancelar devolución LUCG-0006" })).toBeInTheDocument();
    expect(within(fila(tabla, "LUCG-0006")).getByText("Por devolver")).toBeInTheDocument();
    expect(within(fila(tabla, "LUCG-0001")).queryByText("Por devolver")).not.toBeInTheDocument();
  });

  it("sin devoluciones.decidir se ve la insignia y ninguna acción de devolución", async () => {
    permisos = ["novedades.ver", "novedades.decidir"];
    responder(() => ({ data: filas() }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await within(tabla).findByRole("button", { name: "Reprogramar LUCG-0001" });
    expect(within(fila(tabla, "LUCG-0006")).getByText("Por devolver")).toBeInTheDocument();
    expect(within(tabla).queryByRole("button", { name: /Devolver|devolución/ })).not.toBeInTheDocument();
  });

  it("«Devolver» abre el diálogo, va después de las decisiones y avisa al terminar", async () => {
    permisos = ["novedades.ver", "novedades.decidir", "devoluciones.decidir"];
    responder(() => ({ data: filas() }));
    POST.mockResolvedValue({ data: { envio_id: "e1" }, response: new Response() });
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    await within(tabla).findByRole("button", { name: "Devolver LUCG-0001" });
    expect(within(fila(tabla, "LUCG-0001")).getAllByRole("button").map((b) => b.textContent)).toEqual(["Reprogramar", "Devolver"]);
    await userEvent.click(await boton("Devolver LUCG-0001"));
    const dialogo = screen.getByRole("dialog", { name: "Devolver envío" });
    await within(dialogo).findByLabelText("Motivo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Devolver envío" }));
    expect(await screen.findByText("El envío LUCG-0001 quedó por devolver.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(POST.mock.calls[0]![1].params.path).toEqual({ envio_id: "e1" });
  });

  it("«Cancelar devolución» pide el motivo y avisa al terminar", async () => {
    permisos = ["novedades.ver", "devoluciones.decidir"];
    responder(() => ({ data: filas() }));
    POST.mockResolvedValue({ data: { envio_id: "e6" }, response: new Response() });
    abrir();
    await userEvent.click(await boton("Cancelar devolución LUCG-0006"));
    const dialogo = screen.getByRole("alertdialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "La cuenta pidió entregar");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cancelar devolución" }));
    expect(await screen.findByText("La devolución del envío LUCG-0006 se canceló.")).toBeInTheDocument();
    expect(POST.mock.calls[0]![1].params.path).toEqual({ envio_id: "e6" });
  });
});

describe("Novedades con la API anterior a 4.1", () => {
  it("sin los campos de devolución se ve igual que antes", async () => {
    permisos = ["novedades.ver", "novedades.decidir", "devoluciones.decidir"];
    const anterior: Record<string, unknown> = { ...novedad() };
    delete anterior.por_devolver;
    delete anterior.acciones_devolucion;
    responder(() => ({ data: [anterior] }));
    abrir();
    const tabla = await screen.findByRole("table", { name: "Novedades" });
    expect(await within(tabla).findByRole("columnheader", { name: "Acciones" })).toBeInTheDocument();
    expect(within(tabla).getByText("LUCG-0001")).toBeInTheDocument();
    expect(within(tabla).queryByRole("button", { name: /Devolver|devolución/ })).not.toBeInTheDocument();
  });
});
