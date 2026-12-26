import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import NuevaPqr from "./NuevaPqr";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
}));

const CUENTAS = [
  { id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" },
  { id: "c2", nombre: "Aliado Dos", tipo: "ALIADO" },
];

const envio = (extra: Record<string, unknown> = {}) => ({
  id: "e1",
  guia_lucg: "LUCG-000123",
  cuenta_id: "c1",
  estado_nombre: "En bodega",
  grupo_panel: "en-inventario",
  valor_declarado: "120000.00",
  ...extra,
});

const candidato = (id: string, guia: string) => ({
  envio_id: id,
  cuenta_id: "c1",
  guia_lucg: guia,
  bulto_id: null,
});

let envios: Record<string, ReturnType<typeof envio>> = {};
let resolver: unknown;
let pqrs: unknown[] = [];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  envios = { e1: envio() };
  resolver = { data: { resultado: "ENCONTRADO", candidatos: [candidato("e1", "LUCG-000123")] } };
  pqrs = [];
  GET.mockImplementation(async (ruta: string, opciones?: { params: { path?: { envio_id: string } } }) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "u1", permisos: ["pqr.ver", "pqr.gestionar"] } };
    if (ruta === "/api/v1/cuentas") return { data: CUENTAS };
    if (ruta === "/api/v1/pqr/responsables") {
      return { data: [{ id: "u1", nombre: "Coordinadora Prueba" }, { id: "u2", nombre: "Otro Prueba" }] };
    }
    if (ruta === "/api/v1/envios/resolver") return resolver;
    if (ruta === "/api/v1/envios/{envio_id}") return { data: envios[opciones!.params.path!.envio_id] };
    if (ruta === "/api/v1/pqr") return { data: { total: pqrs.length, filas: pqrs } };
    return { data: {} };
  });
  POST.mockResolvedValue({ data: { id: "p9", numero: 12, plazo: { vence_en: "2027-01-19" } } });
});

function Ubicacion() {
  const l = useLocation();
  return <output data-testid="ubicacion">{`${l.pathname}${l.search}`}</output>;
}
function Detalle() {
  return <output data-testid="estado">{JSON.stringify(useLocation().state)}</output>;
}
const ubicacion = () => screen.getByTestId("ubicacion").textContent ?? "";

const montar = (ruta = "/consola/pqr/nueva?cuenta=c9") =>
  renderConConsulta(
    <>
      <Ubicacion />
      <Routes>
        <Route path="/consola/pqr/nueva" element={<NuevaPqr />} />
        <Route path="/consola/pqr/:id" element={<Detalle />} />
        <Route path="/consola/pqr" element={<p>Lista</p>} />
      </Routes>
    </>,
    { ruta },
  );
const CON_ENVIO = "/consola/pqr/nueva?envio=e1";

const pedidos = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta);
const cuerpo = () => POST.mock.calls.at(-1)![1].body;
const clave = (i: number) => POST.mock.calls[i]![1].params.header["Idempotency-Key"];

const campo = (nombre: string) => screen.getByRole("textbox", { name: nombre });
const fecha = () => screen.getByLabelText("Fecha en que se recibió");
const valor = () => screen.getByRole("textbox", { name: "Valor declarado" });
const marcar = (opcion: string) => userEvent.click(screen.getByRole("radio", { name: new RegExp(`^${opcion}`) }));
const registrar = () => userEvent.click(screen.getByRole("button", { name: "Registrar PQR" }));

async function elegir(selector: string, opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: selector }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

/** Quién la presenta y cuándo llegó; el responsable ya viene. */
async function completar() {
  await userEvent.type(campo("Qué pide o qué pasó"), "Pide saber del envío");
  await userEvent.type(campo("Nombre"), "Persona Prueba");
  await elegir("Quién es", "Destinatario");
  await userEvent.type(campo("Teléfono"), "3000000000");
  fireEvent.change(fecha(), { target: { value: "2026-12-20" } });
  await elegir("Canal", "WhatsApp");
  await screen.findByText("Coordinadora Prueba");
}

