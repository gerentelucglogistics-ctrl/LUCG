import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { textoMotivoFilaRelacion } from "../lib/textosRecepcion";
import { ResultadoCaptura } from "./FormularioCaptura";
import NuevoEnvio from "./NuevoEnvio";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const CAPTURAS = "/api/v1/capturas";

const CAPTURA = {
  id: "e1",
  guia_lucg: "LUCG-000777",
  relacion_id: "rc1",
  estado_operativo: "RECIBIDO_BODEGA",
  recibido: true,
  bultos: [
    { bulto_id: "b1", posicion: 1, total: 2, codigo_etiqueta: "LUCG-000777-1" },
    { bulto_id: "b2", posicion: 2, total: 2, codigo_etiqueta: "LUCG-000777-2" },
  ],
};

function responder(permisos = ["envios.capturar", "etiquetas.imprimir"]) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/relaciones/cuentas")
      return ok([
        { id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" },
        { id: "c2", nombre: "Mostrador", tipo: "OCASIONAL" },
      ]);
    return ok({});
  });
}

function rechazar(status: number, title: string) {
  POST.mockResolvedValue({ data: undefined, error: { title, detail: "Revisa los datos del envío" }, response: new Response(null, { status }) });
}

async function elegirCuenta(nombre: string) {
  await userEvent.click(await screen.findByRole("combobox", { name: "Cuenta" }));
  await userEvent.click(await screen.findByRole("option", { name: nombre }));
}

async function llenarObligatorios() {
  const bultos = screen.getByLabelText(/^Bultos/);
  await userEvent.clear(bultos);
  await userEvent.type(bultos, "2");
  await userEvent.type(screen.getByLabelText(/^Destinatario/), "Ana Pérez");
  await userEvent.type(screen.getByLabelText(/^Teléfono/), "3001234567");
  await userEvent.type(screen.getByLabelText(/^Dirección/), "Calle 1 # 2-3");
  await userEvent.type(screen.getByLabelText(/^Municipio/), "Apartadó");
}

