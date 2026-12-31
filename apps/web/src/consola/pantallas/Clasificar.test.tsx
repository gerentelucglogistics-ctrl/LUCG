import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorApi } from "../lib/errores";
import { renderConConsulta } from "../lib/prueba";
import Clasificar from "./Clasificar";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

let lectorCamara: ((r: { texto: string; ms: number }) => void) | undefined;
vi.mock("../lib/escaner", () => ({
  iniciarEscaneo: vi.fn(async (_v: HTMLVideoElement, alLeer: (r: { texto: string; ms: number }) => void) => {
    lectorCamara = alLeer;
    return () => undefined;
  }),
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;
const LEER = "/api/v1/bodega/clasificacion/lecturas";
const CLASIFICAR = "/api/v1/bodega/clasificaciones";
const ZONAS = [
  { id: "z1", codigo: "APA-N", nombre: "Apartadó norte", municipio_codigo: "05045" },
  { id: "z2", codigo: "TUR", nombre: "Turbo", municipio_codigo: "05837" },
];

function leida(resultado: string, extra: object = {}) {
  return {
    resultado,
    bulto_id: "b1",
    envio_id: "e1",
    guia_lucg: "LUCG-000123",
    codigo_mostrado: "LUCG-000123-1",
    posicion: "1 de 2",
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    municipio_codigo: "05045",
    municipio: "Apartadó",
    estado_bulto: "RECIBIDO_BODEGA",
    estado_envio: "RECIBIDO_BODEGA",
    zona_propuesta: ZONAS[0],
    requiere_confirmar_diferencia: false,
    aviso_envio_con_diferencia: false,
    retenible: true,
    candidatos: [],
    ...extra,
  };
}

const CLASIFICADO = {
  evento_id: "ev1",
  bulto_id: "b1",
  envio_id: "e1",
  estado_bulto: "DISPONIBLE_ASIGNACION",
  estado_envio: "RECIBIDO_BODEGA",
  zona: ZONAS[0],
  clasificados: 1,
  total_bultos: 2,
};

function responder(permisos: string[] = ["envios.clasificar"]) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/bodega/zonas") return ok(ZONAS);
    if (ruta === "/api/v1/bodega/motivos-bloqueo") return ok([{ codigo: "RETENIDO_POR_CUENTA", nombre: "Retenido por la cuenta", seleccionable: true }]);
    return ok({});
  });
}

/** Respuestas de POST por ruta, en orden; un `Error` se lanza. */
function postear(porRuta: Record<string, unknown[]>) {
  const colas = Object.fromEntries(Object.entries(porRuta).map(([k, v]) => [k, [...v]]));
  POST.mockImplementation(async (ruta: string) => {
    const r = colas[ruta]?.shift();
    if (r instanceof Error) throw r;
    return ok(r ?? {});
  });
}

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);

async function abrir() {
  renderConConsulta(<Clasificar />);
  return screen.findByLabelText("Código del bulto o guía");
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  lectorCamara = undefined;
});
afterEach(() => {
  vi.useRealTimers();
  act(() => onlineManager.setOnline(true));
});

