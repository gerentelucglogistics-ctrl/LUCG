import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { PqrDetalle } from "../lib/consultas";
import { renderConConsulta } from "../lib/prueba";
import { DialogoCorregir, DialogoResponsable } from "./DialogosPqr";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const ficha = (extra: Record<string, unknown> = {}) =>
  ({
    id: "p1",
    numero: 12,
    estado: "ABIERTA",
    version: 1,
    clase: "PETICION",
    motivo_reclamo: null,
    valor_declarado: null,
    recibida_en: "2026-12-20",
    inicio_plazo: "2026-12-20",
    responsable: { id: "u1", nombre: "Coordinadora Prueba" },
    cuenta_id: "c1",
    envio: null,
    ...extra,
  }) as unknown as PqrDetalle;

const reclamo = (valor: string | null) =>
  ficha({ clase: "RECLAMO", motivo_reclamo: "PERDIDA", valor_declarado: valor, envio: { id: "e1" } });

const CORREGIDA = { data: { plazo: { vence_en: "2027-01-20" }, responsable: { nombre: "Otro Prueba" } } };
const rechazo = (title: string, status = 409) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

let alCerrar = vi.fn();
let alHecho = vi.fn();

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  alCerrar = vi.fn();
  alHecho = vi.fn();
  act(() => onlineManager.setOnline(true));
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [{ id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" }] };
    if (ruta === "/api/v1/pqr/responsables") {
      return { data: [{ id: "u1", nombre: "Coordinadora Prueba" }, { id: "u2", nombre: "Otro Prueba" }] };
    }
    if (ruta === "/api/v1/envios/{envio_id}") {
      return {
        data: {
          id: "e1",
          guia_lucg: "LUCG-000123",
          cuenta_id: "c1",
          estado_nombre: "En bodega",
          grupo_panel: "en-inventario",
          valor_declarado: "999999.00",
        },
      };
    }
    if (ruta === "/api/v1/pqr") return { data: { total: 1, filas: [{ id: "p1", numero: 12 }] } };
    return { data: {} };
  });
  POST.mockResolvedValue(CORREGIDA);
});

afterEach(() => act(() => onlineManager.setOnline(true)));

const corregir = (pqr: PqrDetalle) =>
  renderConConsulta(<DialogoCorregir pqr={pqr} alCerrar={alCerrar} alHecho={alHecho} />);

const dialogo = () => within(screen.getByRole("dialog"));
const fecha = (nombre = "Fecha en que se recibió") => dialogo().getByLabelText(nombre);
const motivo = () => dialogo().getByRole("textbox", { name: "Motivo" });
const valor = () => dialogo().getByRole("textbox", { name: "Valor declarado" });
const escribirMotivo = (texto = "Estaba mal escrita") => fireEvent.change(motivo(), { target: { value: texto } });
const guardar = () => userEvent.click(dialogo().getByRole("button", { name: "Guardar corrección" }));
const cuerpo = () => POST.mock.calls.at(-1)![1].body;
const claves = () => POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);