const crear = () => screen.getByRole("button", { name: "Crear envío" });

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("NuevoEnvio", () => {
  it("una cuenta OCASIONAL pide remitente y una DIRECTO no", async () => {
    responder();
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    expect(screen.queryByLabelText("Nombre del remitente")).not.toBeInTheDocument();
    await elegirCuenta("Mostrador");
    expect(screen.getByLabelText("Nombre del remitente")).toBeInTheDocument();
    expect(screen.getByLabelText("Teléfono del remitente")).toBeInTheDocument();
  });

  it("«Crear envío» se habilita con la cuenta y los obligatorios; envía el cuerpo con Idempotency-Key y caja_aqui", async () => {
    responder();
    POST.mockResolvedValue(ok(CAPTURA));
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    expect(crear()).toBeDisabled();
    await llenarObligatorios();
    expect(crear()).toBeEnabled();
    await userEvent.type(screen.getByLabelText("Recaudo (opcional)"), "50000");
    await userEvent.click(crear());
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe(CAPTURAS);
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toMatchObject({
      cuenta_id: "c1",
      caja_aqui: true,
      bultos: 2,
      destinatario: "Ana Pérez",
      telefono: "3001234567",
      direccion: "Calle 1 # 2-3",
      municipio: "Apartadó",
      referencia: null,
      valor_declarado: null,
      recaudo: "50000",
      observaciones: null,
      remitente_nombre: null,
      remitente_telefono: null,
    });
    expect(opciones.body.hora_dispositivo).toEqual(expect.any(String));
  });

  it("desmarcar «La caja está aquí» manda caja_aqui false y el resultado dice que queda pendiente", async () => {
    responder();
    POST.mockResolvedValue(ok({ ...CAPTURA, recibido: false, estado_operativo: "GUIA_CREADA" }));
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(screen.getByRole("checkbox", { name: "La caja está aquí" }));
    await userEvent.click(crear());
    expect(await screen.findByText(/Pendiente de recibir: imprime las etiquetas/)).toBeInTheDocument();
    expect(POST.mock.calls[0][1].body.caja_aqui).toBe(false);
  });

  it("al crear muestra la guía, cada bulto con su código, «Recibido en bodega» e «Imprimir etiquetas» del envío", async () => {
    responder();
    POST.mockImplementation(async (ruta: string) => (ruta === CAPTURAS ? ok(CAPTURA) : ok(new Blob())));
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    expect(await screen.findByText("Envío creado: guía LUCG LUCG-000777")).toBeInTheDocument();
    expect(screen.getByText("Recibido en bodega.")).toBeInTheDocument();
    expect(screen.getByText("LUCG-000777-1")).toBeInTheDocument();
    expect(screen.getByText("LUCG-000777-2")).toBeInTheDocument();
    expect(screen.getByTestId("resultado-captura")).toHaveTextContent("Bulto 2 de 2");
    await userEvent.click(screen.getByRole("button", { name: "Imprimir etiquetas" }));
    await waitFor(() => expect(POST.mock.calls.some((c) => c[0] === "/api/v1/etiquetas")).toBe(true));
    const etiquetas = POST.mock.calls.find((c) => c[0] === "/api/v1/etiquetas")![1];
    expect(etiquetas.body).toEqual({ envio_id: "e1", a_pedido: false });
  });

  it("«Crear otro» vuelve al formulario vacío con una clave nueva", async () => {
    responder();
    POST.mockResolvedValue(ok(CAPTURA));
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    await userEvent.click(await screen.findByRole("button", { name: "Crear otro" }));
    expect(screen.getByLabelText(/^Destinatario/)).toHaveValue("");
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    const [primera, segunda] = POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(segunda).not.toBe(primera);
  });

  it("sin etiquetas.imprimir el resultado no ofrece imprimir", async () => {
    responder(["envios.capturar"]);
    POST.mockResolvedValue(ok(CAPTURA));
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    await screen.findByText("Envío creado: guía LUCG LUCG-000777");
    expect(screen.queryByRole("button", { name: "Imprimir etiquetas" })).not.toBeInTheDocument();
  });

  it.each([
    [422, "TELEFONO_INVALIDO", "El teléfono no es válido"],
    [422, "BULTOS_FUERA_DE_RANGO", "El número de bultos está fuera del rango permitido"],
    [409, "CUENTA_CON_CONECTOR", "La cuenta usa un conector: sus envíos y etiquetas llegan por el conector, no desde la consola."],
  ])("un %i %s muestra su texto y conserva el formulario", async (status, codigo, texto) => {
    responder();
    rechazar(status, codigo);
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.getByLabelText(/^Destinatario/)).toHaveValue("Ana Pérez");
  });

  it("si la API pide el remitente, el formulario muestra sus campos aunque la cuenta no sea OCASIONAL", async () => {
    responder();
    rechazar(422, "REMITENTE_OBLIGATORIO");
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    expect(await screen.findByText("Falta el remitente")).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre del remitente")).toBeInTheDocument();
  });

  it("el remitente que pidió la API no se oculta con otro rechazo", async () => {
    responder();
    rechazar(422, "REMITENTE_OBLIGATORIO");
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.click(crear());
    expect(await screen.findByText("Falta el remitente")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Nombre del remitente"), "Quien Envía");
    rechazar(422, "MUNICIPIO_DESCONOCIDO");
    await userEvent.click(crear());
    expect(await screen.findByText("El municipio no está en la cobertura de LUCG")).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre del remitente")).toHaveValue("Quien Envía");
  });

  it("al cambiar de cuenta se borra el remitente: no se envía oculto", async () => {
    responder();
    rechazar(422, "MUNICIPIO_DESCONOCIDO");
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Mostrador");
    await userEvent.type(screen.getByLabelText("Nombre del remitente"), "Quien Envía");
    await userEvent.type(screen.getByLabelText("Teléfono del remitente"), "3001112233");
    await elegirCuenta("Tienda Uno");
    expect(screen.queryByLabelText("Nombre del remitente")).not.toBeInTheDocument();
    await llenarObligatorios();
    await userEvent.click(crear());
    await waitFor(() => expect(POST).toHaveBeenCalledOnce());
    expect(POST.mock.calls[0]![1].body).toMatchObject({ cuenta_id: "c1", remitente_nombre: null, remitente_telefono: null });
    await elegirCuenta("Mostrador");
    expect(screen.getByLabelText("Nombre del remitente")).toHaveValue("");
  });

  it("sin conexión «Crear envío» queda deshabilitado", async () => {
    responder();
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    act(() => onlineManager.setOnline(false));
    expect(crear()).toBeDisabled();
  });
});

