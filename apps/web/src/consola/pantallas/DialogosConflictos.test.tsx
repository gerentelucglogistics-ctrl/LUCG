import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DialogoAplicar, DialogoDescartar } from "./DialogosConflictos";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const CONFLICTO = { id: "k1", guia: "LUCG-0001" };
const BULTOS = [
  { bulto_id: "b1", codigo_mostrado: "LUCG-0001-1", estado: "EN_RUTA" },
  { bulto_id: "b2", codigo_mostrado: "LUCG-0001-2", estado: "ENTREGADO" },
];
const AVISO_B2 = { bulto_id: "b2", codigo: "YA_ENTREGADO", estado: "ENTREGADO" };

const ok = (extra: Record<string, unknown> = {}) => ({
  data: {
    conflicto_id: "k1",
    estado: "APLICADO",
    accion: "APLICAR",
    bultos: [],
    avisos: [],
    recaudo_cobrado: false,
    aviso_recaudo: null,
    ...extra,
  },
  response: new Response(),
});
const rechazo = (title: string, status = 409, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...extra },
  response: new Response(null, { status }),
});

let alCerrar = vi.fn();
let alResolver = vi.fn();
const props = () => ({ conflicto: CONFLICTO, abierto: true, alCerrar, alResolver });

const llamadas = () => POST.mock.calls.filter((c) => c[0] === "/api/v1/conflictos/{conflicto_id}/resolucion");
const claves = () => llamadas().map((c) => c[1].params.header["Idempotency-Key"]);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  GET.mockResolvedValue({ data: { id: "k1", guia: "LUCG-0001", bultos: BULTOS, avisos: [AVISO_B2] } });
  alCerrar = vi.fn();
  alResolver = vi.fn();
  act(() => onlineManager.setOnline(true));
});

afterEach(() => act(() => onlineManager.setOnline(true)));

