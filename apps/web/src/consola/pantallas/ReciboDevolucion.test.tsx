import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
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

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/bodega/devoluciones/lotes/:id/recibo" element={<ReciboDevolucion />} />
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