async function reclamoPorPerdida() {
  await marcar("Reclamo(?! de)");
  await elegir("Qué pasó", "Pérdida");
}

async function buscar(referencia: string) {
  await userEvent.clear(campo("Guía o referencia"));
  await userEvent.type(campo("Guía o referencia"), referencia);
  await userEvent.click(screen.getByRole("button", { name: "Buscar envío" }));
}

describe("Registrar PQR: al abrir", () => {
  it("nada viene marcado ni precargado, salvo el responsable, y no se pide ni envío ni PQR", async () => {
    montar();
    await screen.findByText("Coordinadora Prueba");
    for (const radio of screen.getAllByRole("radio")) expect(radio).not.toBeChecked();
    expect(fecha()).toHaveValue("");
    expect(fecha()).toHaveAttribute("max");
    for (const nombre of ["Qué pide o qué pasó", "Nombre", "Teléfono", "Correo", "Guía o referencia"]) {
      expect(campo(nombre)).toHaveValue("");
    }
    for (const nombre of ["Cuenta", "Quién es", "Canal"]) {
      expect(screen.getByRole("combobox", { name: nombre })).toHaveTextContent("Elige…");
    }
    expect(screen.queryByRole("combobox", { name: "Qué pasó" })).not.toBeInTheDocument();
    for (const ruta of ["/api/v1/envios/{envio_id}", "/api/v1/pqr", "/api/v1/envios/resolver"]) {
      expect(pedidos(ruta)).toHaveLength(0);
    }
    expect(screen.getByRole("heading", { name: "Envío (opcional)" })).toBeInTheDocument();
  });

  it("con ?envio= el envío ya viene elegido", async () => {
    montar(CON_ENVIO);
    expect(await screen.findByText("LUCG-000123")).toBeInTheDocument();
    expect(screen.getByText("En bodega")).toBeInTheDocument();
    expect(await screen.findByText("Tienda Uno")).toBeInTheDocument();
    expect(screen.queryByText(/Responde el aliado/)).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Cuenta" })).not.toBeInTheDocument();
  });
});