describe("DialogoAplicar (D-05)", () => {
  it("sin motivo muestra el error junto al campo y no llama a la API; solo espacios cuenta como vacío", async () => {
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    const campo = within(dialogo).getByLabelText("Motivo");
    expect(campo).toHaveAttribute("maxlength", "500");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    expect(within(dialogo).getByText("Escribe el motivo.")).toBeInTheDocument();
    await userEvent.type(campo, "   ");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    expect(within(dialogo).getByText("Escribe el motivo.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("con motivo manda APLICAR con el motivo y una Idempotency-Key, y entrega el éxito", async () => {
    POST.mockResolvedValue(ok());
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "  El cliente confirmó que recibió  ");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    const [[ruta, opciones]] = llamadas();
    expect(ruta).toBe("/api/v1/conflictos/{conflicto_id}/resolucion");
    expect(opciones.params.path).toEqual({ conflicto_id: "k1" });
    expect(opciones.body).toEqual({ accion: "APLICAR", motivo: "El cliente confirmó que recibió" });
    expect(opciones.params.header["Idempotency-Key"]).toEqual(expect.any(String));
    expect(alResolver).toHaveBeenCalledWith(["Se aplicó la entrega del envío LUCG-0001."]);
  });

  it("dos intentos seguidos con el mismo motivo envían la misma clave; otro motivo es otra intención", async () => {
    POST.mockResolvedValueOnce(rechazo("ERROR", 500)).mockResolvedValueOnce(rechazo("ERROR", 500)).mockResolvedValue(ok());
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    const boton = within(dialogo).getByRole("button", { name: "Aplicar" });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Confirmado por teléfono");
    await userEvent.click(boton);
    await within(dialogo).findByText(/No pudimos registrar la decisión/);
    await userEvent.click(boton);
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), " hoy");
    await userEvent.click(boton);
    const [primera, segunda, tercera] = claves();
    expect(segunda).toBe(primera);
    expect(tercera).not.toBe(primera);
  });

  it("muestra los avisos por bulto de la API antes del botón", async () => {
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    const aviso = await within(dialogo).findByText("El bulto LUCG-0001-2 ya está entregado: no se vuelve a entregar.");
    expect(aviso).toBeInTheDocument();
    const boton = within(dialogo).getByRole("button", { name: "Aplicar" });
    expect(aviso.compareDocumentPosition(boton) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(GET.mock.calls[0]![1].params.path).toEqual({ conflicto_id: "k1" });
  });

  it("el éxito lleva los bultos que no cambiaron y el aviso de recaudo tal cual lo da la API", async () => {
    POST.mockResolvedValue(ok({ avisos: [AVISO_B2], aviso_recaudo: "El cobro de $ 45.000 ya estaba registrado: no se cobra otra vez." }));
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    await within(dialogo).findByText(/LUCG-0001-2 ya está entregado/);
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Confirmado");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    expect(alResolver).toHaveBeenCalledWith([
      "Se aplicó la entrega del envío LUCG-0001.",
      "El bulto LUCG-0001-2 ya está entregado: no se vuelve a entregar.",
      "El cobro de $ 45.000 ya estaba registrado: no se cobra otra vez.",
    ]);
  });

  it.each([
    ["CONFLICTO_RESUELTO", "Este conflicto ya fue resuelto. Revisa la bandeja."],
    ["NADA_QUE_APLICAR", "Todos los bultos ya están entregados: no hay nada que aplicar. Descarta el conflicto."],
    ["NO_APLICABLE", "Solo una entrega se puede aplicar. Este conflicto solo se puede descartar."],
  ])("409 %s se muestra en palabras simples y el diálogo sigue abierto", async (codigo, texto) => {
    POST.mockResolvedValue(rechazo(codigo));
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Confirmado");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    expect(await within(dialogo).findByText(texto)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(alResolver).not.toHaveBeenCalled();
    expect(alCerrar).not.toHaveBeenCalled();
  });

  it("un 422 del motivo se muestra junto al campo", async () => {
    POST.mockResolvedValue(
      rechazo("VALIDACION", 422, { detail: [{ loc: ["body", "motivo"], msg: "El motivo no puede ir vacío." }] }),
    );
    renderConConsulta(<DialogoAplicar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "x");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Aplicar" }));
    expect(await within(dialogo).findByText("El motivo no puede ir vacío.")).toBeInTheDocument();
    expect(within(dialogo).getByLabelText("Motivo")).toHaveAttribute("aria-invalid", "true");
  });
});

describe("DialogoDescartar (D-05)", () => {
  it("con motivo manda DESCARTAR y no muestra los avisos de aplicar", async () => {
    POST.mockResolvedValue(ok({ estado: "DESCARTADO", accion: "DESCARTAR" }));
    renderConConsulta(<DialogoDescartar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    expect(dialogo).toHaveTextContent("Lo que subió el teléfono para el envío LUCG-0001 no cambia el envío.");
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Ya se entregó por otra ruta");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Descartar" }));
    expect(llamadas()[0]![1].body).toEqual({ accion: "DESCARTAR", motivo: "Ya se entregó por otra ruta" });
    expect(alResolver).toHaveBeenCalledWith(["Se descartó el conflicto del envío LUCG-0001."]);
    expect(screen.queryByText(/ya está entregado: no se vuelve a entregar/)).not.toBeInTheDocument();
  });

  it("sin red muestra el aviso, no deja enviar y «Cancelar» cierra", async () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(<DialogoDescartar {...props()} />);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByText("Resolver conflictos necesita conexión.")).toBeInTheDocument();
    expect(within(dialogo).getByRole("button", { name: "Descartar" })).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Sin red");
    expect(POST).not.toHaveBeenCalled();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cancelar" }));
    expect(alCerrar).toHaveBeenCalled();
  });

  it("cerrado no monta nada", () => {
    renderConConsulta(<DialogoDescartar {...props()} abierto={false} />);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
