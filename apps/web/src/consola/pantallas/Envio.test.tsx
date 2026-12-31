import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { claves } from "../lib/consultas";
import { renderConConsulta } from "../lib/prueba";
import fuente from "./Envio.tsx?raw";
import { BuscarEnvio, DetalleEnvio } from "./Envio";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));
let permisos: string[] = [];

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const ENVIO = {
  id: "e1",
  guia_lucg: "LUCG-0001",
  estado_operativo: "RECIBIDO_BODEGA",
  estado_nombre: "Recibido sin clasificar",
  grupo_panel: "en-inventario",
  marcas: ["Entrega urgente"],
  por_devolver: false,
  acciones_devolucion: [],
  devolucion: null,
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

function tramo(t: Record<string, unknown>) {
  return {
    custodia_tipo: "BODEGA",
    custodia_nombre: "Bodega",
    custodio_id: "u1",
    custodio_nombre: "Bodega principal Apartadó",
    supuesto: false,
    desde: "2026-12-01T15:00:00Z",
    hasta: null,
    evento_id: "v1",
    evento_tipo: "IMILE_LLEGADA",
    actor_tipo: "CONECTOR",
    actor_id: null,
    hora_dispositivo: null,
    hora_efectiva: null,
    ...t,
  };
}

const CADENA = {
  envio_id: "e1",
  envio: [],
  bultos: [
    {
      bulto_id: "b1",
      codigo: "LUCG-0001-1",
      tramos: [
        tramo({ hasta: "2026-12-02T13:00:00Z", supuesto: true }),
        tramo({
          custodia_tipo: "REPARTIDOR",
          custodia_nombre: "Repartidor",
          custodio_nombre: "Ana Pérez",
          desde: "2026-12-02T13:00:00Z",
          evento_id: "v3",
          evento_tipo: "CUSTODIA_REPARTIDOR",
          actor_tipo: "USUARIO",
        }),
      ],
    },
    { bulto_id: "b2", codigo: "LUCG-0001-2", tramos: [tramo({ custodio_nombre: null })] },
  ],
};

function responder(resolver: unknown, detalle: unknown = { data: ENVIO }, custodia: unknown = { data: CADENA }) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
    if (ruta === "/api/v1/envios/resolver") return resolver;
    if (ruta === "/api/v1/envios/{envio_id}") return detalle;
    if (ruta === "/api/v1/envios/{envio_id}/custodia") return typeof custodia === "function" ? custodia() : custodia;
    if (ruta === "/api/v1/bodega/zonas" || ruta === "/api/v1/bodega/motivos-bloqueo") return { data: [] };
    if (ruta === "/api/v1/envios/{envio_id}/entregas" || ruta === "/api/v1/envios/{envio_id}/novedades") return { data: [] };
    return { data: {} };
  });
}

const llamadasCustodia = () => GET.mock.calls.filter(([ruta]) => ruta === "/api/v1/envios/{envio_id}/custodia").length;

const ui = (
  <Routes>
    <Route path="/consola/envios" element={<BuscarEnvio />} />
    <Route path="/consola/envios/:id" element={<DetalleEnvio />} />
  </Routes>
);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = [];
});
afterEach(() => act(() => onlineManager.setOnline(true)));

async function buscar(texto: string) {
  await userEvent.type(await screen.findByLabelText("Referencia"), texto);
  await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
}

it("no calcula el plazo en el navegador: ni hora del equipo ni comparación de fechas (regla 5)", () => {
  // `textoTiempo` sí está: escribe el tiempo contra el `calculado_en` de la API.
  expect(fuente).not.toMatch(/nivelPlazo|Date\.(now|parse)|new Date\(|fecha_limite\s*[<>]/);
});

describe("Buscar envío", () => {
  it.each([
    ["no hay cuentas aliadas activas", { data: [] }],
    ["la API niega la lista de cuentas (bodega)", { error: { title: "SIN_PERMISO" }, response: { status: 403 } }],
  ])("busca sin cuenta cuando %s, en vez de quedarse cargando (3.5.1)", async (_caso, lista) => {
    responder({ data: { resultado: "ENCONTRADO", nivel: "referencia", candidatos: [{ envio_id: "e1", cuenta_id: "c1", guia_lucg: "LUCG-0001", estado_operativo: "RECIBIDO_BODEGA" }], truncado: false } });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) => (ruta === "/api/v1/cuentas" ? lista : base(ruta)));
    renderConConsulta(ui, { ruta: "/consola/envios" });
    await buscar("IM123");
    expect(await screen.findByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
    expect(GET).toHaveBeenCalledWith("/api/v1/envios/resolver", { params: { query: { ref: "IM123", cuenta_id: undefined } } });
  });

  it("mientras carga la lista de cuentas no busca en todas", async () => {
    responder({ data: { resultado: "AMBIGUO", nivel: "referencia", candidatos: [], truncado: false } });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation((ruta: string) => (ruta === "/api/v1/cuentas" ? new Promise(() => {}) : base(ruta)));
    renderConConsulta(ui, { ruta: "/consola/envios?cuenta=c1" });
    await buscar("IM123");
    expect(GET.mock.calls.some(([ruta]) => ruta === "/api/v1/envios/resolver")).toBe(false);
  });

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

describe("Precio del envío (5.1)", () => {
  const PRECIO = {
    situacion: "CON_PRECIO",
    motivo: null,
    total: 8000,
    lineas: [{ concepto: "BASE", cantidad: 1, unitario: 8000, subtotal: 8000 }],
    kilos_incluidos: null,
    tarifa: { id: "t1", general: false, vigente_desde: "2027-01-01", destino: { municipio: null, zona: null } },
    aceptado_el: "2027-01-05",
    provisional: false,
    sin_peso: false,
    redondeo: null,
    devolucion: null,
    lista: null,
    acciones_permitidas: [],
    historial: [],
  };

  it("con precio, la tarjeta sale después de «Datos del envío»", async () => {
    responder({ data: undefined }, { data: { ...ENVIO, precio: PRECIO } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
    const titulos = screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent);
    expect(titulos.slice(0, 3)).toEqual(["Datos del envío", "Precio", "Referencias"]);
  });

  it.each([
    ["null", { precio: null }],
    ["ausente", {}],
  ])("con el precio %s (sin `tarifas.ver`) la tarjeta no sale", async (_caso, precio) => {
    responder({ data: undefined }, { data: { ...ENVIO, ...precio } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "Datos del envío" });
    expect(screen.queryByRole("heading", { name: "Precio" })).not.toBeInTheDocument();
  });
});

describe("Imprimir etiquetas del envío", () => {
  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => "blob:pdf");
    URL.revokeObjectURL = vi.fn();
  });

  it("sin etiquetas.imprimir no muestra el botón", async () => {
    responder({ data: undefined });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
    expect(screen.queryByRole("button", { name: "Imprimir etiquetas" })).not.toBeInTheDocument();
  });

  it("pide el PDF del envío con una clave por clic y lo abre en una pestaña", async () => {
    permisos = ["etiquetas.imprimir"];
    responder({ data: undefined });
    POST.mockResolvedValue({ data: new Blob(["%PDF"], { type: "application/pdf" }), response: new Response() });
    const ventana = { location: { href: "about:blank" }, opener: {}, close: vi.fn() };
    const abrir = vi.spyOn(window, "open").mockImplementation(() => ventana as unknown as Window);
    try {
      renderConConsulta(ui, { ruta: "/consola/envios/e1" });
      const boton = await screen.findByRole("button", { name: "Imprimir etiquetas" });
      await userEvent.click(boton);
      // ME-01: la pestaña se abre en el clic (gesto del usuario) y recibe el PDF cuando llega.
      expect(abrir).toHaveBeenCalledWith("", "_blank");
      await vi.waitFor(() => expect(ventana.location.href).toBe("blob:pdf"));
      expect(ventana.opener).toBeNull();
      expect(screen.queryByRole("link", { name: "Abrir PDF" })).not.toBeInTheDocument();
      await userEvent.click(boton);
      await vi.waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
      const [ruta, opciones] = POST.mock.calls[0]!;
      expect(ruta).toBe("/api/v1/etiquetas");
      expect(opciones.body).toEqual({ envio_id: "e1", a_pedido: false });
      expect(opciones.parseAs).toBe("blob");
      const claves = POST.mock.calls.map(([, o]) => o.params.header["Idempotency-Key"]);
      expect(claves[0]).toMatch(/^[0-9a-f-]{36}$/);
      expect(claves[0]).not.toBe(claves[1]);
    } finally {
      abrir.mockRestore();
    }
  });

  it("si el navegador bloquea la pestaña ofrece el enlace «Abrir PDF»", async () => {
    permisos = ["etiquetas.imprimir"];
    responder({ data: undefined });
    POST.mockResolvedValue({ data: new Blob(["%PDF"], { type: "application/pdf" }), response: new Response() });
    const abrir = vi.spyOn(window, "open").mockImplementation(() => null);
    try {
      renderConConsulta(ui, { ruta: "/consola/envios/e1" });
      await userEvent.click(await screen.findByRole("button", { name: "Imprimir etiquetas" }));
      const enlace = await screen.findByRole("link", { name: "Abrir PDF" });
      expect(enlace).toHaveAttribute("href", "blob:pdf");
      expect(enlace).toHaveAttribute("target", "_blank");
      expect(screen.getByText(/El navegador no abrió la pestaña/)).toBeInTheDocument();
    } finally {
      abrir.mockRestore();
    }
  });

  it("un 409 CUENTA_CON_CONECTOR muestra su texto", async () => {
    permisos = ["etiquetas.imprimir"];
    responder({ data: undefined });
    POST.mockResolvedValue({ error: { title: "CUENTA_CON_CONECTOR" }, response: new Response(null, { status: 409 }) });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await userEvent.click(await screen.findByRole("button", { name: "Imprimir etiquetas" }));
    expect(await screen.findByText(/La cuenta usa un conector/)).toBeInTheDocument();
  });

  it("sin conexión el botón está deshabilitado", async () => {
    permisos = ["etiquetas.imprimir"];
    responder({ data: undefined });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const boton = await screen.findByRole("button", { name: "Imprimir etiquetas" });
    act(() => onlineManager.setOnline(false));
    expect(boton).toBeDisabled();
  });
});