describe("peso y precio en «Nuevo envío» (5.1)", () => {
  const PESO = "Peso total (kg, opcional)";
  const precio = (extra: Record<string, unknown> = {}) => ({
    situacion: "CON_PRECIO",
    total: 11500,
    sin_peso: false,
    ...extra,
  });

  async function crearCon(respuesta: unknown, peso?: string) {
    responder();
    POST.mockResolvedValue(ok(respuesta));
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    if (peso) await userEvent.type(screen.getByLabelText(PESO), peso);
    await userEvent.click(crear());
    await screen.findByText("Envío creado: guía LUCG LUCG-000777");
  }

  it("el campo es opcional, dice su ayuda y «7,2» viaja tal cual", async () => {
    await crearCon(CAPTURA, "7,2");
    expect(POST.mock.calls[0]![1].body.peso).toBe("7,2");
  });

  it("vacío no se envía", async () => {
    responder();
    renderConConsulta(<NuevoEnvio />);
    expect(await screen.findByLabelText(PESO)).toHaveAccessibleDescription("El de todo el envío, con todos sus bultos.");
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    POST.mockResolvedValue(ok(CAPTURA));
    await userEvent.click(crear());
    await waitFor(() => expect(POST).toHaveBeenCalledOnce());
    expect(POST.mock.calls[0]![1].body).not.toHaveProperty("peso");
  });

  it("PESO_INVALIDO sale junto al campo y conserva lo escrito", async () => {
    responder();
    rechazar(422, "PESO_INVALIDO");
    renderConConsulta(<NuevoEnvio />);
    await elegirCuenta("Tienda Uno");
    await llenarObligatorios();
    await userEvent.type(screen.getByLabelText(PESO), "cero");
    await userEvent.click(crear());
    expect(await screen.findByText("El peso no es un número válido, mayor que 0")).toBeInTheDocument();
    expect(screen.getByLabelText(PESO)).toHaveAccessibleDescription(/Escribe un peso mayor que 0, por ejemplo 4,5\./);
    expect(screen.getByLabelText(PESO)).toHaveValue("cero");
  });

  it("PESO_INVALIDO tiene texto en el reporte por fila de la relación", () => {
    expect(textoMotivoFilaRelacion("PESO_INVALIDO")).toBe("El peso no es un número válido, mayor que 0");
  });

  it.each([
    [precio(), "Precio: $ 11.500, antes de impuestos", false],
    [precio({ sin_peso: true }), "Precio: $ 11.500, antes de impuestos", true],
    [precio({ situacion: "SIN_TARIFA", total: null }), "Este envío quedó sin tarifa. Se puede operar igual.", false],
  ])("con %o dice su línea", async (dado, linea, sinPeso) => {
    await crearCon({ ...CAPTURA, precio: dado });
    expect(screen.getByText(linea)).toBeInTheDocument();
    expect(screen.queryAllByText("Sin peso")).toHaveLength(sinPeso ? 1 : 0);
  });

  it.each([
    ["sin `precio`", CAPTURA],
    ["sin llegada aún", { ...CAPTURA, precio: precio({ situacion: "PRECIO_AL_LLEGAR", total: null }) }],
  ])("%s no hay línea de precio", async (_, respuesta) => {
    await crearCon(respuesta);
    expect(screen.getByTestId("resultado-captura")).not.toHaveTextContent(/Precio|tarifa/);
  });

  it("el resultado compartido con el sobrante nunca dice el precio", () => {
    renderConConsulta(<ResultadoCaptura captura={{ ...CAPTURA, precio: precio() } as never} puedeImprimir={false} />);
    expect(screen.getByTestId("resultado-captura")).not.toHaveTextContent(/Precio|tarifa|\$/);
  });
});
