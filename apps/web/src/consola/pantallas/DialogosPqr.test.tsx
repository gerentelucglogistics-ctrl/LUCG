import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PqrDetalle } from "../lib/consultas";
import { comprimirFoto } from "../lib/foto";
import { renderConConsulta } from "../lib/prueba";
import { DialogoReabrir, DialogoResponder } from "./DialogosPqr";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
}));
vi.mock("../lib/foto", () => ({ comprimirFoto: vi.fn() }));

const ID = "aaaaaaaa-1111-4111-8111-111111111111";
const SHA = "a".repeat(64);
const SUBIDA = "/api/v1/pqr/{pqr_id}/adjuntos";
const RESPUESTA = "/api/v1/pqr/{pqr_id}/respuesta";
const REAPERTURA = "/api/v1/pqr/{pqr_id}/reapertura";

const movimiento = (tipo: string, fecha: string | null) => ({ id: `${tipo}-${fecha}`, tipo, fecha });

const ficha = (extra: Record<string, unknown> = {}) =>
  ({
    id: ID,
    version: 3,
    estado: "ABIERTA",
    recibida_en: "2026-12-10",
    inicio_plazo: "2026-12-10",
    responde_aliado: false,
    movimientos: [],
    ...extra,
  }) as unknown as PqrDetalle;

const alCerrar = vi.fn();
const alHecho = vi.fn();

const rechazo = (title: string, status = 422) => ({ error: { title }, response: new Response(null, { status }) });
const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);
const claves = (ruta: string) => llamadas(ruta).map((o) => o.params.header["Idempotency-Key"]);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  alCerrar.mockReset();
  alHecho.mockReset();
  vi.mocked(comprimirFoto).mockReset();
  vi.mocked(comprimirFoto).mockResolvedValue(new Blob(["jpeg"], { type: "image/jpeg" }));
  POST.mockImplementation(async (ruta: string) =>
    ruta === SUBIDA
      ? { data: { sha256: SHA, mime: "application/pdf" } }
      : { data: { plazo: { vence_en: "2027-01-19" } } },
  );
});