describe("Cadena de custodia", () => {
  it("muestra un bloque por bulto con sus tramos en hora de Bogotá, «vigente» y «supuesto»", async () => {
    responder({ data: undefined });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const tarjeta = await screen.findByTestId("cadena-custodia");
    expect(within(tarjeta).getByRole("heading", { name: "Cadena de custodia" })).toBeInTheDocument();
    const bultos = await within(tarjeta).findAllByTestId("cadena-bulto");
    expect(bultos).toHaveLength(2);
    expect(bultos[0]).toHaveTextContent("LUCG-0001-1");
    expect(bultos[1]).toHaveTextContent("LUCG-0001-2");
    expect(within(tarjeta).getAllByTestId("tramo-custodia")).toHaveLength(3);
    expect(GET).toHaveBeenCalledWith("/api/v1/envios/{envio_id}/custodia", { params: { path: { envio_id: "e1" } } });

    const [primero, segundo] = within(bultos[0]!).getAllByTestId("tramo-custodia");
    expect(primero).toHaveTextContent("Bodega · Bodega principal Apartadó");
    expect(primero).toHaveTextContent("supuesto");
    expect(primero).toHaveTextContent("desde 2026-12-01 10:00");
    expect(primero).toHaveTextContent("hasta 2026-12-02 08:00");
    expect(primero).not.toHaveTextContent("vigente");
    expect(segundo).toHaveTextContent("Repartidor · Ana Pérez");
    expect(segundo).toHaveTextContent("vigente");
    expect(segundo).toHaveTextContent("En custodia del repartidor");
    expect(segundo).not.toHaveTextContent("supuesto");

    const [sinNombre] = within(bultos[1]!).getAllByTestId("tramo-custodia");
    expect(sinNombre).toHaveTextContent(/^Bodega/);
    expect(sinNombre).not.toHaveTextContent("Bodega ·");
  });

  it("sin bultos o sin tramos muestra el vacío con instrucción", async () => {
    responder({ data: undefined }, { data: ENVIO }, { data: { envio_id: "e1", envio: [], bultos: [{ bulto_id: "b1", codigo: "LUCG-0001-1", tramos: [] }] } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const tarjeta = await screen.findByTestId("cadena-custodia");
    expect(await within(tarjeta).findByText("Este envío aún no tiene custodia registrada")).toBeInTheDocument();
    expect(within(tarjeta).queryAllByTestId("tramo-custodia")).toHaveLength(0);
  });

  it("un 500 muestra el error con Reintentar, vuelve a pedir la cadena y no tumba el detalle", async () => {
    responder({ data: undefined }, { data: ENVIO }, { data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const tarjeta = await screen.findByTestId("cadena-custodia");
    const aviso = await within(tarjeta).findByRole("alert");
    expect(screen.getByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Eventos" })).toBeInTheDocument();
    expect(llamadasCustodia()).toBe(1);
    responder({ data: undefined });
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await within(tarjeta).findAllByTestId("tramo-custodia")).toHaveLength(3);
    expect(llamadasCustodia()).toBe(2);
  });

  it("sin conexión y sin cadena muestra sin conexión dentro de la tarjeta", async () => {
    responder({ data: undefined }, { data: ENVIO }, () => new Promise(() => {}));
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const tarjeta = await screen.findByTestId("cadena-custodia");
    act(() => onlineManager.setOnline(false));
    expect(await within(tarjeta).findByText(/Sin conexión/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
  });
});

describe("Zona y acciones de bodega del envío", () => {
  const ZONA = { id: "z1", codigo: "APA-N", nombre: "Apartadó norte" };
  const RETENIDO = { ...ENVIO, bultos: [{ id: "b1", codigo: "LUCG-0001-1", estado: "BLOQUEADO_BODEGA" }] };
  const ACCIONES = ["Retener", "Desbloquear", "Corregir zona"];

  function abrirDetalle(detalle: unknown = ENVIO) {
    responder({ data: undefined }, { data: detalle });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    return screen.findByRole("heading", { name: "LUCG-0001" });
  }

  const yaPermisos = () => waitFor(() => expect(GET.mock.calls.some(([ruta]) => ruta === "/api/v1/yo")).toBe(true));

  it("muestra la zona del envío junto al municipio", async () => {
    await abrirDetalle({ ...ENVIO, zona: ZONA });
    expect(screen.getByText("Zona")).toBeInTheDocument();
    expect(screen.getByText("Apartadó norte")).toBeInTheDocument();
  });

  it("sin zona muestra «Sin zona»", async () => {
    await abrirDetalle({ ...ENVIO, zona: null });
    expect(screen.getByText("Sin zona")).toBeInTheDocument();
  });

  it("sin permisos de bodega no muestra ninguna acción", async () => {
    await abrirDetalle(RETENIDO);
    await yaPermisos();
    for (const nombre of ACCIONES) expect(screen.queryByRole("button", { name: nombre })).not.toBeInTheDocument();
  });

  it("cada acción aparece con su permiso", async () => {
    permisos = ["envios.bloquear", "envios.desbloquear", "envios.corregir"];
    await abrirDetalle(RETENIDO);
    for (const nombre of ACCIONES) expect(await screen.findByRole("button", { name: nombre })).toBeEnabled();
  });

  it("«Desbloquear» solo aparece si algún bulto está retenido", async () => {
    permisos = ["envios.desbloquear"];
    await abrirDetalle({ ...ENVIO, bultos: [{ id: "b1", codigo: "LUCG-0001-1", estado: "DISPONIBLE_ASIGNACION" }] });
    await yaPermisos();
    expect(screen.queryByRole("button", { name: "Desbloquear" })).not.toBeInTheDocument();
  });

  it("«Desbloquear» abre el diálogo de liberar el envío", async () => {
    permisos = ["envios.desbloquear"];
    await abrirDetalle(RETENIDO);
    await userEvent.click(await screen.findByRole("button", { name: "Desbloquear" }));
    expect(await screen.findByRole("dialog", { name: "Liberar envío" })).toBeInTheDocument();
  });

  it("«Corregir zona» abre el diálogo con la zona actual", async () => {
    permisos = ["envios.corregir"];
    await abrirDetalle({ ...ENVIO, zona: ZONA });
    await userEvent.click(await screen.findByRole("button", { name: "Corregir zona" }));
    const dialogo = await screen.findByRole("dialog", { name: "Corregir zona" });
    expect(within(dialogo).getByText("Zona actual: Apartadó norte.")).toBeInTheDocument();
  });

  it("si la API rechaza retener con NADA_QUE_RETENER, el diálogo muestra su texto", async () => {
    permisos = ["envios.bloquear"];
    responder({ data: undefined }, { data: ENVIO });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === "/api/v1/bodega/motivos-bloqueo"
        ? { data: [{ codigo: "RETENIDO_POR_CUENTA", nombre: "Retenido por la cuenta", seleccionable: true }] }
        : base(ruta, ...resto),
    );
    POST.mockResolvedValue({ data: undefined, error: { title: "NADA_QUE_RETENER" }, response: new Response(null, { status: 409 }) });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await userEvent.click(await screen.findByRole("button", { name: "Retener" }));
    const dialogo = await screen.findByRole("dialog", { name: "Retener envío" });
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Motivo" }));
    await userEvent.click(await screen.findByRole("option", { name: "Retenido por la cuenta" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Retener" }));
    expect(await within(dialogo).findByText(/no tiene bultos que se puedan retener/)).toBeInTheDocument();
  });

  it("un refresco fallido conserva el diálogo abierto y lo escrito (4.3, I-3)", async () => {
    permisos = ["envios.bloquear"];
    responder({ data: undefined }, { data: ENVIO });
    const { cliente } = renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await userEvent.click(await screen.findByRole("button", { name: "Retener" }));
    const dialogo = await screen.findByRole("dialog", { name: "Retener envío" });
    const nota = within(dialogo).getByRole("textbox");
    await userEvent.type(nota, "Caja abierta");

    responder({ data: undefined }, { data: undefined, error: { title: "ERROR" }, response: { status: 500 } });
    await act(() => cliente.refetchQueries({ queryKey: claves.envio("e1") }));

    // Con el diálogo abierto, lo de detrás queda oculto para el lector de pantalla.
    expect(
      await screen.findByText("No pudimos actualizar el envío. Lo que ves puede estar desactualizado."),
    ).toBeInTheDocument();
    expect(screen.getByRole("dialog", { name: "Retener envío" })).toBeInTheDocument();
    expect(nota).toBeInTheDocument();
    expect(nota).toHaveValue("Caja abierta");
  });

  it.each([
    [403, "No pudimos cargar el envío. Revisa la conexión y toca «Reintentar»."],
    [404, "No encontramos el envío. Búscalo de nuevo por su referencia."],
  ])("un %s al refrescar sí reemplaza la ficha", async (status, texto) => {
    responder({ data: undefined }, { data: ENVIO });
    const { cliente } = renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
    responder({ data: undefined }, { data: undefined, error: { title: "X" }, response: { status } });
    await act(() => cliente.refetchQueries({ queryKey: claves.envio("e1") }));
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "LUCG-0001" })).not.toBeInTheDocument();
  });

  it("sin conexión las acciones quedan deshabilitadas", async () => {
    permisos = ["envios.bloquear", "envios.desbloquear", "envios.corregir"];
    await abrirDetalle(RETENIDO);
    const botones = await Promise.all(ACCIONES.map((nombre) => screen.findByRole("button", { name: nombre })));
    act(() => onlineManager.setOnline(false));
    for (const boton of botones) expect(boton).toBeDisabled();
  });
});

describe("Buscar otro envío (fase 3.5.1, D-16)", () => {
  it.each([
    ["/consola/envios/e1?cuenta=c1", "/consola/envios?cuenta=c1"],
    ["/consola/envios/e1", "/consola/envios"],
  ])("desde %s lleva a %s", async (ruta, destino) => {
    responder(undefined);
    renderConConsulta(ui, { ruta });
    expect(await screen.findByRole("link", { name: "Buscar otro envío" })).toHaveAttribute("href", destino);
  });
});

describe("Hoja de ruta vigente de cada bulto (R34)", () => {
  const HOJA = { id: "h12", numero: 12, fecha: "2026-12-11", repartidor_nombre: "Ana Pérez", vehiculo_placa: "ABC12D" };

  it("un bulto con hoja muestra número, fecha, repartidor y placa con enlace a la hoja", async () => {
    responder(undefined, {
      data: {
        ...ENVIO,
        bultos: [
          { id: "b1", codigo: "LUCG-0001-1", hoja_ruta: HOJA },
          { id: "b2", codigo: "LUCG-0001-2", hoja_ruta: null },
        ],
      },
    });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const lista = await screen.findByTestId("bultos");
    const enlace = within(lista).getByRole("link", { name: "Hoja 12 · 11 dic 2026 · Ana Pérez · ABC12D" });
    expect(enlace).toHaveAttribute("href", "/consola/rutas/hojas/h12");
    expect(within(lista).getAllByRole("link")).toHaveLength(1);
  });

  it("el enlace a la hoja conserva la cuenta elegida (IN-01)", async () => {
    responder(undefined, { data: { ...ENVIO, bultos: [{ id: "b1", codigo: "LUCG-0001-1", hoja_ruta: HOJA }] } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1?cuenta=c1" });
    const lista = await screen.findByTestId("bultos");
    expect(within(lista).getByRole("link")).toHaveAttribute("href", "/consola/rutas/hojas/h12?cuenta=c1");
  });

  it("un bulto sin hoja no muestra nada de rutas", async () => {
    responder(undefined);
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const lista = await screen.findByTestId("bultos");
    expect(within(lista).getByText("LUCG-0001-1")).toBeInTheDocument();
    expect(within(lista).queryByRole("link")).not.toBeInTheDocument();
    expect(within(lista).queryByText(/Hoja/)).not.toBeInTheDocument();
  });
});

describe("Marcas del servidor en los eventos (D-15)", () => {
  function eventoCola(servidor?: Record<string, unknown>) {
    return {
      id: "v9",
      tipo: "CUSTODIA_REPARTIDOR",
      actor_tipo: "REPARTIDOR",
      hora_servidor: "2026-12-10T14:00:00Z",
      hora_dispositivo: "2027-01-01T05:00:00Z",
      payload: servidor ? { _servidor: servidor } : {},
    };
  }

  async function itemDelEvento(servidor?: Record<string, unknown>) {
    responder(undefined, { data: { ...ENVIO, eventos: [eventoCola(servidor)] } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const codigo = await screen.findByText("CUSTODIA_REPARTIDOR");
    return codigo.closest("li")!;
  }

  it("FUTURA: muestra la hora del servidor y la marca de hora futura", async () => {
    const item = await itemDelEvento({ hora_dispositivo_descartada: "FUTURA" });
    expect(within(item).getByText("2026-12-10 09:00")).toBeInTheDocument();
    expect(item).not.toHaveTextContent("2027");
    expect(item).toHaveTextContent("Hora del teléfono descartada: el teléfono tenía una hora futura");
  });

  it("ANTERIOR_A_ASIGNACION: la marca dice «anterior a la asignación»", async () => {
    const item = await itemDelEvento({ hora_dispositivo_descartada: "ANTERIOR_A_ASIGNACION" });
    expect(within(item).getByText("2026-12-10 09:00")).toBeInTheDocument();
    expect(item).toHaveTextContent("Hora del teléfono descartada: anterior a la asignación");
  });

  it("dispositivo_revocado: «Subido desde un teléfono desactivado»", async () => {
    const item = await itemDelEvento({ dispositivo_revocado: true });
    expect(item).toHaveTextContent("Subido desde un teléfono desactivado");
    expect(item).not.toHaveTextContent("Hora del teléfono descartada");
  });

  it("las dos marcas juntas se muestran separadas", async () => {
    const item = await itemDelEvento({ hora_dispositivo_descartada: "FUTURA", dispositivo_revocado: true });
    expect(item).toHaveTextContent(
      "Hora del teléfono descartada: el teléfono tenía una hora futura · Subido desde un teléfono desactivado",
    );
  });

  it("un evento sin _servidor se ve igual que antes", async () => {
    const item = await itemDelEvento();
    expect(within(item).getByText("2026-12-10 09:00")).toBeInTheDocument();
    expect(item).not.toHaveTextContent(/descartada|desactivado/);
    expect(within(item).getByText("REPARTIDOR")).toBeInTheDocument();
  });
});

describe("Prueba de entrega (D-03, D-04, D-10, D-20)", () => {
  const RUTA = "/api/v1/envios/{envio_id}/entregas";
  const llamadasEntregas = () => GET.mock.calls.filter(([ruta]) => ruta === RUTA).length;

  function entrega(extra: Record<string, unknown> = {}) {
    return {
      entrega_id: "ent1",
      hora: "2026-12-16T19:30:00Z",
      hora_dispositivo: "2026-12-16T19:28:00Z",
      bultos: ["b1", "b2"],
      receptor_tipo: "DESTINATARIO",
      receptor_tipo_nombre: "Destinatario",
      receptor_nombre: "Ana Ruiz",
      documento: "CC ••••5678",
      observaciones: "Dejado en portería",
      mapa: "https://www.google.com/maps/search/?api=1&query=7.88%2C-76.63",
      precision_m: 12,
      marca_ubicacion: null,
      evidencias: [
        { id: "ev1", clase: "FOTO", subida: true, url: "https://storage/foto-firmada", expira_en_segundos: 300 },
        { id: "ev2", clase: "FIRMA", subida: false, url: null, expira_en_segundos: null },
      ],
      evidencias_pendientes: 1,
      ...extra,
    };
  }

  function abrirConEntregas(entregas: unknown) {
    permisos = ["entregas.ver"];
    responder(undefined);
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === RUTA ? (typeof entregas === "function" ? entregas() : entregas) : base(ruta, ...resto),
    );
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    return screen.findByTestId("prueba-entrega");
  }

  it("muestra hora, teléfono, bultos, receptor, documento enmascarado, mapa, foto y evidencias pendientes", async () => {
    const tarjeta = await abrirConEntregas({ data: [entrega()] });
    const seccion = await within(tarjeta).findByTestId("entrega");
    expect(within(tarjeta).getByRole("heading", { name: "Prueba de entrega" })).toBeInTheDocument();
    expect(seccion).toHaveTextContent("Entrega del 2026-12-16 14:30");
    expect(seccion).toHaveTextContent("2026-12-16 14:28");
    expect(seccion).toHaveTextContent("2 bultos");
    expect(seccion).toHaveTextContent("Destinatario · Ana Ruiz");
    expect(seccion).toHaveTextContent("CC ••••5678");
    expect(seccion).toHaveTextContent("Dejado en portería");
    expect(seccion).toHaveTextContent("Falta 1 evidencia por llegar del teléfono");
    const mapa = within(seccion).getByRole("link", { name: "Ver punto en el mapa" });
    expect(mapa).toHaveAttribute("href", entrega().mapa);
    expect(mapa).toHaveAttribute("target", "_blank");
    expect(mapa).toHaveAttribute("rel", "noopener noreferrer");
    expect(within(seccion).queryByRole("button", { name: /Ver firma/ })).not.toBeInTheDocument();
    expect(GET).toHaveBeenCalledWith(RUTA, { params: { path: { envio_id: "e1" } } });
  });

  it("«Ver foto 1» y «Ver firma» abren la URL firmada en una pestaña nueva sin opener", async () => {
    const abrir = vi.spyOn(window, "open").mockImplementation(() => null);
    try {
      const subidas = [
        { id: "ev1", clase: "FOTO", subida: true, url: "https://storage/foto-firmada", expira_en_segundos: 300 },
        { id: "ev2", clase: "FIRMA", subida: true, url: "https://storage/firma-firmada", expira_en_segundos: 300 },
      ];
      const tarjeta = await abrirConEntregas({ data: [entrega({ evidencias: subidas, evidencias_pendientes: 0 })] });
      await userEvent.click(await within(tarjeta).findByRole("button", { name: "Ver foto 1" }));
      expect(abrir).toHaveBeenCalledWith("https://storage/foto-firmada", "_blank", "noopener,noreferrer");
      await userEvent.click(within(tarjeta).getByRole("button", { name: "Ver firma" }));
      expect(abrir).toHaveBeenCalledWith("https://storage/firma-firmada", "_blank", "noopener,noreferrer");
      expect(tarjeta).not.toHaveTextContent(/por llegar del teléfono/);
    } finally {
      abrir.mockRestore();
    }
  });

  it("SIN_COORDENADAS muestra «Sin coordenadas» y PRECISION_BAJA «Precisión baja (± 150 m)»", async () => {
    const tarjeta = await abrirConEntregas({
      data: [
        entrega({ entrega_id: "a", mapa: null, precision_m: null, marca_ubicacion: "SIN_COORDENADAS", evidencias_pendientes: 2 }),
        entrega({ entrega_id: "b", precision_m: 150, marca_ubicacion: "PRECISION_BAJA" }),
      ],
    });
    const [sin, baja] = await within(tarjeta).findAllByTestId("entrega");
    expect(sin).toHaveTextContent("Sin coordenadas");
    expect(within(sin!).queryByRole("link", { name: "Ver punto en el mapa" })).not.toBeInTheDocument();
    expect(sin).toHaveTextContent("Faltan 2 evidencias por llegar del teléfono");
    expect(baja).toHaveTextContent("Precisión baja (± 150 m)");
    expect(within(baja!).getByRole("link", { name: "Ver punto en el mapa" })).toBeInTheDocument();
  });

  it("sin entregas muestra el vacío", async () => {
    const tarjeta = await abrirConEntregas({ data: [] });
    expect(await within(tarjeta).findByText("Este envío no tiene entregas registradas")).toBeInTheDocument();
  });

  it("un 500 muestra el error con Reintentar, vuelve a pedir y no tumba el detalle", async () => {
    let respuesta: unknown = { data: undefined, error: { title: "ERROR" }, response: { status: 500 } };
    const tarjeta = await abrirConEntregas(() => respuesta);
    const aviso = await within(tarjeta).findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar la prueba de entrega/);
    expect(screen.getByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
    expect(screen.getByTestId("cadena-custodia")).toBeInTheDocument();
    respuesta = { data: [entrega()] };
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await within(tarjeta).findByTestId("entrega")).toBeInTheDocument();
    expect(llamadasEntregas()).toBe(2);
  });

  it("sin conexión y sin datos muestra sin conexión dentro de la tarjeta", async () => {
    const tarjeta = await abrirConEntregas(() => new Promise(() => {}));
    act(() => onlineManager.setOnline(false));
    expect(await within(tarjeta).findByText(/Sin conexión/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
  });

  it("sin el permiso entregas.ver no monta la tarjeta ni hace la petición", async () => {
    responder(undefined);
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
    await waitFor(() => expect(GET.mock.calls.some(([ruta]) => ruta === "/api/v1/yo")).toBe(true));
    expect(screen.queryByTestId("prueba-entrega")).not.toBeInTheDocument();
    expect(llamadasEntregas()).toBe(0);
  });

  // WR-06: el payload del evento ya no trae la prueba; la línea sale de /entregas, unida por entrega_id.
  const EVENTO_ENTREGA = {
    id: "v7",
    tipo: "INTENTO_EXITOSO",
    actor_tipo: "REPARTIDOR",
    hora_servidor: "2026-12-16T19:30:00Z",
    payload: { entrega_id: "ent1", hoja_ruta_id: "h1" },
  };

  it("con entregas.ver, el INTENTO_EXITOSO dice quién recibió y «Sin coordenadas» desde /entregas, nunca el documento", async () => {
    permisos = ["entregas.ver"];
    responder(undefined, { data: { ...ENVIO, eventos: [EVENTO_ENTREGA] } });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === RUTA ? { data: [entrega({ marca_ubicacion: "SIN_COORDENADAS", mapa: null, precision_m: null })] } : base(ruta, ...resto),
    );
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const item = (await screen.findByText("INTENTO_EXITOSO")).closest("li")!;
    await waitFor(() => expect(item).toHaveTextContent("Recibió Ana Ruiz · Sin coordenadas"));
    expect(llamadasEntregas()).toBe(1); // la tarjeta y la línea de tiempo comparten una sola consulta
  });

  it("sin entregas.ver, el INTENTO_EXITOSO no dice quién recibió ni pide la prueba (WR-06, A7)", async () => {
    responder(undefined, { data: { ...ENVIO, eventos: [EVENTO_ENTREGA] } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const item = (await screen.findByText("INTENTO_EXITOSO")).closest("li")!;
    await waitFor(() => expect(GET.mock.calls.some(([ruta]) => ruta === "/api/v1/yo")).toBe(true));
    expect(item).not.toHaveTextContent("Recibió");
    expect(llamadasEntregas()).toBe(0);
  });
});

describe("Prueba de la novedad (D-02, Hallazgo 5)", () => {
  const RUTA = "/api/v1/envios/{envio_id}/novedades";
  const llamadasNovedades = () => GET.mock.calls.filter(([ruta]) => ruta === RUTA).length;

  function novedad(extra: Record<string, unknown> = {}) {
    return {
      novedad_id: "n1",
      hora: "2026-12-16T19:30:00Z",
      hora_dispositivo: "2026-12-16T19:28:00Z",
      bultos: ["b1"],
      causa: "AUSENTE",
      causa_nombre: "Destinatario ausente",
      nota: "Nadie abre, vecina dice que vuelven el lunes",
      repartidor_nombre: "Pedro Gómez",
      mapa: "https://www.google.com/maps/search/?api=1&query=7.88%2C-76.63",
      precision_m: 150,
      marca_ubicacion: "PRECISION_BAJA",
      evidencias: [
        { id: "f1", clase: "FOTO", subida: true, url: "https://storage/fachada-firmada", expira_en_segundos: 300 },
        { id: "f2", clase: "FOTO", subida: false, url: null, expira_en_segundos: null },
      ],
      evidencias_pendientes: 1,
      ...extra,
    };
  }

  // El evento trae la causa y el enlace neutro a la prueba; nota, fotos y GPS no (los quita la API).
  const EVENTO_FALLIDO = {
    id: "v8",
    tipo: "INTENTO_FALLIDO",
    actor_tipo: "USUARIO",
    hora_servidor: "2026-12-16T19:30:00Z",
    payload: { causa: "AUSENTE", novedad_id: "n1", hoja_ruta_id: "h1" },
  };

  function abrirConNovedades(novedades: unknown, conPermiso = true) {
    if (conPermiso) permisos = ["entregas.ver"];
    responder(undefined, { data: { ...ENVIO, eventos: [EVENTO_FALLIDO] } });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === RUTA ? (typeof novedades === "function" ? novedades() : novedades) : base(ruta, ...resto),
    );
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
  }

  it("con entregas.ver muestra causa, nota, repartidor, horas, «Precisión baja», foto firmada y la foto por subir", async () => {
    const ventana = vi.spyOn(window, "open").mockImplementation(() => null);
    try {
      abrirConNovedades({ data: [novedad()] });
      const tarjeta = await screen.findByTestId("prueba-novedad");
      const seccion = await within(tarjeta).findByTestId("novedad");
      expect(within(tarjeta).getByRole("heading", { name: "Novedades" })).toBeInTheDocument();
      expect(seccion).toHaveTextContent("Novedad del 2026-12-16 14:30");
      expect(seccion).toHaveTextContent("2026-12-16 14:28");
      expect(seccion).toHaveTextContent("Destinatario ausente");
      expect(seccion).toHaveTextContent("Nadie abre, vecina dice que vuelven el lunes");
      expect(seccion).toHaveTextContent("Pedro Gómez");
      expect(seccion).toHaveTextContent("Precisión baja (± 150 m)");
      expect(seccion).toHaveTextContent("Falta 1 foto por subir");
      expect(within(seccion).getByRole("link", { name: "Ver punto en el mapa" })).toHaveAttribute("rel", "noopener noreferrer");
      await userEvent.click(within(seccion).getByRole("button", { name: "Ver foto 1" }));
      expect(ventana).toHaveBeenCalledWith("https://storage/fachada-firmada", "_blank", "noopener,noreferrer");
      expect(within(seccion).queryByRole("button", { name: "Ver foto 2" })).not.toBeInTheDocument();
      expect(GET).toHaveBeenCalledWith(RUTA, { params: { path: { envio_id: "e1" } } });
    } finally {
      ventana.mockRestore();
    }
  });

  it("varias fotos sin subir y sin coordenadas: «Faltan 2 fotos por subir» y «Sin coordenadas»", async () => {
    abrirConNovedades({
      data: [novedad({ mapa: null, precision_m: null, marca_ubicacion: "SIN_COORDENADAS", nota: null, evidencias_pendientes: 2 })],
    });
    const seccion = await within(await screen.findByTestId("prueba-novedad")).findByTestId("novedad");
    expect(seccion).toHaveTextContent("Sin coordenadas");
    expect(seccion).toHaveTextContent("Faltan 2 fotos por subir");
    expect(seccion).not.toHaveTextContent("Nota");
    expect(within(seccion).queryByRole("link", { name: "Ver punto en el mapa" })).not.toBeInTheDocument();
  });

  it("con entregas.ver, el INTENTO_FALLIDO de la línea de tiempo dice la causa por su nombre, sin la nota", async () => {
    abrirConNovedades({ data: [novedad({ causa_nombre: "Destinatario no estaba" })] });
    const item = (await screen.findByText("INTENTO_FALLIDO")).closest("li")!;
    await waitFor(() => expect(item).toHaveTextContent("Causa: Destinatario no estaba"));
    expect(item).not.toHaveTextContent("Nadie abre");
    expect(llamadasNovedades()).toBe(1); // la tarjeta y la línea de tiempo comparten una sola consulta
  });

  it("sin entregas.ver (bodega o cuenta) no monta la sección ni pide /novedades, pero la causa se ve", async () => {
    abrirConNovedades({ data: [novedad()] }, false);
    const item = (await screen.findByText("INTENTO_FALLIDO")).closest("li")!;
    await waitFor(() => expect(GET.mock.calls.some(([ruta]) => ruta === "/api/v1/yo")).toBe(true));
    expect(item).toHaveTextContent("Causa: AUSENTE"); // sin nombre de la API, el código tal cual (WR-06)
    expect(screen.queryByTestId("prueba-novedad")).not.toBeInTheDocument();
    expect(llamadasNovedades()).toBe(0);
  });

  it("sin entregas.ver, el nombre de la causa sale del evento (`causa_nombre` de la API), también las causas de 3.4 (WR-06)", async () => {
    const evento = {
      ...EVENTO_FALLIDO,
      payload: { ...EVENTO_FALLIDO.payload, causa: "RECEPTOR_NO_AUTORIZADO" },
      causa_nombre: "Solo estaba un tercero sin autorización",
    };
    responder(undefined, { data: { ...ENVIO, eventos: [evento] } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const item = (await screen.findByText("INTENTO_FALLIDO")).closest("li")!;
    expect(item).toHaveTextContent("Causa: Solo estaba un tercero sin autorización");
    expect(item).not.toHaveTextContent("RECEPTOR_NO_AUTORIZADO");
    expect(llamadasNovedades()).toBe(0);
  });

  it("el nombre del catálogo editado que trae el evento gana sobre el texto sembrado (regla 8, WR-06)", async () => {
    responder(undefined, { data: { ...ENVIO, eventos: [{ ...EVENTO_FALLIDO, causa_nombre: "Nadie en casa" }] } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const item = (await screen.findByText("INTENTO_FALLIDO")).closest("li")!;
    expect(item).toHaveTextContent("Causa: Nadie en casa");
    expect(item).not.toHaveTextContent("Destinatario ausente");
  });

  it("un 500 muestra el error con «Reintentar», vuelve a pedir y no tumba el detalle", async () => {
    let respuesta: unknown = { data: undefined, error: { title: "ERROR" }, response: { status: 500 } };
    abrirConNovedades(() => respuesta);
    const tarjeta = await screen.findByTestId("prueba-novedad");
    const aviso = await within(tarjeta).findByRole("alert");
    expect(aviso).toHaveTextContent(/No pudimos cargar las novedades/);
    expect(screen.getByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
    respuesta = { data: [novedad()] };
    await userEvent.click(within(aviso).getByRole("button", { name: "Reintentar" }));
    expect(await within(tarjeta).findByTestId("novedad")).toBeInTheDocument();
    expect(llamadasNovedades()).toBe(2);
  });

  it("sin novedades muestra el vacío con instrucción", async () => {
    abrirConNovedades({ data: [] });
    const tarjeta = await screen.findByTestId("prueba-novedad");
    expect(await within(tarjeta).findByText("Este envío no tiene novedades registradas")).toBeInTheDocument();
  });
});

describe("Conflictos abiertos del envío (D-04)", () => {
  const RESUMEN = "/api/v1/conflictos/resumen";

  function conResumen(abiertos: number) {
    responder(undefined);
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, ...resto: unknown[]) =>
      ruta === RESUMEN ? { data: { abiertos } } : base(ruta, ...resto),
    );
  }
  const pedidosResumen = () => GET.mock.calls.filter((c) => c[0] === RESUMEN);

  it("con 2 conflictos abiertos muestra «2 conflictos» con enlace a la bandeja filtrada por el envío", async () => {
    permisos = ["conflictos.ver"];
    conResumen(2);
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    const enlace = await screen.findByRole("link", { name: "2 conflictos" });
    expect(enlace).toHaveAttribute("href", "/consola/rutas/conflictos?envio=e1");
    expect(pedidosResumen()[0][1]).toEqual({ params: { query: { envio_id: "e1" } } });
  });

  it("con 1 conflicto dice «1 conflicto» y el enlace conserva la cuenta elegida", async () => {
    permisos = ["conflictos.ver"];
    conResumen(1);
    renderConConsulta(ui, { ruta: "/consola/envios/e1?cuenta=c1" });
    expect(await screen.findByRole("link", { name: "1 conflicto" })).toHaveAttribute(
      "href",
      "/consola/rutas/conflictos?envio=e1&cuenta=c1",
    );
  });

  it("con 0 conflictos no muestra nada", async () => {
    permisos = ["conflictos.ver"];
    conResumen(0);
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
    await waitFor(() => expect(pedidosResumen()).toHaveLength(1));
    expect(screen.queryByRole("link", { name: /conflicto/ })).not.toBeInTheDocument();
  });

  it("bodega, sin conflictos.ver, no pide el resumen ni ve conflictos", async () => {
    permisos = ["envios.bloquear"];
    conResumen(3);
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
    expect(pedidosResumen()).toHaveLength(0);
    expect(screen.queryByText(/conflicto/)).not.toBeInTheDocument();
  });
});

describe("Detalle de envío: devolución (4.1)", () => {
  const DEVOLUCION = {
    estado: "EN_LOTE",
    motivo: "Rechazado",
    motivo_crc: "Rehusado",
    observacion: "Caja abierta",
    decidido_por_nombre: "Ana Coordina",
    decidido_en: "2026-12-10T15:00:00Z",
    lote_id: "l12",
    lote_numero: 12,
    salida_en: "2026-12-11T16:00:00Z",
    recibido_por: "Carlos Aliado",
    fecha_recibo: "2026-12-12",
  };
  const evento = (id: string, tipo: string, payload: Record<string, unknown>, extra: Record<string, unknown> = {}) => ({
    id,
    tipo,
    actor_tipo: "USUARIO",
    hora_servidor: "2026-12-11T15:00:00Z",
    payload,
    ...extra,
  });
  async function abrirDetalle(envio: Record<string, unknown>) {
    responder({ data: undefined }, { data: { ...ENVIO, ...envio } });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/devoluciones/envios/{envio_id}/propuesta"
        ? { data: { guia: "LUCG-0001", cuenta: "IMILE", total_bultos: 1, bultos_que_entran: [{}], motivo_derivado: null, motivos: [], lote: null } }
        : base(ruta),
    );
    renderConConsulta(ui, { ruta: "/consola/envios/e1?cuenta=c1" });
    await screen.findByRole("heading", { name: "LUCG-0001" });
  }
  const tarjeta = () => screen.getByRole("heading", { name: "Devolución" }).parentElement!;

  it("la tarjeta muestra motivo, lote con enlace, salida y quién recibió", async () => {
    permisos = ["devoluciones.ver"];
    await abrirDetalle({ devolucion: DEVOLUCION });
    const t = within(tarjeta());
    expect(t.getByText("Rechazado")).toBeInTheDocument();
    expect(t.getByText("Caja abierta")).toBeInTheDocument();
    expect(t.getByText("Ana Coordina")).toBeInTheDocument();
    expect(t.getByText("2026-12-10 10:00")).toBeInTheDocument();
    expect(await t.findByRole("link", { name: "Lote N.º 12" })).toHaveAttribute(
      "href",
      "/consola/bodega/devoluciones/lotes/l12?cuenta=c1",
    );
    expect(t.getByText("2026-12-11 11:00")).toBeInTheDocument();
    expect(t.getByText("Carlos Aliado · 12 dic 2026")).toBeInTheDocument();
  });

  it("sin devoluciones.confirmar queda la fecha del recibo, sin quién recibió ni la observación", async () => {
    permisos = ["devoluciones.ver"];
    await abrirDetalle({ devolucion: { ...DEVOLUCION, observacion: null, recibido_por: null } });
    const t = within(tarjeta());
    expect(t.getByText("Recibido por la cuenta").parentElement).toHaveTextContent(/^Recibido por la cuenta12 dic 2026$/);
    expect(t.queryByText("Observación")).not.toBeInTheDocument();
  });

  it("lo que aún no existe no se pinta, y sin devoluciones.ver no hay enlace al lote", async () => {
    await abrirDetalle({
      devolucion: { ...DEVOLUCION, observacion: null, salida_en: null, recibido_por: null, fecha_recibo: null },
    });
    const t = within(tarjeta());
    expect(t.getByText("Lote N.º 12")).toBeInTheDocument();
    expect(t.queryByRole("link")).not.toBeInTheDocument();
    expect(t.queryByText("Observación")).not.toBeInTheDocument();
    expect(t.queryByText("Salida")).not.toBeInTheDocument();
    expect(t.queryByText("Recibido por la cuenta")).not.toBeInTheDocument();
  });

  it("sin devolución no hay tarjeta ni acciones", async () => {
    permisos = ["devoluciones.ver", "devoluciones.decidir"];
    await abrirDetalle({});
    expect(screen.queryByRole("heading", { name: "Devolución" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Devolver|devolución/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Por devolver")).not.toBeInTheDocument();
  });

  it("los eventos dicen el lote y el motivo, y quién recibió; sin nombre, solo el lote", async () => {
    await abrirDetalle({
      eventos: [
        evento("d1", "LOTE_DEVOLUCION", { lote_numero: 12, motivo: "Rechazado", motivo_crc: "Rehusado" }),
        evento("d2", "DEVUELTO", { lote_numero: 12 }, { recibio_nombre: "Carlos Aliado" }),
        evento("d3", "DEVUELTO", { lote_numero: 13 }, { recibio_nombre: null }),
      ],
    });
    expect(screen.getByText(/Lote N\.º 12 · Motivo: Rechazado$/)).toBeInTheDocument();
    expect(screen.getByText(/Lote N\.º 12 · Recibió Carlos Aliado$/)).toBeInTheDocument();
    expect(screen.getByText(/· Lote N\.º 13$/)).toBeInTheDocument();
  });

  it("con DEVOLVER ofrece el botón después de «Corregir zona» y avisa al terminar", async () => {
    permisos = ["envios.corregir", "devoluciones.decidir"];
    POST.mockResolvedValue({ data: { envio_id: "e1" }, response: new Response() });
    await abrirDetalle({ acciones_devolucion: ["DEVOLVER"] });
    const devolver = await screen.findByRole("button", { name: "Devolver LUCG-0001" });
    const botones = screen.getAllByRole("button").map((b) => b.textContent);
    expect(botones.indexOf("Devolver")).toBe(botones.indexOf("Corregir zona") + 1);
    await userEvent.click(devolver);
    const dialogo = screen.getByRole("dialog", { name: "Devolver envío" });
    await within(dialogo).findByRole("combobox", { name: "Motivo" });
    expect(within(dialogo).getByText("Se devuelve el único bulto del envío.")).toBeInTheDocument();
  });

  it("por devolver: insignia junto al estado y «Cancelar devolución», con su aviso", async () => {
    permisos = ["devoluciones.decidir"];
    POST.mockResolvedValue({ data: { envio_id: "e1" }, response: new Response() });
    await abrirDetalle({ por_devolver: true, acciones_devolucion: ["CANCELAR"] });
    expect(screen.getByText("Por devolver")).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Cancelar devolución LUCG-0001" }));
    const dialogo = screen.getByRole("alertdialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "La cuenta pidió entregar");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cancelar devolución" }));
    expect(await screen.findByText("La devolución del envío LUCG-0001 se canceló.")).toBeInTheDocument();
  });

  it("sin devoluciones.decidir ve la insignia y ninguna acción", async () => {
    permisos = ["devoluciones.ver"];
    await abrirDetalle({ por_devolver: true, acciones_devolucion: ["CANCELAR"] });
    expect(screen.getByText("Por devolver")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /devolución/ })).not.toBeInTheDocument();
  });
});

describe("Detalle de envío con la API anterior a 4.1", () => {
  it("sin los campos de devolución se ve igual que antes", async () => {
    permisos = ["devoluciones.ver", "devoluciones.decidir", "envios.corregir"];
    const anterior: Record<string, unknown> = {
      ...ENVIO,
      eventos: [{ id: "d1", tipo: "DEVUELTO", actor_tipo: "USUARIO", hora_servidor: "2026-12-11T15:00:00Z", payload: {} }],
    };
    delete anterior.por_devolver;
    delete anterior.acciones_devolucion;
    delete anterior.devolucion;
    responder({ data: undefined }, { data: anterior });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    expect(await screen.findByRole("heading", { name: "LUCG-0001" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Corregir zona" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Devolver|devolución/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Devolución" })).not.toBeInTheDocument();
  });
});

describe("Plazo de entrega y PQR del envío (4.3, D-14)", () => {
  const LIMITE = "2026-12-03T15:00:00Z";

  async function abrirDetalle(envio: Record<string, unknown>, ruta = "/consola/envios/e1") {
    responder(undefined, { data: { ...ENVIO, ...envio } });
    renderConConsulta(ui, { ruta });
    await screen.findByRole("heading", { name: "LUCG-0001" });
  }
  const plazo = () => screen.getByText("Plazo de entrega").parentElement!;
  const yaPermisos = () => waitFor(() => expect(GET.mock.calls.some(([r]) => r === "/api/v1/yo")).toBe(true));
  const sinPqr = () => {
    expect(screen.queryByRole("link", { name: "Registrar PQR" })).not.toBeInTheDocument();
    expect(screen.queryByText(/PQR/)).not.toBeInTheDocument();
  };

  it.each([
    ["ok", "2026-12-01T12:00:00Z", "Dentro del plazo", "quedan 2 días y 3 h"],
    ["alerta", "2026-12-03T10:00:00Z", "Por vencer", "quedan 5 h"],
    ["error", "2026-12-03T17:00:00Z", "Vencido", "venció hace 2 h"],
  ])("pendiente en %s: nivel, límite y tiempo contra `calculado_en`", async (nivel, calculado_en, texto, tiempo) => {
    await abrirDetalle({ fecha_limite: LIMITE, nivel, calculado_en });
    const p = within(plazo());
    expect(p.getByText(texto)).toBeInTheDocument();
    expect(p.getByText("Límite: 3 dic 2026, 10:00")).toBeInTheDocument();
    expect(p.getByText(tiempo)).toBeInTheDocument();
    expect(plazo()).toHaveClass("sm:col-span-2");
  });

  it.each([
    ["pendiente", { fecha_limite: null, nivel: null }, "Sin plazo"],
    ["entregado sin plazo", { fecha_limite: null, grupo_panel: "entregados", entregado_en: LIMITE }, "Sin plazo"],
    [
      "entregado a tiempo",
      { fecha_limite: LIMITE, grupo_panel: "entregados", entregado_en: LIMITE, entregado_a_tiempo: true },
      "Entregado a tiempo",
    ],
    [
      "entregado tarde",
      { fecha_limite: LIMITE, grupo_panel: "entregados", entregado_en: "2026-12-03T20:30:00Z", entregado_a_tiempo: false },
      "Entregado tarde · 5 h después del límite",
    ],
    ["otro estado terminal", { fecha_limite: LIMITE, grupo_panel: "cerrados", nivel: null }, "—"],
  ])("%s", async (_caso, envio, texto) => {
    await abrirDetalle(envio);
    expect(plazo()).toHaveTextContent(new RegExp(`^Plazo de entrega${texto}$`));
  });

  it.each([
    ["/consola/envios/e1", "/consola/pqr/nueva?envio=e1", "/consola/pqr?envio=e1", 1, "1 PQR sin cerrar"],
    ["/consola/envios/e1?cuenta=c1", "/consola/pqr/nueva?envio=e1&cuenta=c1", "/consola/pqr?envio=e1&cuenta=c1", 3, "3 PQR sin cerrar"],
  ])("desde %s: «Registrar PQR» y las que siguen sin cerrar", async (ruta, nueva, lista, pqr_sin_cerrar, texto) => {
    permisos = ["pqr.ver", "pqr.gestionar"];
    await abrirDetalle({ pqr_sin_cerrar }, ruta);
    expect(await screen.findByRole("link", { name: "Registrar PQR" })).toHaveAttribute("href", nueva);
    expect(screen.getByRole("link", { name: texto })).toHaveAttribute("href", lista);
  });

  it("con pqr.ver y sin pqr.gestionar ve el enlace y no registra; con 0 no hay enlace", async () => {
    permisos = ["pqr.ver"];
    await abrirDetalle({ pqr_sin_cerrar: 0 });
    await yaPermisos();
    sinPqr();
  });

  it("con pqr.gestionar y sin pqr.ver registra, pero no ve cuántas hay", async () => {
    permisos = ["pqr.gestionar"];
    await abrirDetalle({ pqr_sin_cerrar: 2 });
    expect(await screen.findByRole("link", { name: "Registrar PQR" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /sin cerrar/ })).not.toBeInTheDocument();
  });

  it("bodega ve el semáforo y nada de PQR (T-4.3-55)", async () => {
    permisos = ["envios.bloquear"];
    await abrirDetalle({ fecha_limite: LIMITE, nivel: "ok", calculado_en: "2026-12-01T12:00:00Z", pqr_sin_cerrar: null });
    await yaPermisos();
    expect(within(plazo()).getByText("Dentro del plazo")).toBeInTheDocument();
    sinPqr();
  });
});

describe("Precio y peso en el envío (5.1)", () => {
  const PRECIO = {
    situacion: "SIN_TARIFA",
    motivo: "ANTERIOR_A_LA_TARIFA",
    total: null,
    lineas: [],
    kilos_incluidos: null,
    tarifa: null,
    aceptado_el: "2026-12-01",
    provisional: false,
    sin_peso: false,
    redondeo: null,
    devolucion: null,
    lista: null,
    acciones_permitidas: ["ASIGNAR"],
    historial: [],
  };
  const INTERNO = {
    ...ENVIO,
    cuenta_id: "c1",
    precio: PRECIO,
    peso_kg: "4.000",
    peso_origen: "DECLARADO",
    servicio: { codigo: "ULTIMA_MILLA", nombre: "Última milla" },
    puede_corregir_peso: true,
  };
  const OPCION = { id: "t1", general: false, vigente_desde: "2027-01-01", vigente_hasta: null, base: 8000 };

  function abrirDetalle(detalle: unknown) {
    responder(null, { data: detalle });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/tarifas/asignacion/opciones" ? { data: [OPCION] } : base(ruta),
    );
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    return screen.findByRole("heading", { level: 1, name: "LUCG-0001" });
  }

  it("con `precio` nulo no hay tarjeta de precio", async () => {
    await abrirDetalle({ ...INTERNO, precio: null });
    expect(screen.queryByRole("heading", { name: "Precio" })).not.toBeInTheDocument();
  });

  it("mientras el envío carga no sale la tarjeta «Precio» ni un monto", async () => {
    responder(null, new Promise(() => {}));
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    expect(await screen.findByText("Cargando…")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Precio" })).not.toBeInTheDocument();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("si el envío no carga, el error es el de la página y no sale un precio", async () => {
    responder(null, { error: { title: "ERROR" }, response: { status: 500 } });
    renderConConsulta(ui, { ruta: "/consola/envios/e1" });
    expect(await screen.findByText(/No pudimos cargar el envío/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Precio" })).not.toBeInTheDocument();
  });

  it("«Datos del envío» trae servicio y peso, con «Corregir peso» si la API lo permite", async () => {
    await abrirDetalle(INTERNO);
    expect(screen.getByText("Servicio").nextElementSibling).toHaveTextContent("Última milla");
    expect(screen.getByText("Peso").nextElementSibling).toHaveTextContent("4 kg · declarado");
    expect(screen.getByRole("button", { name: "Corregir peso de la guía LUCG-0001" })).toBeInTheDocument();
  });

  it("sin peso lo dice y sin permiso no ofrece corregir", async () => {
    await abrirDetalle({ ...INTERNO, peso_kg: null, peso_origen: null, puede_corregir_peso: false });
    expect(screen.getByText("Peso").nextElementSibling).toHaveTextContent("Sin peso registrado");
    expect(screen.queryByRole("button", { name: /Corregir peso/ })).not.toBeInTheDocument();
  });

  it("a un usuario de cuenta no le salen servicio ni peso", async () => {
    await abrirDetalle({ ...ENVIO, servicio: null, peso_kg: null, puede_corregir_peso: false });
    expect(screen.queryByText("Servicio")).not.toBeInTheDocument();
    expect(screen.queryByText("Peso")).not.toBeInTheDocument();
  });

  it("al cancelar el foco vuelve al botón; al guardar el peso, al aviso", async () => {
    await abrirDetalle(INTERNO);
    const boton = screen.getByRole("button", { name: "Corregir peso de la guía LUCG-0001" });
    await userEvent.click(boton);
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(boton).toHaveFocus());
    POST.mockResolvedValue({
      data: { envio_id: "e1", guia_lucg: "LUCG-0001", peso_kg: "7.200", precio: null },
      response: new Response(),
    });
    await userEvent.click(boton);
    const campo = screen.getByRole("textbox", { name: "Peso total (kg)" });
    await userEvent.clear(campo);
    await userEvent.type(campo, "7,2");
    await userEvent.click(screen.getByRole("button", { name: "Guardar peso" }));
    const aviso = await screen.findByText("Peso guardado: 7,2 kg.");
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(aviso.closest("[tabindex='-1']")).toHaveFocus());
  });

  it("«Asignar tarifa» abre el diálogo de este envío y al guardar avisa", async () => {
    POST.mockImplementation(async (ruta: string) => ({
      data: ruta.endsWith("efecto") ? { envios: 1, total: 8000, huella: "h1" } : { envios: 1, total: 8000 },
      response: new Response(),
    }));
    await abrirDetalle(INTERNO);
    await userEvent.click(screen.getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    expect(await screen.findByText("Precio: $ 8.000")).toBeInTheDocument();
    expect(screen.getByText("Guía LUCG-0001, aceptada el 1 dic 2026.")).toBeInTheDocument();
    await userEvent.type(screen.getByRole("textbox", { name: "Motivo" }), "Acordado con la cuenta");
    await userEvent.click(screen.getByRole("button", { name: "Asignar tarifa" }));
    const aviso = await screen.findByText("Tarifa asignada a 1 envío.");
    await waitFor(() => expect(aviso.closest("[tabindex='-1']")).toHaveFocus());
    expect(POST.mock.calls[0]![1]).toMatchObject({ body: { alcance: { envio_id: "e1" } } });
  });
});
