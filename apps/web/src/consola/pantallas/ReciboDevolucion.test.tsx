import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { comprimirFoto } from "../lib/foto";
import { renderConConsulta } from "../lib/prueba";
import ReciboDevolucion from "./ReciboDevolucion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("../lib/foto", () => ({ comprimirFoto: vi.fn() }));

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

const DETALLE = "/api/v1/devoluciones/lotes/{lote_id}";
const PENDIENTES = "/api/v1/devoluciones/lotes/{lote_id}/por-confirmar";
const INVALIDO = "El archivo no es válido. Sube una foto o un PDF del acta firmada.";

function bulto(n: number) {
  const guia = `LUCG-${String(n).padStart(6, "0")}`;
  return {
    bulto_id: `b${String(n).padStart(3, "0")}`,
    envio_id: `e${n}`,
    guia,
    referencia: `REF-${n}`,
    codigo_mostrado: `${guia}-1`,
    motivo: "No contesta",
  };
}
const bultos = (n: number) => Array.from({ length: n }, (_, i) => bulto(i + 1));

let permisos: string[];
let ficha: { id: string; numero: number; cuenta: string; recibos: unknown[] };
let pendientes: ReturnType<typeof bulto>[];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  vi.mocked(comprimirFoto).mockReset();
  vi.mocked(comprimirFoto).mockResolvedValue(new Blob(["jpeg"], { type: "image/jpeg" }));
  permisos = ["devoluciones.ver", "devoluciones.confirmar"];
  ficha = { id: "l1", numero: 12, cuenta: "Tienda Uno", recibos: [] };
  pendientes = bultos(20);
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === DETALLE) return ok(ficha);
    if (ruta === PENDIENTES) return ok(pendientes);
    return ok({});
  });
});

function PaginaDelLote() {
  const { search, state } = useLocation();
  return <p data-testid="lote">{`${search} ${JSON.stringify(state)}`}</p>;
}

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/bodega/devoluciones/lotes/:id/recibo" element={<ReciboDevolucion />} />
      <Route path="/consola/bodega/devoluciones/lotes/:id" element={<PaginaDelLote />} />
    </Routes>,
    { ruta: "/consola/bodega/devoluciones/lotes/l1/recibo?cuenta=c9" },
  );
}

const tabla = () => screen.findByRole("table", { name: "Bultos recibidos" });
const casillas = async () => within(await tabla()).getAllByRole("checkbox");
const casilla = async (n: number) =>
  within(await tabla()).getByRole("checkbox", { name: `Recibido ${bulto(n).codigo_mostrado}` });
const archivo = () => screen.getByLabelText("Acta firmada", { selector: "input" });
const elegir = (f: File) => fireEvent.change(archivo(), { target: { files: [f] } });

describe("recibo: encabezado y datos", () => {
  it("muestra el lote, el enlace al lote y la fecha de hoy en Bogotá", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // 03:00 UTC del 25 es todavía el 24 en Bogotá.
    vi.setSystemTime(new Date("2026-12-25T03:00:00Z"));
    try {
      abrir();
      expect(await screen.findByText("Lote N.º 12 · Tienda Uno")).toBeInTheDocument();
      expect(screen.getByRole("heading", { level: 1, name: "Confirmar recibo" })).toBeInTheDocument();
      expect(screen.getByRole("link", { name: "Volver al lote" })).toHaveAttribute(
        "href",
        "/consola/bodega/devoluciones/lotes/l1?cuenta=c9",
      );
      expect(screen.getByLabelText("Fecha de recibo")).toHaveValue("2026-12-24");
      expect(screen.getByLabelText("Quién recibió")).toHaveAccessibleDescription("Nombre de la persona que firmó el acta.");
    } finally {
      vi.useRealTimers();
    }
  });

  it("sin devoluciones.confirmar: sin permiso", async () => {
    permisos = ["devoluciones.ver", "devoluciones.armar"];
    abrir();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("sin bultos por confirmar lo dice y enlaza al lote", async () => {
    pendientes = [];
    abrir();
    expect(await screen.findByText("No hay bultos por confirmar")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Volver al lote" })).toHaveLength(2);
  });

  it("un lote que no existe lo dice", async () => {
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
      return falla("LOTE_NO_ENCONTRADO", 404);
    });
    abrir();
    expect(await screen.findByText("No encontramos ese lote.")).toBeInTheDocument();
  });
});