describe("Clasificar", () => {
  it("avisa cuando la API eligió el bulto por la guía y pide la etiqueta LUCG (HI-01)", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO", { elegido_por_guia: true }), leida("IDENTIFICADO")] });
    const campo = await abrir();
    await userEvent.type(campo, "LUCG-000123{Enter}");
    expect(
      await screen.findByText("Bulto 1 de 2 elegido por la guía: imprima la etiqueta LUCG para distinguir las cajas."),
    ).toBeInTheDocument();
    await userEvent.type(campo, "LUCG-000123-01{Enter}");
    await waitFor(() => expect(llamadas(LEER)).toHaveLength(2));
    await waitFor(() => expect(screen.queryByText(/elegido por la guía/)).not.toBeInTheDocument());
  });

  it("muestra la tarjeta con la zona propuesta preseleccionada; Enter confirma y muestra el avance", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO")], [CLASIFICAR]: [CLASIFICADO] });
    const campo = await abrir();
    await userEvent.type(campo, "LUCG-000123-1{Enter}");
    expect(await screen.findByText("Bulto 1 de 2")).toBeInTheDocument();
    expect(screen.getByText("Tienda Uno")).toBeInTheDocument();
    expect(screen.getByText("Apartadó")).toBeInTheDocument();
    expect(screen.getAllByText("Recibido en bodega")).toHaveLength(2);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Zona" })).toHaveTextContent("Apartadó norte"));
    const [lectura] = llamadas(LEER);
    expect(lectura.body.codigo).toBe("LUCG-000123-1");
    // Enter con el campo vacío confirma la zona del bulto en pantalla.
    await userEvent.type(campo, "{Enter}");
    await waitFor(() => expect(llamadas(CLASIFICAR)).toHaveLength(1));
    const [clasificacion] = llamadas(CLASIFICAR);
    expect(clasificacion.body).toMatchObject({ bulto_id: "b1", zona_id: "z1", confirma_diferencia: false });
    expect(clasificacion.body.hora_dispositivo).toBe(lectura.body.hora_dispositivo);
    expect(clasificacion.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(await screen.findByText("Clasificado en Apartadó norte.")).toBeInTheDocument();
    expect(screen.getByText("1 de 2 bultos clasificados")).toBeInTheDocument();
    expect(screen.getByText(/Bulto: Disponible para asignación · Envío: Recibido en bodega/)).toBeInTheDocument();
    const ultimas = screen.getByRole("heading", { name: "Últimas clasificaciones" }).parentElement!;
    expect(within(ultimas).getByText("LUCG-000123")).toBeInTheDocument();
    expect(within(ultimas).getByText("Apartadó norte")).toBeInTheDocument();
  });

  it("sin zona propuesta el selector queda vacío y «Confirmar zona» deshabilitado hasta elegir", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO", { zona_propuesta: null })], [CLASIFICAR]: [{ ...CLASIFICADO, zona: ZONAS[1] }] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    const confirmar = await screen.findByRole("button", { name: "Confirmar zona" });
    expect(confirmar).toBeDisabled();
    await userEvent.click(screen.getByRole("combobox", { name: "Zona" }));
    await userEvent.click(await screen.findByRole("option", { name: "Turbo" }));
    expect(confirmar).toBeEnabled();
    await userEvent.click(confirmar);
    await waitFor(() => expect(llamadas(CLASIFICAR)).toHaveLength(1));
    expect(llamadas(CLASIFICAR)[0].body.zona_id).toBe("z2");
  });

  it("con diferencia de recepción exige la casilla antes de confirmar y la manda", async () => {
    responder();
    postear({
      [LEER]: [leida("IDENTIFICADO", { requiere_confirmar_diferencia: true, estado_bulto: "CON_DIFERENCIA_RECEPCION" })],
      [CLASIFICAR]: [CLASIFICADO],
    });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    expect(await screen.findByText("Este bulto tiene diferencia de recepción.")).toBeInTheDocument();
    const confirmar = screen.getByRole("button", { name: "Confirmar zona" });
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Zona" })).toHaveTextContent("Apartadó norte"));
    expect(confirmar).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "Confirmo que se clasifica con la diferencia" }));
    expect(confirmar).toBeEnabled();
    await userEvent.click(confirmar);
    await waitFor(() => expect(llamadas(CLASIFICAR)).toHaveLength(1));
    expect(llamadas(CLASIFICAR)[0].body.confirma_diferencia).toBe(true);
  });

  it("AMBIGUO lista los candidatos y ofrece la etiqueta LUCG solo al que la admite", async () => {
    responder(["envios.clasificar", "etiquetas.imprimir"]);
    const candidatos = [
      { bulto_id: "b1", envio_id: "e1", guia_lucg: "LUCG-1", cuenta_id: "c1", cuenta: "Tienda Uno", posicion: 1, admite_etiqueta: true },
      { bulto_id: "b2", envio_id: "e2", guia_lucg: "LUCG-2", cuenta_id: "c2", cuenta: "IMILE", posicion: 1, admite_etiqueta: false },
    ];
    postear({ [LEER]: [leida("AMBIGUO", { bulto_id: null, envio_id: null, candidatos })] });
    const campo = await abrir();
    await userEvent.type(campo, "PED-9{Enter}");
    expect(await screen.findByText("Imprima la etiqueta LUCG y léala.")).toBeInTheDocument();
    expect(screen.getByText("LUCG-1")).toBeInTheDocument();
    expect(screen.getByText("LUCG-2")).toBeInTheDocument();
    const botones = screen.getAllByRole("button", { name: /Imprimir etiqueta LUCG/ });
    expect(botones).toHaveLength(1);
    expect(botones[0]).toHaveAccessibleName(/LUCG-1/);
    // La pantalla nunca elige: no hay «Confirmar zona» ni selector.
    expect(screen.queryByRole("button", { name: "Confirmar zona" })).not.toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Zona" })).not.toBeInTheDocument();
  });

  it("AMBIGUO sin candidatos que admitan etiqueta (IMILE) pide leer el rótulo y no ofrece imprimir", async () => {
    responder(["envios.clasificar", "etiquetas.imprimir"]);
    const candidatos = [
      { bulto_id: "b2", envio_id: "e2", guia_lucg: "LUCG-2", cuenta_id: "c2", cuenta: "IMILE", posicion: null, admite_etiqueta: false },
      { bulto_id: "b3", envio_id: "e3", guia_lucg: "LUCG-3", cuenta_id: "c2", cuenta: "IMILE", posicion: null, admite_etiqueta: false },
    ];
    postear({ [LEER]: [leida("AMBIGUO", { bulto_id: null, envio_id: null, candidatos })] });
    const campo = await abrir();
    await userEvent.type(campo, "IM-1{Enter}");
    expect(await screen.findByText("Lea el rótulo de la caja.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Imprimir etiqueta LUCG/ })).not.toBeInTheDocument();
  });

  it("LEER_CODIGO_BULTO pide leer el rótulo de la caja", async () => {
    responder();
    postear({ [LEER]: [leida("LEER_CODIGO_BULTO", { bulto_id: null })] });
    const campo = await abrir();
    await userEvent.type(campo, "LUCG-000123{Enter}");
    expect(await screen.findByText("Lea el rótulo de la caja.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirmar zona" })).not.toBeInTheDocument();
  });

  it("NO_CLASIFICABLE muestra el estado y «Retener» abre el diálogo con el envío", async () => {
    responder(["envios.clasificar", "envios.bloquear"]);
    postear({ [LEER]: [leida("NO_CLASIFICABLE", { estado_bulto: "ASIGNADO", zona_propuesta: null })] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    expect(await screen.findByText("El bulto no se puede clasificar en su estado actual.")).toBeInTheDocument();
    expect(screen.getByText("Asignado al repartidor")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retener" }));
    expect(await screen.findByRole("dialog", { name: "Retener envío" })).toBeInTheDocument();
  });

  it("sin envios.bloquear no se ofrece «Retener»", async () => {
    responder();
    postear({ [LEER]: [leida("NO_CLASIFICABLE", { estado_bulto: "ASIGNADO" })] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    await screen.findByText("El bulto no se puede clasificar en su estado actual.");
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("button", { name: "Retener" })).not.toBeInTheDocument();
  });

  it("YA_CLASIFICADO y NO_ENCONTRADO muestran su texto", async () => {
    responder();
    postear({ [LEER]: [leida("YA_CLASIFICADO"), leida("NO_ENCONTRADO", { bulto_id: null })] });
    const campo = await abrir();
    await userEvent.type(campo, "A{Enter}");
    expect(await screen.findByText("El bulto ya está clasificado.")).toBeInTheDocument();
    await userEvent.type(campo, "B{Enter}");
    expect(await screen.findByText("No encontramos ningún bulto con ese código.")).toBeInTheDocument();
    expect(screen.getByText("Código leído: B")).toBeInTheDocument();
  });

  it("si clasificar falla, «Confirmar zona» reintenta con la misma clave y la misma hora", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO")], [CLASIFICAR]: [new TypeError("Failed to fetch"), CLASIFICADO] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    const confirmar = await screen.findByRole("button", { name: "Confirmar zona" });
    await waitFor(() => expect(confirmar).toBeEnabled());
    await userEvent.click(confirmar);
    expect(await screen.findByText(/No pudimos clasificar el bulto/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar zona" }));
    await waitFor(() => expect(llamadas(CLASIFICAR)).toHaveLength(2));
    const [primera, segunda] = llamadas(CLASIFICAR);
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
    expect(segunda.body).toEqual(primera.body);
    expect(await screen.findByText("Clasificado en Apartadó norte.")).toBeInTheDocument();
  });

  it("un rechazo de la API muestra el texto de su código", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO")], [CLASIFICAR]: [new ErrorApi(409, "ZONA_DISTINTA")] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    const confirmar = await screen.findByRole("button", { name: "Confirmar zona" });
    await waitFor(() => expect(confirmar).toBeEnabled());
    await userEvent.click(confirmar);
    expect(await screen.findByText(/El envío ya tiene otra zona/)).toBeInTheDocument();
  });

  it("si leer falla, «Reintentar» vuelve a consultar el mismo código", async () => {
    responder();
    postear({ [LEER]: [new TypeError("Failed to fetch"), leida("IDENTIFICADO")] });
    const campo = await abrir();
    await userEvent.type(campo, "C-9{Enter}");
    await userEvent.click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Bulto 1 de 2")).toBeInTheDocument();
    const [primera, segunda] = llamadas(LEER);
    expect(segunda.body).toEqual(primera.body);
  });

  it("la cámara lee y sus lecturas se ignoran con el diálogo de retener abierto", async () => {
    responder(["envios.clasificar", "envios.bloquear"]);
    postear({ [LEER]: [leida("IDENTIFICADO")] });
    await abrir();
    await userEvent.click(screen.getByRole("button", { name: "Usar cámara" }));
    await waitFor(() => expect(lectorCamara).toBeDefined());
    act(() => lectorCamara!({ texto: "CAM-1", ms: 0 }));
    expect(await screen.findByText("Bulto 1 de 2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Retener" }));
    await screen.findByRole("dialog", { name: "Retener envío" });
    act(() => lectorCamara!({ texto: "CAM-2", ms: 0 }));
    expect(llamadas(LEER)).toHaveLength(1);
  });

  it("sin conexión el lector y los botones se deshabilitan con aviso", async () => {
    responder();
    const campo = await abrir();
    act(() => onlineManager.setOnline(false));
    expect(campo).toBeDisabled();
    expect(screen.getByRole("button", { name: "Usar cámara" })).toBeDisabled();
    expect(screen.getByText(/La clasificación necesita conexión/)).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  const PESOS = "/api/v1/bodega/pesos";
  const conPeso = { total_bultos: 2, peso_kg: "4.000", peso_origen: "DECLARADO", puede_corregir_peso: true };
  const corregido = { envio_id: "e1", guia_lucg: "LUCG-000123", peso_kg: "7.200", precio: null };
  const botonPeso = () => screen.findByRole("button", { name: "Corregir peso de la guía LUCG-000123" });

  it("muestra «Peso del envío» y ofrece «Corregir peso» después de «Retener», solo si la API lo permite", async () => {
    responder(["envios.clasificar", "envios.bloquear"]);
    postear({ [LEER]: [leida("IDENTIFICADO", conPeso), leida("IDENTIFICADO")] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    const boton = await botonPeso();
    expect(screen.getByText("Peso del envío").nextElementSibling).toHaveTextContent("4 kg · declarado");
    const retener = screen.getByRole("button", { name: "Retener" });
    expect(retener.compareDocumentPosition(boton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await userEvent.type(campo, "Y{Enter}");
    await waitFor(() => expect(screen.getByText("Peso del envío").nextElementSibling).toHaveTextContent("Sin peso registrado"));
    expect(screen.queryByRole("button", { name: /Corregir peso/ })).not.toBeInTheDocument();
  });

  it("al guardar el peso vuelve al campo del código, con la lectura en pantalla y el peso nuevo", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO", conPeso)], [PESOS]: [corregido] });
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    await userEvent.click(await botonPeso());
    expect(screen.getByText("Pesa los 2 bultos juntos o suma sus pesos.")).toBeInTheDocument();
    const peso = screen.getByRole("textbox", { name: "Peso total (kg)" });
    await userEvent.clear(peso);
    await userEvent.type(peso, "7,2");
    await userEvent.click(screen.getByRole("button", { name: "Guardar peso" }));
    expect(await screen.findByText("Peso guardado: 7,2 kg.")).toBeInTheDocument();
    await waitFor(() => expect(campo).toHaveFocus());
    expect(screen.getByText("Peso del envío").nextElementSibling).toHaveTextContent("7,2 kg");
    expect(screen.getByRole("button", { name: "Confirmar zona" })).toBeInTheDocument();
    expect(llamadas(LEER)).toHaveLength(1);
    expect(llamadas(PESOS)[0].body).toEqual({ envio_id: "e1", peso: "7,2" });
  });

  it("mientras se confirma la zona no deja abrir «Corregir peso» ni «Retener»", async () => {
    responder(["envios.clasificar", "envios.bloquear"]);
    POST.mockImplementation((ruta: string) =>
      ruta === LEER ? Promise.resolve(ok(leida("IDENTIFICADO", conPeso))) : new Promise(() => {}),
    );
    const campo = await abrir();
    await userEvent.type(campo, "X{Enter}");
    const boton = await botonPeso();
    expect(boton).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Confirmar zona" }));
    await waitFor(() => expect(boton).toBeDisabled());
    expect(screen.getByRole("button", { name: "Retener" })).toBeDisabled();
  });

  it("con el diálogo de peso abierto, ni la cámara ni el lector clasifican otro bulto (T-5.1-51)", async () => {
    responder();
    postear({ [LEER]: [leida("IDENTIFICADO", conPeso)] });
    const campo = await abrir();
    await userEvent.click(screen.getByRole("button", { name: "Usar cámara" }));
    await waitFor(() => expect(lectorCamara).toBeDefined());
    act(() => lectorCamara!({ texto: "CAM-1", ms: 0 }));
    const boton = await botonPeso();
    await userEvent.click(boton);
    act(() => lectorCamara!({ texto: "CAM-2", ms: 0 }));
    // El lector de mano escribe donde está el foco: dentro del diálogo.
    await userEvent.keyboard("LUCG-000999-1{Enter}");
    expect(campo).toHaveValue("");
    expect(llamadas(LEER)).toHaveLength(1);
    expect(llamadas(CLASIFICAR)).toHaveLength(0);
    expect(llamadas(PESOS)).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(boton).toHaveFocus());
  });
});
