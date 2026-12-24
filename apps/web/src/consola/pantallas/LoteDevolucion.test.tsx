import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import LoteDevolucion from "./LoteDevolucion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("../lib/escaner", () => ({ iniciarEscaneo: vi.fn(async () => () => undefined) }));

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});
const DETALLE = "/api/v1/devoluciones/lotes/{lote_id}";
const REFERENCIA = "/api/v1/devoluciones/lotes/{lote_id}/referencia";

function ficha(extra: Record<string, unknown> = {}) {
  return {
    id: "l1",
    numero: 12,
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    estado: "ABIERTO",
    referencia_aliado: null,
    abierto_en: "2026-12-20T15:00:00Z",
    anulado_en: null,
    motivo_anulacion: null,
    envios: 1,
    avance: { en_lote: 2, por_escanear: 3, envios_incompletos: 1 },
    puede_cerrar: false,
    razones: [{ codigo: "INCOMPLETOS", cantidad: 1 }],
    cambiaron: [],
    envios_para_otro_lote: 0,
    acta: null,
    pdf_listo: false,
    salida: null,
    correo: null,
    recibos: [],
    diferencias: [],
    entregados_por_imile: [],
    acciones_permitidas: ["ESCANEAR", "CERRAR", "ANULAR", "EDITAR_REFERENCIA"],
    ...extra,
  };
}

const ACTA = {
  numero: 12,
  cerrada_en: "2026-12-21T15:00:00Z",
  cerrada_por_nombre: "Ana Bodega",
  envios: 3,
  bultos: 4,
  huella: "abc",
};

let permisos: string[] = [];
let detalle: unknown;

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = ["devoluciones.ver", "devoluciones.armar"];
  detalle = ok(ficha());
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === DETALLE) return detalle;
    return ok({ total: 0, posicion: 0, limite: 50, items: [] });
  });
});

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/bodega/devoluciones/lotes/:id" element={<LoteDevolucion />} />
    </Routes>,
    { ruta: "/consola/bodega/devoluciones/lotes/l1?cuenta=c9" },
  );
}

const titulo = () => screen.findByRole("heading", { level: 1, name: "Lote de devolución N.º 12" });

describe("lote de devolución: encabezado", () => {
  it("muestra número, estado, cuenta, referencia y el enlace de vuelta", async () => {
    detalle = ok(ficha({ referencia_aliado: "DV-55" }));
    abrir();
    await titulo();
    expect(screen.getByText("Abierto")).toBeInTheDocument();
    expect(screen.getByText("Tienda Uno")).toBeInTheDocument();
    expect(screen.getByText("Referencia de devolución del aliado: DV-55")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a las devoluciones" })).toHaveAttribute(
      "href",
      "/consola/bodega/devoluciones?cuenta=c9",
    );
    expect(await screen.findByRole("button", { name: "Editar referencia" })).toBeInTheDocument();
  });

  it("un lote que no existe lo dice y enlaza a «Lotes»", async () => {
    detalle = falla("LOTE_NO_ENCONTRADO", 404);
    abrir();
    expect(await screen.findByText("No encontramos ese lote.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Lotes" })).toHaveAttribute(
      "href",
      "/consola/bodega/devoluciones?tab=lotes&cuenta=c9",
    );
  });

  it("un fallo de carga ofrece reintentar", async () => {
    detalle = falla("ERROR", 500);
    abrir();
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos cargar el lote.");
    expect(screen.getByRole("button", { name: "Reintentar" })).toBeInTheDocument();
  });

  it("sin devoluciones.armar ve el lote sin lectura ni acciones", async () => {
    permisos = ["devoluciones.ver"];
    abrir();
    await titulo();
    expect(screen.getByTestId("cifra-en-lote")).toHaveTextContent("2");
    await waitFor(() => expect(GET).toHaveBeenCalledWith("/api/v1/yo"));
    expect(screen.queryByLabelText("Código del bulto")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /referencia|Cerrar lote|Anular|Quitar|cámara/ })).not.toBeInTheDocument();
  });

  it("un lote cerrado muestra los datos del acta y no la lectura", async () => {
    detalle = ok(
      ficha({ estado: "CERRADO", acta: ACTA, puede_cerrar: false, razones: [], acciones_permitidas: ["REGISTRAR_SALIDA"] }),
    );
    abrir();
    await titulo();
    expect(screen.getByRole("heading", { name: "Acta de devolución N.º 12" })).toBeInTheDocument();
    expect(screen.getByText("Cerrada por").parentElement).toHaveTextContent("Ana Bodega");
    expect(screen.getByText("Bultos").parentElement).toHaveTextContent("4");
    expect(screen.queryByLabelText("Código del bulto")).not.toBeInTheDocument();
    expect(screen.queryByText(/Lote cerrado\./)).not.toBeInTheDocument();
  });

  it("un lote anulado dice cuándo y por qué", async () => {
    detalle = ok(
      ficha({
        estado: "ANULADO",
        anulado_en: "2026-12-21T15:00:00Z",
        motivo_anulacion: "Se armó por error",
        acciones_permitidas: [],
      }),
    );
    abrir();
    expect(await screen.findByText(/^Anulado el .*: Se armó por error$/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Código del bulto")).not.toBeInTheDocument();
  });
});