describe("recibo: bultos (D-12)", () => {
  it("primer recibo: 20 marcados, con conteo y sin aviso de diferencia", async () => {
    pendientes = bultos(20);
    abrir();
    expect(await screen.findByText("20 de 20 bultos recibidos")).toBeInTheDocument();
    for (const c of await casillas()) expect(c).toBeChecked();
    expect(screen.queryByText(/como diferencia/)).not.toBeInTheDocument();
  });

  it("lo desmarcado en la página 2 se conserva al volver y cuenta para todos", async () => {
    const usuario = userEvent.setup();
    abrir();
    await usuario.click(await screen.findByRole("button", { name: "Siguiente" }));
    await usuario.click(await casilla(16));
    expect(screen.getByText("19 de 20 bultos recibidos")).toBeInTheDocument();
    expect(screen.getByText("1 bulto queda como diferencia y sigue en devolución.")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Anterior" }));
    expect(await casilla(1)).toBeChecked();
    await usuario.click(screen.getByRole("button", { name: "Siguiente" }));
    expect(await casilla(16)).not.toBeChecked();
  });

  it("«Desmarcar todos» y «Marcar todos» valen para todas las páginas", async () => {
    const usuario = userEvent.setup();
    abrir();
    await usuario.click(await screen.findByRole("button", { name: "Desmarcar todos" }));
    expect(screen.getByText("0 de 20 bultos recibidos")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Siguiente" }));
    for (const c of await casillas()) expect(c).not.toBeChecked();
    await usuario.click(screen.getByRole("button", { name: "Marcar todos" }));
    expect(screen.getByText("20 de 20 bultos recibidos")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Anterior" }));
    for (const c of await casillas()) expect(c).toBeChecked();
  });

  it("segundo recibo: solo las diferencias, ninguna marcada y sin aviso", async () => {
    ficha.recibos = [{ id: "r1" }];
    pendientes = bultos(2);
    abrir();
    expect(await screen.findByText("0 de 2 bultos recibidos")).toBeInTheDocument();
    expect(await casillas()).toHaveLength(2);
    for (const c of await casillas()) expect(c).not.toBeChecked();
    await userEvent.setup().click(await casilla(1));
    expect(screen.getByText("1 de 2 bultos recibidos")).toBeInTheDocument();
    expect(screen.queryByText(/como diferencia/)).not.toBeInTheDocument();
  });
});

describe("recibo: acta firmada", () => {
  it("una foto pasa por comprimirFoto y muestra nombre, tamaño y «Cambiar archivo»", async () => {
    abrir();
    await tabla();
    const foto = new File([new Uint8Array(2048)], "acta.png", { type: "image/png" });
    elegir(foto);
    expect(await screen.findByText("acta.png")).toBeInTheDocument();
    expect(screen.getByText("2 KB")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cambiar archivo" })).toBeInTheDocument();
    expect(comprimirFoto).toHaveBeenCalledWith(foto);
  });

  it("un PDF no se comprime", async () => {
    abrir();
    await tabla();
    elegir(new File(["%PDF-1"], "acta.pdf", { type: "application/pdf" }));
    expect(await screen.findByText("acta.pdf")).toBeInTheDocument();
    expect(comprimirFoto).not.toHaveBeenCalled();
  });

  it("una foto ilegible dice que el archivo no es válido y otro archivo quita el error", async () => {
    vi.mocked(comprimirFoto).mockRejectedValue(new Error("no se pudo"));
    abrir();
    await tabla();
    elegir(new File(["x"], "rota.jpg", { type: "image/jpeg" }));
    expect(await screen.findByText(INVALIDO)).toBeInTheDocument();
    elegir(new File(["%PDF-1"], "acta.pdf", { type: "application/pdf" }));
    expect(await screen.findByText("acta.pdf")).toBeInTheDocument();
    expect(screen.queryByText(INVALIDO)).not.toBeInTheDocument();
  });
});

const SUBIDA = "/api/v1/devoluciones/lotes/{lote_id}/acta-firmada";
const RECIBOS = "/api/v1/devoluciones/lotes/{lote_id}/recibos";
const SHA = "a".repeat(64);
const SIN_MARCADOS =
  "Marca al menos un bulto recibido. Si no llegó ninguno, declara el siniestro de cada bulto desde el lote.";

type Envio = { params: { header: Record<string, string> }; body: Record<string, unknown>; bodySerializer?: () => FormData };

const envios = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1] as Envio);
const subidas = () => envios(SUBIDA);
const registros = () => envios(RECIBOS);
const clave = (e: Envio) => e.params.header["Idempotency-Key"];

/** La subida siempre responde; el registro, lo que diga cada respuesta en orden y después 201. */
function api(...respuestas: (() => unknown)[]) {
  POST.mockImplementation(async (ruta: string) => {
    if (ruta === SUBIDA) return ok({ archivo_sha256: SHA, archivo_mime: "application/pdf" });
    return respuestas.shift()?.() ?? ok({ id: "r1", lote_id: "l1", fecha_recibo: "2026-12-24", bultos: 19 });
  });
}
const sinRed = () => {
  throw new TypeError("Failed to fetch");
};

const boton = () => screen.getByRole("button", { name: "Confirmar recibo" });

async function diligenciar(usuario: ReturnType<typeof userEvent.setup>) {
  await tabla();
  elegir(new File(["%PDF-1"], "acta.pdf", { type: "application/pdf" }));
  await usuario.type(screen.getByLabelText("Quién recibió"), "  Marta Ruiz ");
}

async function confirmar(usuario: ReturnType<typeof userEvent.setup>) {
  await waitFor(() => expect(boton()).toBeEnabled());
  await usuario.click(boton());
  const dialogo = await screen.findByRole("alertdialog");
  await usuario.click(within(dialogo).getByRole("button", { name: "Confirmar recibo" }));
}

describe("recibo: validación y confirmación", () => {
  it("sin archivo, nombre ni fecha marca cada campo, enfoca el primero y no envía", async () => {
    const usuario = userEvent.setup();
    abrir();
    await tabla();
    fireEvent.change(screen.getByLabelText("Fecha de recibo"), { target: { value: "" } });
    await usuario.click(boton());
    expect(screen.getByText("Adjunta la foto o el PDF del acta firmada.")).toBeInTheDocument();
    expect(screen.getByLabelText("Quién recibió")).toHaveAccessibleDescription(/Escribe quién recibió\./);
    expect(screen.getByLabelText("Fecha de recibo")).toHaveAccessibleDescription("Elige la fecha de recibo.");
    expect(screen.getByRole("button", { name: "Seleccionar archivo" })).toHaveFocus();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

    elegir(new File(["%PDF-1"], "acta.pdf", { type: "application/pdf" }));
    await usuario.click(boton());
    expect(screen.getByLabelText("Quién recibió")).toHaveFocus();
    await usuario.type(screen.getByLabelText("Quién recibió"), "Marta");
    await usuario.click(boton());
    expect(screen.getByLabelText("Fecha de recibo")).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
  });

  it("corregir un campo quita su error y deja el del otro", async () => {
    const usuario = userEvent.setup();
    abrir();
    await tabla();
    const nombre = () => screen.getByLabelText("Quién recibió");
    const fecha = () => screen.getByLabelText("Fecha de recibo");
    fireEvent.change(fecha(), { target: { value: "" } });
    await usuario.click(boton());
    await usuario.type(nombre(), "M");
    expect(nombre()).not.toHaveAttribute("aria-invalid", "true");
    expect(fecha()).toHaveAttribute("aria-invalid", "true");
    fireEvent.change(fecha(), { target: { value: "2026-12-24" } });
    expect(fecha()).not.toHaveAttribute("aria-invalid", "true");
  });

  it("sin ningún bulto marcado no se puede confirmar y dice por qué", async () => {
    const usuario = userEvent.setup();
    abrir();
    await tabla();
    await usuario.click(screen.getByRole("button", { name: "Desmarcar todos" }));
    expect(boton()).toBeDisabled();
    expect(boton()).toHaveAccessibleDescription(SIN_MARCADOS);
  });

  it("confirma con las cifras, sube el archivo, registra y vuelve al lote con el resultado", async () => {
    const usuario = userEvent.setup();
    api();
    abrir();
    await diligenciar(usuario);
    await usuario.click(await casilla(2));
    await usuario.click(boton());
    const dialogo = await screen.findByRole("alertdialog");
    expect(dialogo).toHaveTextContent(
      "19 bultos quedan devueltos al remitente. 1 sigue en devolución como diferencia. Después solo se cambia con una corrección.",
    );
    await usuario.click(within(dialogo).getByRole("button", { name: "Revisar bultos" }));
    expect(POST).not.toHaveBeenCalled();

    await confirmar(usuario);
    expect(await screen.findByTestId("lote")).toHaveTextContent(
      '?cuenta=c9 {"reciboConfirmado":{"recibidos":19,"total":20}}',
    );
    expect((subidas()[0]!.bodySerializer!().get("archivo") as File).name).toBe("acta.pdf");
    expect(registros()[0]!.body).toEqual({
      archivo_sha256: SHA,
      archivo_mime: "application/pdf",
      recibio_nombre: "Marta Ruiz",
      fecha_recibo: expect.stringMatching(/^\d{4}-\d{2}-\d{2}$/),
      bultos: bultos(20)
        .map((b) => b.bulto_id)
        .filter((b) => b !== "b002"),
    });
    expect(clave(registros()[0]!)).toBeTruthy();
  });

  it("una foto sube ya comprimida", async () => {
    const usuario = userEvent.setup();
    api();
    abrir();
    await diligenciar(usuario);
    elegir(new File(["x"], "acta.png", { type: "image/png" }));
    await confirmar(usuario);
    await screen.findByTestId("lote");
    const subida = subidas()[0]!.bodySerializer!().get("archivo") as File;
    expect([subida.name, subida.type]).toEqual(["acta-firmada.jpg", "image/jpeg"]);
  });
});

describe("recibo: fallos y reintento", () => {
  it("si falla el registro conserva todo y reintenta con la misma clave sin volver a subir", async () => {
    const usuario = userEvent.setup();
    // El registro pasó en la API y la respuesta se perdió: la lista ya cambió y el lote ya tiene un recibo.
    api(() => {
      ficha = { ...ficha, recibos: [{ id: "r1" }] };
      pendientes = [bulto(2)];
      return sinRed();
    });
    abrir();
    await diligenciar(usuario);
    await usuario.click(await casilla(2));
    await confirmar(usuario);
    expect(
      await screen.findByText("No pudimos confirmar el recibo. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Quién recibió")).toHaveValue("  Marta Ruiz ");
    expect(screen.getByText("acta.pdf")).toBeInTheDocument();
    expect(screen.getByText("19 de 20 bultos recibidos")).toBeInTheDocument();

    await confirmar(usuario);
    await screen.findByTestId("lote");
    expect(subidas()).toHaveLength(1);
    const [uno, dos] = registros();
    expect(clave(dos!)).toBe(clave(uno!));
    expect(dos!.body).toEqual(uno!.body);
  });

  it("si falla la subida no registra y al reintentar sube de nuevo", async () => {
    const usuario = userEvent.setup();
    let intentos = 0;
    POST.mockImplementation(async (ruta: string) => {
      if (ruta !== SUBIDA) return ok({ id: "r1" });
      if (intentos++ === 0) return sinRed();
      return ok({ archivo_sha256: SHA, archivo_mime: "application/pdf" });
    });
    abrir();
    await diligenciar(usuario);
    await confirmar(usuario);
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos confirmar el recibo.");
    expect(registros()).toHaveLength(0);
    await confirmar(usuario);
    await screen.findByTestId("lote");
    expect(subidas()).toHaveLength(2);
  });

  it("un archivo que la API rechaza se señala en el acta", async () => {
    const usuario = userEvent.setup();
    POST.mockResolvedValue(falla("ARCHIVO_INVALIDO", 422));
    abrir();
    await diligenciar(usuario);
    await confirmar(usuario);
    expect(await screen.findByText(INVALIDO)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Acta firmada" })).toHaveAccessibleDescription(INVALIDO);
    expect(registros()).toHaveLength(0);
  });

  it("si la API no encuentra el acta firmada, el reintento la sube otra vez", async () => {
    const usuario = userEvent.setup();
    api(() => falla("ACTA_FIRMADA_NO_ENCONTRADA", 422));
    abrir();
    await diligenciar(usuario);
    await confirmar(usuario);
    expect(await screen.findByText("Sube el acta firmada antes de confirmar el recibo.")).toBeInTheDocument();
    await confirmar(usuario);
    await screen.findByTestId("lote");
    expect(subidas()).toHaveLength(2);
  });

  it("el error de un campo de la API va junto a su campo", async () => {
    const usuario = userEvent.setup();
    api(() => ({
      data: undefined,
      error: { title: "FECHA_RECIBO_INVALIDA", detail: "fecha", extra: { campo: "fecha_recibo" } },
      response: new Response(null, { status: 422 }),
    }));
    abrir();
    await diligenciar(usuario);
    await confirmar(usuario);
    await waitFor(() =>
      expect(screen.getByLabelText("Fecha de recibo")).toHaveAccessibleDescription(
        "La fecha del recibo no es válida: no puede ser anterior a la salida del lote ni estar en el futuro.",
      ),
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("BULTOS_CAMBIARON avisa, actualiza la lista y conserva las marcas que siguen valiendo", async () => {
    const usuario = userEvent.setup();
    api(() => {
      pendientes = bultos(20).filter((b) => b.bulto_id !== "b001");
      return falla("BULTOS_CAMBIARON", 409);
    });
    abrir();
    await diligenciar(usuario);
    await usuario.click(await casilla(2));
    await confirmar(usuario);
    expect(
      await screen.findByText("Algunos bultos cambiaron y el recibo no se registró. Revisa la lista."),
    ).toBeInTheDocument();
    expect(await screen.findByText("18 de 19 bultos recibidos")).toBeInTheDocument();
    expect(await casilla(2)).not.toBeChecked();
    await confirmar(usuario);
    await screen.findByTestId("lote");
    const [uno, dos] = registros();
    expect(clave(dos!)).not.toBe(clave(uno!));
    expect(subidas()).toHaveLength(1);
  });
});