describe("DialogoCorregir (D-02)", () => {
  it("abre con los datos actuales, exige motivo de 10 caracteres y al guardar dice la fecha nueva", async () => {
    corregir(ficha());
    expect(screen.getByRole("dialog")).toHaveAccessibleDescription(
      "Cambiar la clase o la fecha recalcula el plazo. Lo anterior queda en el historial.",
    );
    expect(dialogo().getByRole("radio", { name: /^Petición/ })).toBeChecked();
    expect(fecha()).toHaveValue("2026-12-20");
    expect(await dialogo().findByText("Tienda Uno")).toBeInTheDocument();
    escribirMotivo("muy corto");
    await guardar();
    expect(dialogo().getByText("Escribe al menos 10 caracteres.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    escribirMotivo();
    fireEvent.change(fecha(), { target: { value: "2026-12-18" } });
    await guardar();
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Datos corregidos. Se responde hasta el 20 ene 2027."));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/pqr/{pqr_id}/correccion");
    expect(cuerpo()).toEqual({
      version: 1,
      motivo: "Estaba mal escrita",
      clase: "PETICION",
      motivo_reclamo: null,
      valor_declarado: null,
      envio_id: null,
      cuenta_id: "c1",
      fecha: "2026-12-18",
    });
  });

  it("en una reabierta se corrige la fecha del recurso y la etiqueta lo dice", () => {
    corregir(ficha({ estado: "REABIERTA", inicio_plazo: "2026-12-23" }));
    expect(fecha("Fecha en que recurrió")).toHaveValue("2026-12-23");
    expect(dialogo().queryByLabelText("Fecha en que se recibió")).not.toBeInTheDocument();
  });

  it.each([
    ["120000.00", "120000"],
    ["120000.50", "120000.50"],
  ])("con valor %s el campo abre con «%s», es válido y corregir solo la fecha no lo cambia", async (de, campo) => {
    corregir(reclamo(de));
    expect(valor()).toHaveValue(campo);
    escribirMotivo();
    fireEvent.change(fecha(), { target: { value: "2026-12-18" } });
    await guardar();
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    expect(cuerpo()).toMatchObject({ valor_declarado: campo, envio_id: "e1", motivo_reclamo: "PERDIDA" });
  });

  it("borrar el valor lo guarda como null, sin error en el campo", async () => {
    corregir(reclamo("120000.00"));
    await userEvent.clear(valor());
    escribirMotivo();
    await guardar();
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    expect(cuerpo().valor_declarado).toBeNull();
    expect(dialogo().queryByText("Escribe el valor en pesos, solo números.")).not.toBeInTheDocument();
  });

  it("el envío elegido no avisa de su propia PQR ni precarga el valor del envío", async () => {
    corregir(reclamo(null));
    expect(await dialogo().findByText("LUCG-000123")).toBeInTheDocument();
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/pqr")).toBe(true));
    expect(dialogo().queryByText(/Este envío ya tiene la PQR/)).not.toBeInTheDocument();
    expect(valor()).toHaveValue("");
  });

  it("pasar a Reclamo sin envío: falta en «Envío»", async () => {
    corregir(ficha());
    await userEvent.click(dialogo().getByRole("radio", { name: /^Reclamo(?! de)/ }));
    escribirMotivo();
    await guardar();
    expect(dialogo().getByText("Busca y elige el envío del reclamo.")).toBeInTheDocument();
    expect(dialogo().getByText("Elige qué pasó.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("fallo de red: conserva lo escrito y repite con la misma clave", async () => {
    POST.mockRejectedValue(new TypeError("red"));
    corregir(ficha());
    escribirMotivo();
    await guardar();
    expect(
      await dialogo().findByText("No pudimos guardar la corrección. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(motivo()).toHaveValue("Estaba mal escrita");
    await guardar();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(claves()[0]).toBe(claves()[1]);
  });

  it("los rechazos de la fecha van junto a la fecha y el de un siniestro, sobre los botones", async () => {
    POST.mockResolvedValueOnce(rechazo("FECHA_FUTURA", 422)).mockResolvedValueOnce(rechazo("PQR_CON_SINIESTRO"));
    corregir(ficha());
    escribirMotivo();
    await guardar();
    await waitFor(() => expect(fecha()).toHaveAttribute("aria-invalid", "true"));
    await guardar();
    expect(await dialogo().findByRole("alert")).toHaveTextContent("Esta PQR tiene un siniestro declarado");
  });
});

describe("DialogoResponsable", () => {
  it("abre con quien responde hoy y manda la versión con el elegido", async () => {
    renderConConsulta(<DialogoResponsable pqr={ficha({ version: 3 })} alCerrar={alCerrar} alHecho={alHecho} />);
    await dialogo().findByText("Coordinadora Prueba");
    await userEvent.click(dialogo().getByRole("combobox", { name: "Responsable" }));
    await userEvent.click(await screen.findByRole("option", { name: "Otro Prueba" }));
    await userEvent.click(dialogo().getByRole("button", { name: "Cambiar responsable" }));
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Otro Prueba quedó como responsable."));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/pqr/{pqr_id}/responsable");
    expect(cuerpo()).toEqual({ responsable_id: "u2", version: 3 });
  });

  it("si falla lo dice y «Volver» cierra", async () => {
    POST.mockRejectedValue(new TypeError("red"));
    renderConConsulta(<DialogoResponsable pqr={ficha()} alCerrar={alCerrar} alHecho={alHecho} />);
    await dialogo().findByText("Coordinadora Prueba");
    await userEvent.click(dialogo().getByRole("button", { name: "Cambiar responsable" }));
    expect(
      await dialogo().findByText("No pudimos cambiar el responsable. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    await userEvent.click(dialogo().getByRole("button", { name: "Volver" }));
    expect(alCerrar).toHaveBeenCalled();
  });
});