describe("lote de devolución: referencia del aliado (D-17)", () => {
  const referencias = () => POST.mock.calls.filter((c) => c[0] === REFERENCIA).map((c) => c[1]);

  it("se agrega desde un diálogo y al cerrarlo el foco queda en la lectura", async () => {
    POST.mockResolvedValue(ok({}));
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Agregar referencia" }));
    const dialogo = await screen.findByRole("dialog");
    await userEvent.type(within(dialogo).getByLabelText("Referencia de devolución del aliado"), "  DV-9 ");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(referencias()[0].body).toEqual({ referencia_aliado: "DV-9" });
    expect(referencias()[0].params.header["Idempotency-Key"]).toBeTruthy();
    await waitFor(() => expect(screen.getByLabelText("Código del bulto")).toHaveFocus());
  });

  it("vacía la borra; si falla el diálogo sigue abierto y el reintento conserva la clave", async () => {
    detalle = ok(ficha({ referencia_aliado: "DV-55" }));
    POST.mockResolvedValueOnce(falla("ERROR", 500)).mockResolvedValue(ok({}));
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Editar referencia" }));
    const dialogo = await screen.findByRole("dialog");
    const campo = within(dialogo).getByLabelText("Referencia de devolución del aliado");
    expect(campo).toHaveValue("DV-55");
    await userEvent.clear(campo);
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    expect(await within(dialogo).findByRole("alert")).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const [primera, segunda] = referencias();
    expect(primera.body).toEqual({ referencia_aliado: null });
    expect(segunda.params.header["Idempotency-Key"]).toBe(primera.params.header["Idempotency-Key"]);
  });
});

describe("lote de devolución: al volver del recibo", () => {
  function Historial() {
    return <output data-testid="estado-navegacion">{JSON.stringify(useLocation().state)}</output>;
  }

  it("avisa lo confirmado y lo borra del historial para que no reaparezca al recargar", async () => {
    detalle = ok(ficha({ estado: "RECIBIDO", acta: ACTA, acciones_permitidas: [] }));
    renderConConsulta(
      <>
        <Routes>
          <Route
            path="/inicio"
            element={
              <Navigate
                to="/consola/bodega/devoluciones/lotes/l1"
                state={{ reciboConfirmado: { recibidos: 19, total: 20 } }}
              />
            }
          />
          <Route path="/consola/bodega/devoluciones/lotes/:id" element={<LoteDevolucion />} />
        </Routes>
        <Historial />
      </>,
      { ruta: "/inicio" },
    );
    expect(await screen.findByText("Recibo confirmado: 19 de 20 bultos.")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId("estado-navegacion")).toHaveTextContent("null"));
    expect(screen.getByText("Recibo confirmado: 19 de 20 bultos.")).toBeInTheDocument();
  });

  it("sin venir del recibo no hay aviso", async () => {
    abrir();
    await titulo();
    expect(screen.queryByText(/^Recibo confirmado/)).not.toBeInTheDocument();
  });
});