const dialogo = () => within(screen.getByRole("dialog"));
const campo = (etiqueta: string) => dialogo().getByLabelText(etiqueta);
const escribir = (etiqueta: string, value: string) => fireEvent.change(campo(etiqueta), { target: { value } });
const tocar = (nombre: string) => userEvent.click(dialogo().getByRole("button", { name: nombre }));
async function elegir(selector: string, opcion: string) {
  await userEvent.click(dialogo().getByRole("combobox", { name: selector }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}
const adjuntar = (archivo: File) =>
  fireEvent.change(dialogo().getByLabelText("Adjunto (opcional)", { selector: "input" }), {
    target: { files: [archivo] },
  });
const pdf = () => new File(["%PDF-1"], "respuesta.pdf", { type: "application/pdf" });

async function llenar(fecha = "2026-12-12") {
  escribir("Respuesta", "  Se entregó el 11  ");
  escribir("Fecha de la respuesta", fecha);
  await elegir("Canal", "Correo");
}

const responder = (extra: Record<string, unknown> = {}) =>
  renderConConsulta(<DialogoResponder pqr={ficha(extra)} alCerrar={alCerrar} alHecho={alHecho} />);

describe("Registrar respuesta", () => {
  it("dice que no se envía nada; de un aliado agrega qué registrar", () => {
    const { unmount } = responder();
    expect(
      dialogo().getByText("La plataforma no envía nada: registra lo que ya se respondió. La PQR queda cerrada."),
    ).toBeInTheDocument();
    expect(dialogo().queryByText(/respondió el aliado/)).not.toBeInTheDocument();
    unmount();
    responder({ responde_aliado: true });
    expect(dialogo().getByText(/Registra lo que respondió el aliado o lo que LUCG le entregó\./)).toBeInTheDocument();
  });

  it("vacío señala cada falta y no manda nada", async () => {
    responder();
    await tocar("Registrar y cerrar");
    for (const falta of ["Escribe la respuesta.", "Elige la fecha de la respuesta.", "Elige el canal."]) {
      expect(dialogo().getByText(falta)).toBeInTheDocument();
    }
    expect(POST).not.toHaveBeenCalled();
  });

  it.each([
    ["2099-01-01", {}, "La fecha no puede ser posterior a hoy."],
    ["2026-12-09", {}, "La respuesta no puede ser anterior al 10 dic 2026, cuando se recibió la PQR."],
    [
      "2026-12-14",
      { estado: "REABIERTA", inicio_plazo: "2026-12-15" },
      "La respuesta no puede ser anterior al 15 dic 2026, cuando la persona recurrió.",
    ],
  ])("fecha %s: %j", async (fecha, extra, texto) => {
    responder(extra);
    await llenar(fecha);
    await tocar("Registrar y cerrar");
    expect(dialogo().getByText(texto)).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("un rechazo de la fecha cae en su campo y se quita al corregirla", async () => {
    POST.mockImplementation(async () => rechazo("FECHA_ANTERIOR"));
    responder();
    await llenar();
    await tocar("Registrar y cerrar");
    const texto = "La respuesta no puede ser anterior al 10 dic 2026, cuando se recibió la PQR.";
    expect(await dialogo().findByText(texto)).toBeInTheDocument();
    escribir("Fecha de la respuesta", "2026-12-13");
    await waitFor(() => expect(dialogo().queryByText(texto)).not.toBeInTheDocument());
  });

  it("sin adjunto manda los datos con la versión y avisa el cierre", async () => {
    responder();
    await llenar();
    await tocar("Registrar y cerrar");
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("Respuesta registrada. La PQR quedó cerrada."));
    expect(llamadas(SUBIDA)).toHaveLength(0);
    expect(llamadas(RESPUESTA)[0].body).toEqual({
      version: 3,
      texto: "Se entregó el 11",
      fecha: "2026-12-12",
      canal: "CORREO",
    });
  });

  it("con PDF lo sube una vez y el reintento repite la clave", async () => {
    let caidas = 1;
    POST.mockImplementation(async (ruta: string) => {
      if (ruta === SUBIDA) return { data: { sha256: SHA, mime: "application/pdf" } };
      if (caidas-- > 0) throw new TypeError("red");
      return { data: {} };
    });
    responder();
    await llenar();
    adjuntar(pdf());
    await tocar("Registrar y cerrar");
    expect(
      await dialogo().findByText("No pudimos registrar la respuesta. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(campo("Respuesta")).toHaveValue("  Se entregó el 11  ");
    await tocar("Registrar y cerrar");
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    expect(llamadas(SUBIDA)).toHaveLength(1);
    expect(llamadas(RESPUESTA)[1].body).toMatchObject({ archivo_sha256: SHA, archivo_mime: "application/pdf" });
    const [a, b] = claves(RESPUESTA);
    expect(a).toBe(b);
  });

  it("una foto va comprimida y con su nombre", async () => {
    responder();
    await llenar();
    adjuntar(new File(["x"], "foto.png", { type: "image/png" }));
    await tocar("Registrar y cerrar");
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    const enviado = llamadas(SUBIDA)[0].bodySerializer().get("archivo") as File;
    expect([enviado.name, enviado.type]).toEqual(["respuesta-pqr.jpg", "image/jpeg"]);
  });

  it("una foto ilegible lo dice y no manda nada", async () => {
    vi.mocked(comprimirFoto).mockRejectedValue(new Error("no se pudo"));
    responder();
    adjuntar(new File(["x"], "foto.png", { type: "image/png" }));
    expect(await dialogo().findByText("El archivo no es válido. Sube una foto o un PDF.")).toBeInTheDocument();
  });

  it.each([
    ["ARCHIVO_INVALIDO", "El archivo no es válido. Sube una foto o un PDF."],
    ["ARCHIVO_DEMASIADO_GRANDE", "El archivo supera el máximo: 512 KB para una foto y 5 MB para un PDF."],
  ])("%s se señala en el adjunto, que se puede quitar", async (codigo, texto) => {
    POST.mockImplementation(async (ruta: string) => (ruta === SUBIDA ? rechazo(codigo) : { data: {} }));
    responder();
    await llenar();
    adjuntar(pdf());
    await tocar("Registrar y cerrar");
    await waitFor(() =>
      expect(dialogo().getByRole("region", { name: "Adjunto (opcional)" })).toHaveAccessibleDescription(texto),
    );
    expect(llamadas(RESPUESTA)).toHaveLength(0);
    await tocar("Quitar");
    await tocar("Registrar y cerrar");
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    expect(llamadas(RESPUESTA)[0].body).not.toHaveProperty("archivo_sha256");
  });

  it("si la API no encuentra el archivo, el reintento lo sube otra vez", async () => {
    let perdidas = 1;
    POST.mockImplementation(async (ruta: string) => {
      if (ruta === SUBIDA) return { data: { sha256: SHA, mime: "application/pdf" } };
      return perdidas-- > 0 ? rechazo("ARCHIVO_NO_ENCONTRADO") : { data: {} };
    });
    responder();
    await llenar();
    adjuntar(pdf());
    await tocar("Registrar y cerrar");
    expect(await dialogo().findByText("Sube el archivo antes de guardar.")).toBeInTheDocument();
    await tocar("Registrar y cerrar");
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    expect(llamadas(SUBIDA)).toHaveLength(2);
  });

  it("si se cierra mientras sube, no registra la respuesta", async () => {
    let soltar!: (r: unknown) => void;
    POST.mockImplementation(async () => new Promise((r) => (soltar = r)));
    const { unmount } = responder();
    await llenar();
    adjuntar(pdf());
    await tocar("Registrar y cerrar");
    await waitFor(() => expect(llamadas(SUBIDA)).toHaveLength(1));
    unmount();
    soltar({ data: { sha256: SHA, mime: "application/pdf" } });
    await new Promise((r) => setTimeout(r, 20));
    expect(llamadas(RESPUESTA)).toHaveLength(0);
  });
});

describe("Reabrir PQR", () => {
  const cerrada = {
    estado: "CERRADA",
    movimientos: [movimiento("RESPUESTA", "2026-12-12"), movimiento("RESPUESTA", "2026-12-18")],
  };
  const reabrir = () =>
    renderConConsulta(<DialogoReabrir pqr={ficha(cerrada)} alCerrar={alCerrar} alHecho={alHecho} />);

  it("la fecha nace vacía y las faltas no mandan nada", async () => {
    reabrir();
    expect(campo("Fecha en que recurrió")).toHaveValue("");
    await tocar("Reabrir PQR");
    expect(dialogo().getByText("Elige la fecha en que recurrió.")).toBeInTheDocument();
    expect(dialogo().getByText("Escribe qué pide.")).toBeInTheDocument();
    escribir("Fecha en que recurrió", "2099-01-01");
    await tocar("Reabrir PQR");
    expect(dialogo().getByText("La fecha no puede ser posterior a hoy.")).toBeInTheDocument();
    escribir("Fecha en que recurrió", "2026-12-17");
    await tocar("Reabrir PQR");
    expect(dialogo().getByText("La fecha no puede ser anterior al 18 dic 2026, cuando se respondió.")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("manda la fecha del recurso y avisa el plazo nuevo", async () => {
    reabrir();
    escribir("Fecha en que recurrió", "2026-12-18");
    escribir("Qué pide", "No está conforme");
    await tocar("Reabrir PQR");
    await waitFor(() => expect(alHecho).toHaveBeenCalledWith("PQR reabierta. Se responde hasta el 19 ene 2027."));
    expect(llamadas(REAPERTURA)[0].body).toEqual({ version: 3, fecha: "2026-12-18", texto: "No está conforme" });
  });

  it("si falla conserva lo escrito y repite con la misma clave", async () => {
    POST.mockRejectedValue(new TypeError("red"));
    reabrir();
    escribir("Fecha en que recurrió", "2026-12-18");
    escribir("Qué pide", "No está conforme");
    await tocar("Reabrir PQR");
    expect(
      await dialogo().findByText("No pudimos reabrir la PQR. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    await tocar("Reabrir PQR");
    await waitFor(() => expect(llamadas(REAPERTURA)).toHaveLength(2));
    const [a, b] = claves(REAPERTURA);
    expect(a).toBe(b);
    expect(campo("Qué pide")).toHaveValue("No está conforme");
  });
});