describe("Registrar PQR: faltas", () => {
  it("cada falta sale junto a su campo, el foco va a la primera y no hay petición", async () => {
    montar();
    await screen.findByText("Coordinadora Prueba");
    await registrar();
    for (const texto of [
      "Elige la clase.",
      "Escribe qué pide o qué pasó.",
      "Elige la cuenta o «No es de ninguna cuenta».",
      "Escribe el nombre.",
      "Elige quién es.",
      "Escribe un teléfono o un correo.",
      "Elige la fecha en que se recibió.",
      "Elige el canal.",
    ]) {
      expect(screen.getByText(texto)).toBeInTheDocument();
    }
    expect(screen.getAllByRole("radio")[0]).toHaveFocus();
    expect(campo("Nombre")).toHaveAccessibleDescription(expect.stringContaining("Escribe el nombre."));
    expect(POST).not.toHaveBeenCalled();
  });

  it("un reclamo pide qué pasó y el envío", async () => {
    montar();
    await completar();
    await marcar("Reclamo(?! de)");
    await registrar();
    expect(screen.getByText("Elige qué pasó.")).toBeInTheDocument();
    expect(screen.getByText("Busca y elige el envío del reclamo.")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Qué pasó" })).toHaveFocus();
    expect(screen.getByRole("heading", { name: "Envío" })).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("una fecha futura no sale", async () => {
    montar();
    await completar();
    await marcar("Queja");
    await elegir("Cuenta", "Tienda Uno");
    fireEvent.change(fecha(), { target: { value: "2999-01-01" } });
    await registrar();
    expect(screen.getByText("La fecha no puede ser posterior a hoy.")).toBeInTheDocument();
    expect(fecha()).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
  });
});

describe("Registrar PQR: valor declarado", () => {
  it("«120000.00» precarga «120000», es válido y viaja así", async () => {
    montar(CON_ENVIO);
    await completar();
    await reclamoPorPerdida();
    expect(valor()).toHaveValue("120000");
    await registrar();
    await waitFor(() => expect(cuerpo().valor_declarado).toBe("120000"));
    expect(cuerpo()).toMatchObject({ clase: "RECLAMO", motivo_reclamo: "PERDIDA", envio_id: "e1", cuenta_id: null });
  });

  it("«120000.50» se muestra y sin tocarlo viaja igual", async () => {
    envios.e1 = envio({ valor_declarado: "120000.50" });
    montar(CON_ENVIO);
    await completar();
    await reclamoPorPerdida();
    expect(valor()).toHaveValue("120000.50");
    await registrar();
    await waitFor(() => expect(cuerpo().valor_declarado).toBe("120000.50"));
  });

  it("si se edita, solo pesos enteros", async () => {
    envios.e1 = envio({ valor_declarado: "120000.50" });
    montar(CON_ENVIO);
    await completar();
    await reclamoPorPerdida();
    await userEvent.type(valor(), "1");
    await registrar();
    expect(screen.getByText("Escribe el valor en pesos, solo números.")).toBeInTheDocument();
    expect(valor()).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
    await userEvent.clear(valor());
    await userEvent.type(valor(), "90000");
    await registrar();
    await waitFor(() => expect(cuerpo().valor_declarado).toBe("90000"));
  });

  it("borrar lo precargado no es un error y viaja null; un refresco no lo repite", async () => {
    const { cliente } = montar(CON_ENVIO);
    await completar();
    await reclamoPorPerdida();
    await userEvent.clear(valor());
    envios.e1 = envio({ valor_declarado: "130000.00" });
    await act(() => cliente.invalidateQueries({ queryKey: ["envio"] }));
    expect(pedidos("/api/v1/envios/{envio_id}").length).toBeGreaterThan(1);
    expect(valor()).toHaveValue("");
    await registrar();
    await waitFor(() => expect(cuerpo().valor_declarado).toBeNull());
  });

  it("sin valor en el envío queda vacío", async () => {
    envios.e1 = envio({ valor_declarado: null });
    montar(CON_ENVIO);
    await screen.findByText("LUCG-000123");
    await reclamoPorPerdida();
    expect(valor()).toHaveValue("");
  });

  it("al quitar el envío se borra solo lo precargado", async () => {
    montar(CON_ENVIO);
    await screen.findByText("LUCG-000123");
    await reclamoPorPerdida();
    expect(valor()).toHaveValue("120000");
    await userEvent.click(screen.getByRole("button", { name: "Quitar el envío LUCG-000123" }));
    expect(valor()).toHaveValue("");
    await userEvent.type(valor(), "5000");
    await buscar("LUCG-000123");
    await screen.findByRole("button", { name: "Quitar el envío LUCG-000123" });
    expect(valor()).toHaveValue("5000");
    await userEvent.click(screen.getByRole("button", { name: "Quitar el envío LUCG-000123" }));
    expect(valor()).toHaveValue("5000");
  });

  it("«Qué pasó» y «Valor declarado» solo están en Reclamo y al cambiar de clase no viajan", async () => {
    montar(CON_ENVIO);
    await completar();
    await reclamoPorPerdida();
    await marcar("Queja");
    expect(screen.queryByRole("combobox", { name: "Qué pasó" })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Valor declarado" })).not.toBeInTheDocument();
    await registrar();
    await waitFor(() => expect(cuerpo()).toMatchObject({ clase: "QUEJA", motivo_reclamo: null }));
    expect(cuerpo().valor_declarado).toBeNull();
  });
});

describe("Registrar PQR: el envío", () => {
  it("encontrado: queda elegido, y de un aliado dice quién responde", async () => {
    envios.e1 = envio({ cuenta_id: "c2" });
    montar();
    await buscar("LUCG-000123");
    expect(await screen.findByText("Este envío es de Aliado Dos. Responde el aliado; LUCG le entrega la información.")).toBeInTheDocument();
    expect(pedidos("/api/v1/envios/resolver")[0]![1].params.query).toEqual({ ref: "LUCG-000123", cuenta_id: undefined });
    expect(screen.getByText("LUCG-000123")).toBeInTheDocument();
  });

  it("varios: se elige uno", async () => {
    envios.e2 = envio({ id: "e2", guia_lucg: "LUCG-000456" });
    resolver = {
      data: { resultado: "AMBIGUO", candidatos: [candidato("e1", "LUCG-000123"), candidato("e2", "LUCG-000456")] },
    };
    montar();
    await buscar("PED-1");
    expect(await screen.findByRole("button", { name: "Elegir el envío LUCG-000123" })).toBeInTheDocument();
    expect(pedidos("/api/v1/envios/{envio_id}")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Elegir el envío LUCG-000456" }));
    expect(await screen.findByRole("button", { name: "Quitar el envío LUCG-000456" })).toBeInTheDocument();
  });

  it("con teclado, el foco sigue al envío elegido y vuelve a la búsqueda al quitarlo (4.3, M-3)", async () => {
    montar();
    await userEvent.type(campo("Guía o referencia"), "LUCG-000123{Enter}");
    await waitFor(() => expect(screen.getByRole("button", { name: "Quitar el envío LUCG-000123" })).toHaveFocus());
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(campo("Guía o referencia")).toHaveFocus());
  });

  it("si ya se escribe en otro campo cuando llega la ficha, el foco no salta", async () => {
    const responder = GET.getMockImplementation()!;
    let llegar = () => {};
    const ficha = new Promise<void>((r) => (llegar = r));
    GET.mockImplementation(async (ruta: string, opciones) => {
      if (ruta === "/api/v1/envios/{envio_id}") await ficha;
      return responder(ruta, opciones);
    });
    montar();
    await userEvent.type(campo("Guía o referencia"), "LUCG-000123{Enter}");
    await screen.findByRole("button", { name: "Quitar" });
    await userEvent.click(campo("Nombre"));
    await act(async () => llegar());
    await screen.findByRole("button", { name: "Quitar el envío LUCG-000123" });
    expect(campo("Nombre")).toHaveFocus();
  });

  it("al elegir entre varios el foco pasa a «Quitar»; el envío precargado no lo roba", async () => {
    envios.e2 = envio({ id: "e2", guia_lucg: "LUCG-000456" });
    resolver = {
      data: { resultado: "AMBIGUO", candidatos: [candidato("e1", "LUCG-000123"), candidato("e2", "LUCG-000456")] },
    };
    const { unmount } = montar(CON_ENVIO);
    await screen.findByRole("button", { name: "Quitar el envío LUCG-000123" });
    expect(document.body).toHaveFocus();
    unmount();
    montar();
    await buscar("PED-1");
    await userEvent.click(await screen.findByRole("button", { name: "Elegir el envío LUCG-000456" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Quitar el envío LUCG-000456" })).toHaveFocus());
  });

  it("ninguno y fallo de red dicen cosas distintas, y «Buscar» repite", async () => {
    resolver = { error: { title: "NO_ENCONTRADO" }, response: { status: 404 } };
    montar();
    await buscar("NADA");
    expect(await screen.findByText("No encontramos un envío con esa referencia. Revisa que esté completa.")).toBeInTheDocument();
    resolver = { error: { title: "ERROR" }, response: { status: 500 } };
    await buscar("NADA-2");
    expect(await screen.findByText("No pudimos buscar el envío. Revisa la conexión y toca «Buscar» de nuevo.")).toBeInTheDocument();
    resolver = { data: { resultado: "ENCONTRADO", candidatos: [candidato("e1", "LUCG-000123")] } };
    await userEvent.click(screen.getByRole("button", { name: "Buscar envío" }));
    expect(await screen.findByRole("button", { name: "Quitar el envío LUCG-000123" })).toBeInTheDocument();
  });

  it("con PQR sin cerrar avisa la que vence primero, con enlace, y no impide registrar", async () => {
    pqrs = [
      { id: "p1", numero: 3 },
      { id: "p2", numero: 4 },
    ];
    montar("/consola/pqr/nueva?envio=e1&cuenta=c9");
    const aviso = await screen.findByText(/Este envío ya tiene la PQR N.º 3 sin cerrar/);
    expect(within(aviso).getByRole("link", { name: "PQR N.º 3" })).toHaveAttribute("href", "/consola/pqr/p1?cuenta=c9");
    expect(screen.queryByText(/N.º 4/)).not.toBeInTheDocument();
    expect(pedidos("/api/v1/pqr")[0]![1].params.query).toMatchObject({ envio_id: "e1", estado: "sin_cerrar" });
    await completar();
    await marcar("Petición");
    await registrar();
    await waitFor(() => expect(POST).toHaveBeenCalled());
  });
});

describe("Registrar PQR: guardar", () => {
  it("sin envío ni cuenta manda cuenta_id null y abre el detalle con su aviso, sin datos en la URL", async () => {
    montar();
    await completar();
    await marcar("Consulta de datos personales");
    await elegir("Cuenta", "No es de ninguna cuenta");
    await registrar();
    await waitFor(() => expect(ubicacion()).toBe("/consola/pqr/p9?cuenta=c9"));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/pqr");
    expect(cuerpo()).toEqual({
      clase: "CONSULTA_DATOS",
      motivo_reclamo: null,
      descripcion: "Pide saber del envío",
      valor_declarado: null,
      envio_id: null,
      cuenta_id: null,
      nombre: "Persona Prueba",
      relacion: "DESTINATARIO",
      telefono: "3000000000",
      correo: null,
      recibida_en: "2026-12-20",
      canal: "WHATSAPP",
      responsable_id: "u1",
    });
    expect(JSON.parse(screen.getByTestId("estado").textContent!)).toEqual({
      pqrRegistrada: { numero: 12, venceEn: "2027-01-19" },
    });
  });

  it("un fallo de red conserva todo y reintenta con la misma clave", async () => {
    POST.mockRejectedValueOnce(new TypeError("red"));
    montar();
    await completar();
    await marcar("Queja");
    await elegir("Cuenta", "Tienda Uno");
    await registrar();
    expect(await screen.findByText("No pudimos registrar la PQR. Revisa la conexión e inténtalo de nuevo.")).toBeInTheDocument();
    expect(campo("Nombre")).toHaveValue("Persona Prueba");
    expect(fecha()).toHaveValue("2026-12-20");
    await registrar();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(clave(1)).toBe(clave(0));
    expect(cuerpo().cuenta_id).toBe("c1");
  });

  it.each([
    [
      { title: "FECHA_FUTURA", detail: "La fecha no puede ser posterior a hoy", extra: { campo: "recibida_en" } },
      "Fecha en que se recibió",
      "La fecha no puede ser posterior a hoy.",
    ],
    [
      { detail: [{ type: "string_too_long", loc: ["body", "telefono"], msg: "El texto es demasiado largo" }] },
      "Teléfono",
      "El texto es demasiado largo",
    ],
    [{ title: "RESPONSABLE_INVALIDO" }, "Responsable", "Esa persona no puede ser responsable de una PQR. Elige otra."],
  ])("un 422 cae en su campo", async (error, etiqueta, texto) => {
    POST.mockResolvedValue({ error, response: { status: 422 } });
    montar();
    await completar();
    await marcar("Queja");
    await elegir("Cuenta", "Tienda Uno");
    await registrar();
    await waitFor(() => expect(screen.getByLabelText(etiqueta)).toHaveAccessibleDescription(expect.stringContaining(texto)));
    expect(screen.getByLabelText(etiqueta)).toHaveFocus();
  });
});
