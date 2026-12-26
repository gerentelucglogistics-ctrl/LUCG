import { QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { PqrDetalle } from "../lib/consultas";
import { comprimirFoto } from "../lib/foto";
import { renderConConsulta } from "../lib/prueba";
import {
  DialogoCorregir,
  DialogoReabrir,
  DialogoResponder,
  DialogoResponsable,
  DialogoSiniestro,
} from "./DialogosPqr";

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

describe("Declarar siniestro", () => {
  const RUTA = "/api/v1/pqr/{pqr_id}/siniestro";
  const bultos = [
    { id: "b1", codigo: "BUL-1" },
    { id: "b2", codigo: "BUL-2" },
  ];
  const declarar = (valorDeclarado: string | null = null, siniestrables = bultos) =>
    renderConConsulta(
      <DialogoSiniestro
        pqr={ficha({ valor_declarado: valorDeclarado, envio: { bultos_siniestrables: siniestrables } })}
        alCerrar={alCerrar}
        alHecho={alHecho}
      />,
    );
  const marcar = (codigo: string) => userEvent.click(dialogo().getByRole("checkbox", { name: codigo }));
  const valor = (codigo: string) => `Valor cobrado por la cuenta (${codigo})`;

  it("nada marcado al abrir, ni con un solo bulto, y sin campo de valor", () => {
    declarar("120000.00", [bultos[0]!]);
    expect(dialogo().getByRole("checkbox", { name: "BUL-1" })).not.toBeChecked();
    expect(dialogo().queryByLabelText(/Valor cobrado/)).not.toBeInTheDocument();
    expect(
      dialogo().getByText("Los bultos marcados quedan siniestrados. Solo se cambia con una corrección."),
    ).toBeInTheDocument();
    expect(
      dialogo().getByText("Si la cuenta aún no lo ha cobrado, deja la investigación abierta y decláralo después."),
    ).toBeInTheDocument();
  });

  it.each([
    ["120000.00", "$ 120.000"],
    ["120000.50", "$ 120.000,50"],
  ])("el declarado %s se dice en la ayuda y no se copia", async (declarado, texto) => {
    declarar(declarado);
    await marcar("BUL-1");
    expect(campo(valor("BUL-1"))).toHaveValue("");
    expect(campo(valor("BUL-1"))).toHaveAccessibleDescription(
      `Valor declarado: ${texto}. No es el valor cobrado.`,
    );
    expect(dialogo().queryByRole("button", { name: /copiar|usar/i })).not.toBeInTheDocument();
  });

  it("señala cada falta: bulto, valor de cada marcado y motivo", async () => {
    declarar();
    await tocar("Declarar siniestro");
    expect(dialogo().getByText("Marca al menos un bulto.")).toBeInTheDocument();
    expect(dialogo().getByText("Escribe al menos 10 caracteres.", { selector: "[id$=error]" })).toBeInTheDocument();
    await marcar("BUL-1");
    await marcar("BUL-2");
    escribir(valor("BUL-1"), "1.500");
    escribir("Motivo", "Se perdió en la ruta");
    await tocar("Declarar siniestro");
    for (const codigo of ["BUL-1", "BUL-2"]) {
      expect(campo(valor(codigo))).toHaveAccessibleDescription("Escribe el valor en pesos, solo números.");
    }
    expect(POST).not.toHaveBeenCalled();
  });

  it("manda un valor por bulto marcado, con 0 válido, y avisa que la PQR sigue sin cerrar", async () => {
    declarar("120000.00");
    await marcar("BUL-1");
    await marcar("BUL-2");
    escribir(valor("BUL-1"), "0");
    escribir(valor("BUL-2"), "85000");
    escribir("Motivo", "  Se perdió en la ruta  ");
    await tocar("Declarar siniestro");
    await waitFor(() =>
      expect(alHecho).toHaveBeenCalledWith(
        "Siniestro declarado. La PQR sigue sin cerrar hasta registrar la respuesta.",
      ),
    );
    expect(llamadas(RUTA)[0].body).toEqual({
      version: 3,
      motivo: "Se perdió en la ruta",
      bultos: [
        { bulto_id: "b1", valor_cobrado: "0" },
        { bulto_id: "b2", valor_cobrado: "85000" },
      ],
    });
  });

  it("avisa que el motivo no lleva datos de quien reclama: el evento no se corrige ni se borra (ADR-037 §5)", () => {
    declarar();
    expect(dialogo().getByLabelText("Motivo")).toHaveAccessibleDescription(
      "Escribe al menos 10 caracteres. No pongas nombres ni contactos de quien reclama: este texto no se puede cambiar ni borrar.",
    );
  });

  it("un bulto desmarcado no viaja", async () => {
    declarar();
    await marcar("BUL-1");
    await marcar("BUL-2");
    escribir(valor("BUL-1"), "1000");
    await marcar("BUL-1");
    escribir(valor("BUL-2"), "2000");
    escribir("Motivo", "Se perdió en la ruta");
    await tocar("Declarar siniestro");
    await waitFor(() => expect(alHecho).toHaveBeenCalled());
    expect(llamadas(RUTA)[0].body.bultos).toEqual([{ bulto_id: "b2", valor_cobrado: "2000" }]);
  });

  it.each([
    [undefined, "No pudimos declarar el siniestro. Revisa la conexión e inténtalo de nuevo."],
    [
      "SINIESTRO_NO_ADMITIDO",
      "No se puede declarar el siniestro: la PQR o el bulto ya no lo admiten. Revisa cómo quedó.",
    ],
  ])("fallo %s: conserva todo y repite con la misma clave", async (codigo, texto) => {
    POST.mockImplementation(async () => {
      if (!codigo) throw new TypeError("red");
      return rechazo(codigo, 409);
    });
    declarar();
    await marcar("BUL-2");
    escribir(valor("BUL-2"), "85000");
    escribir("Motivo", "Se perdió en la ruta");
    await tocar("Declarar siniestro");
    expect(await dialogo().findByText(texto)).toBeInTheDocument();
    expect(dialogo().getByRole("checkbox", { name: "BUL-2" })).toBeChecked();
    expect(campo(valor("BUL-2"))).toHaveValue("85000");
    expect(campo("Motivo")).toHaveValue("Se perdió en la ruta");
    await tocar("Declarar siniestro");
    await waitFor(() => expect(llamadas(RUTA)).toHaveLength(2));
    const [a, b] = claves(RUTA);
    expect(a).toBe(b);
    expect(alHecho).not.toHaveBeenCalled();
  });
});

describe("la versión que se vio al abrir (4.3, regla 4)", () => {
  const PERSONA = "bbbbbbbb-2222-4222-8222-222222222222";
  const base = {
    clase: "PETICION",
    motivo_reclamo: null,
    valor_declarado: null,
    cuenta_id: null,
    envio: null,
    responsable: null,
    plazo: { vence_en: "2027-01-14" },
  };

  type Caso = {
    nombre: string;
    Dialogo: typeof DialogoResponsable;
    ruta: string;
    boton: string;
    /** La ficha con la que se abre. */
    inicial?: Record<string, unknown>;
    llenar: () => Promise<unknown> | void;
    /** Cómo queda la ficha si la escritura se hizo y la respuesta se perdió. */
    escrita: Record<string, unknown>;
  };

  const casos: Caso[] = [
    {
      nombre: "Cambiar responsable",
      Dialogo: DialogoResponsable,
      ruta: "/api/v1/pqr/{pqr_id}/responsable",
      boton: "Cambiar responsable",
      llenar: () => elegir("Responsable", "Luis Prueba"),
      escrita: { responsable: { id: PERSONA, nombre: "Luis Prueba" } },
    },
    {
      nombre: "Corregir datos",
      Dialogo: DialogoCorregir,
      ruta: "/api/v1/pqr/{pqr_id}/correccion",
      boton: "Guardar corrección",
      llenar: () => void escribir("Motivo", "Estaba mal escrita"),
      escrita: { recibida_en: "2026-12-12", inicio_plazo: "2026-12-12" },
    },
    {
      nombre: "Registrar respuesta",
      Dialogo: DialogoResponder,
      ruta: RESPUESTA,
      boton: "Registrar y cerrar",
      llenar: () => llenar(),
      escrita: { estado: "CERRADA" },
    },
    {
      nombre: "Reabrir PQR",
      Dialogo: DialogoReabrir,
      ruta: REAPERTURA,
      boton: "Reabrir PQR",
      inicial: { estado: "CERRADA" },
      llenar: () => {
        escribir("Fecha en que recurrió", "2026-12-18");
        escribir("Qué pide", "No está conforme");
      },
      escrita: { estado: "REABIERTA", inicio_plazo: "2026-12-18" },
    },
    {
      nombre: "Declarar siniestro",
      Dialogo: DialogoSiniestro,
      ruta: "/api/v1/pqr/{pqr_id}/siniestro",
      boton: "Declarar siniestro",
      inicial: { envio: { bultos_siniestrables: [{ id: "b1", codigo: "BUL-1" }] } },
      llenar: async () => {
        await userEvent.click(dialogo().getByRole("checkbox", { name: "BUL-1" }));
        escribir("Valor cobrado por la cuenta (BUL-1)", "85000");
        escribir("Motivo", "Se perdió en la ruta");
      },
      escrita: { envio: { bultos_siniestrables: [] } },
    },
  ];

  /** Monta el diálogo y deja cambiar la ficha, como hace un refresco de `usePqr`. */
  function montar({ Dialogo, inicial }: Caso) {
    GET.mockImplementation(async (ruta: string) => ({
      data: ruta === "/api/v1/pqr/responsables" ? [{ id: PERSONA, nombre: "Luis Prueba" }] : [],
      response: new Response(),
    }));
    const abierta = { ...base, ...inicial };
    const pintar = (extra: Record<string, unknown>) => (
      <Dialogo pqr={ficha(extra)} alCerrar={alCerrar} alHecho={alHecho} />
    );
    const { cliente, rerender } = renderConConsulta(pintar(abierta));
    return (cambios: Record<string, unknown>) =>
      rerender(
        <QueryClientProvider client={cliente}>
          <MemoryRouter initialEntries={["/"]}>{pintar({ ...abierta, ...cambios })}</MemoryRouter>
        </QueryClientProvider>,
      );
  }

  it.each(casos)("$nombre: sin red repite el mismo cuerpo y la misma clave aunque la ficha se recargue", async (caso) => {
    const recargar = montar(caso);
    POST.mockImplementation(async () => {
      recargar({ ...caso.escrita, version: 4 });
      throw new TypeError("red");
    });
    await caso.llenar();
    await tocar(caso.boton);
    await waitFor(() => expect(dialogo().getByRole("button", { name: caso.boton })).toBeEnabled());
    await tocar(caso.boton);
    await waitFor(() => expect(llamadas(caso.ruta)).toHaveLength(2));
    const [a, b] = llamadas(caso.ruta);
    expect(b.body).toEqual(a.body);
    expect(b.body.version).toBe(3);
    expect(claves(caso.ruta)[1]).toBe(claves(caso.ruta)[0]);
  });

  it.each(casos)("$nombre: un refresco con el diálogo abierto no cambia la versión; el rechazo sí", async (caso) => {
    const recargar = montar(caso);
    await caso.llenar();
    // Otra persona se adelantó y la pestaña, al volver, recargó la ficha.
    recargar({ version: 4 });
    POST.mockImplementation(async () => rechazo("PQR_CAMBIADA", 409));
    await tocar(caso.boton);
    expect(
      await dialogo().findByText("Otra persona cambió esta PQR. Revisa cómo quedó antes de seguir."),
    ).toBeInTheDocument();
    expect(llamadas(caso.ruta)[0].body.version).toBe(3);
    await tocar(caso.boton);
    await waitFor(() => expect(llamadas(caso.ruta)).toHaveLength(2));
    expect(llamadas(caso.ruta)[1].body.version).toBe(4);
  });

  // El estado de un bulto cambia sin que suba la versión de la PQR.
  it("con SINIESTRO_NO_ADMITIDO el bulto que ya no lo admite sale del diálogo, sin cambiar la versión", async () => {
    const uno = { id: "b1", codigo: "BUL-1" };
    const dos = { id: "b2", codigo: "BUL-2" };
    const recargar = montar({ ...casos.at(-1)!, inicial: { envio: { bultos_siniestrables: [uno, dos] } } });
    POST.mockImplementationOnce(async () => {
      recargar({ envio: { bultos_siniestrables: [dos] } });
      return rechazo("SINIESTRO_NO_ADMITIDO", 409);
    });
    for (const { codigo } of [uno, dos]) {
      await userEvent.click(dialogo().getByRole("checkbox", { name: codigo }));
      escribir(`Valor cobrado por la cuenta (${codigo})`, "85000");
    }
    escribir("Motivo", "Se perdió en la ruta");
    await tocar("Declarar siniestro");
    await waitFor(() => expect(dialogo().queryByRole("checkbox", { name: "BUL-1" })).not.toBeInTheDocument());
    expect(campo("Valor cobrado por la cuenta (BUL-2)")).toHaveValue("85000");
    expect(campo("Motivo")).toHaveValue("Se perdió en la ruta");
    await tocar("Declarar siniestro");
    await waitFor(() => expect(llamadas("/api/v1/pqr/{pqr_id}/siniestro")).toHaveLength(2));
    const [, b] = llamadas("/api/v1/pqr/{pqr_id}/siniestro");
    expect(b.body).toMatchObject({ version: 3, bultos: [{ bulto_id: "b2", valor_cobrado: "85000" }] });
  });

  // Sin el foco en la sección, Radix lo deja en el contenedor del diálogo: cuenta como perdido.
  it("en «Corregir datos» el foco sigue al envío quitado y al que se busca", async () => {
    const datos: Record<string, unknown> = {
      "/api/v1/envios/{envio_id}": { id: "e1", guia_lucg: "LUCG-000123" },
      "/api/v1/pqr": { total: 0, filas: [] },
      "/api/v1/envios/resolver": { resultado: "ENCONTRADO", candidatos: [{ envio_id: "e2" }] },
    };
    GET.mockImplementation(async (ruta: string) => ({ data: datos[ruta] ?? [], response: new Response() }));
    renderConConsulta(
      <DialogoCorregir
        pqr={ficha({ ...base, envio: { id: "e1", bultos_siniestrables: [] } })}
        alCerrar={alCerrar}
        alHecho={alHecho}
      />,
    );
    await userEvent.click(await dialogo().findByRole("button", { name: "Quitar el envío LUCG-000123" }));
    await waitFor(() => expect(campo("Guía o referencia")).toHaveFocus());
    await userEvent.keyboard("LUCG-000123{Enter}");
    await waitFor(() => expect(dialogo().getByRole("button", { name: "Quitar el envío LUCG-000123" })).toHaveFocus());
  });
});
