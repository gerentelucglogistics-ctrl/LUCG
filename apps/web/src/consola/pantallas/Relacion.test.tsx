import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Relacion from "./Relacion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const AVANCE = { esperados: 6, recibidos: 2, faltantes: 4, sobrantes: 1, danados: 1 };
const FILAS = [
  { fila: 2, resultado: "creada", referencia: "REF-1", envio_id: "e1", motivo: null },
  { fila: 3, resultado: "error", referencia: "REF-2", envio_id: null, motivo: "MUNICIPIO_DESCONOCIDO" },
];

function detalle(estado: string, extra: object = {}) {
  return {
    id: "r1",
    cuenta_id: "c1",
    cuenta_nombre: "Tienda Uno",
    nombre_archivo: "llegada.xlsx",
    sha256: "x",
    formato: "XLSX",
    origen: "ARCHIVO",
    fecha_anunciada: "2026-12-10",
    estado,
    filas_total: 2,
    envios_creados: 1,
    filas_repetidas: 0,
    filas_error: 1,
    codigo_error: null,
    creado_por: "u1",
    creado_en: "2026-12-09T03:30:00Z",
    actualizado_en: "2026-12-09T03:30:00Z",
    cerrada_en: null,
    avance: AVANCE,
    filas: FILAS,
    siguiente_fila: null,
    ...extra,
  };
}

const ACTA = {
  id: "a1",
  cuenta_id: "c1",
  relacion_id: "r1",
  numero: 7,
  tipo: "PRINCIPAL",
  estado: "EMITIDA",
  huella: "h",
  cerrada_por: "u1",
  cerrada_en: "2026-12-09T15:00:00Z",
  vence_en: null,
  aceptada_en: null,
  pdf_listo: true,
  totales: AVANCE,
};

function responder(estado: string, permisos: string[], extra: object = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/relaciones/{relacion_id}") return ok(detalle(estado, extra));
    if (ruta === "/api/v1/actas") return ok({ total: 1, posicion: 0, limite: 50, items: [ACTA] });
    return ok({});
  });
}

const ui = (
  <Routes>
    <Route path="/consola/relaciones/:id" element={<Relacion />} />
  </Routes>
);
const RUTA = "/consola/relaciones/r1";
const TODOS = ["relaciones.ver", "envios.recibir", "relaciones.cerrar", "actas.ver"];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
});

describe("Relacion", () => {
  it("IMPORTANDO muestra «Procesando el archivo» y sondea", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      responder("IMPORTANDO", TODOS, { filas: [] });
      renderConConsulta(ui, { ruta: RUTA });
      expect(await screen.findByText(/Procesando el archivo/)).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Iniciar recepción" })).not.toBeInTheDocument();
      const antes = GET.mock.calls.filter((c) => c[0] === "/api/v1/relaciones/{relacion_id}").length;
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2100);
      });
      expect(GET.mock.calls.filter((c) => c[0] === "/api/v1/relaciones/{relacion_id}").length).toBeGreaterThan(antes);
    } finally {
      vi.useRealTimers();
    }
  });

  it("ABIERTA muestra las cifras de la API, el reporte con motivos en texto y las actas", async () => {
    responder("ABIERTA", TODOS);
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByTestId("cifra-esperados")).toHaveTextContent("6");
    expect(screen.getByTestId("cifra-recibidos")).toHaveTextContent("2");
    expect(screen.getByTestId("cifra-faltantes")).toHaveTextContent("4");
    expect(screen.getByTestId("cifra-sobrantes")).toHaveTextContent("1");
    expect(screen.getByTestId("cifra-danados")).toHaveTextContent("1");
    expect(screen.getAllByText("El municipio no está en la cobertura de LUCG").length).toBeGreaterThan(0);
    expect(await screen.findByRole("link", { name: /Acta 7/ })).toHaveAttribute("href", "/consola/actas/a1");
  });

  it("el filtro de filas viaja como query", async () => {
    responder("ABIERTA", TODOS);
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByTestId("cifra-esperados");
    await userEvent.click(screen.getByRole("combobox", { name: "Filas" }));
    await userEvent.click(await screen.findByRole("option", { name: "Con error" }));
    await waitFor(() =>
      expect(GET.mock.calls.some((c) => c[0] === "/api/v1/relaciones/{relacion_id}" && c[1].params.query.resultado === "error")).toBe(
        true,
      ),
    );
  });

  it("«Iniciar recepción» enlaza a recepcion/{id} solo con envios.recibir", async () => {
    responder("ABIERTA", TODOS);
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByRole("link", { name: "Iniciar recepción" })).toHaveAttribute("href", "/consola/recepcion/r1");
  });

  it("sin envios.recibir ni relaciones.cerrar no hay acciones", async () => {
    responder("ABIERTA", ["relaciones.ver"]);
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByTestId("cifra-esperados");
    await waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    expect(screen.queryByRole("link", { name: "Iniciar recepción" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Dar por cerrada" })).not.toBeInTheDocument();
    expect(GET.mock.calls.some((c) => c[0] === "/api/v1/actas")).toBe(false);
  });

  it("«Dar por cerrada» pide motivo y llama al cierre con su clave", async () => {
    responder("EN_RECEPCION", TODOS);
    POST.mockResolvedValue(ok(detalle("CERRADA")));
    renderConConsulta(ui, { ruta: RUTA });
    await userEvent.click(await screen.findByRole("button", { name: "Dar por cerrada" }));
    const confirmar = screen.getAllByRole("button", { name: "Dar por cerrada" }).at(-1)!;
    expect(confirmar).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Motivo"), "La cuenta confirmó que no llegan más");
    await userEvent.click(confirmar);
    await waitFor(() => expect(POST).toHaveBeenCalled());
    const [ruta, opciones] = POST.mock.calls[0];
    expect(ruta).toBe("/api/v1/relaciones/{relacion_id}/cierre");
    expect(opciones.body.motivo).toBe("La cuenta confirmó que no llegan más");
    expect(opciones.params.header["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
  });

  it("FALLIDA avisa que no se pudo procesar", async () => {
    responder("FALLIDA", TODOS, { filas: [] });
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText(/No pudimos procesar el archivo/)).toBeInTheDocument();
  });

  it("ABIERTA con codigo_error avisa que el archivo quedó a medias y deja recibir lo creado (ME-02)", async () => {
    responder("ABIERTA", TODOS, { codigo_error: "ERROR_INESPERADO" });
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText(/no se procesó completo/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Iniciar recepción" })).toBeInTheDocument();
  });

  it("una relación de captura se muestra como «Captura en consola», sin archivo", async () => {
    responder("ABIERTA", TODOS, { origen: "CAPTURA", nombre_archivo: null, sha256: null, formato: null, filas: [] });
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByText(/Captura en consola/)).toBeInTheDocument();
    expect(screen.queryByText(/Archivo sin nombre/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Del archivo/)).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Iniciar recepción" })).toBeInTheDocument();
  });

  it("una captura CERRADA no ofrece «Iniciar recepción» (ADR-027 §4)", async () => {
    responder("CERRADA", TODOS, { origen: "CAPTURA", nombre_archivo: null, sha256: null, formato: null, filas: [] });
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByText(/Captura en consola/);
    expect(screen.queryByRole("link", { name: "Iniciar recepción" })).not.toBeInTheDocument();
  });

  it("una relación por archivo CERRADA sigue ofreciendo «Iniciar recepción» (ADR-024)", async () => {
    responder("CERRADA", TODOS);
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByRole("link", { name: "Iniciar recepción" })).toHaveAttribute("href", "/consola/recepcion/r1");
  });

  it("«Imprimir etiquetas» solo aparece con etiquetas.imprimir", async () => {
    responder("ABIERTA", TODOS);
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByRole("link", { name: "Iniciar recepción" });
    expect(screen.queryByRole("button", { name: "Imprimir etiquetas" })).not.toBeInTheDocument();
  });

  it("«Imprimir etiquetas» pide el PDF de la relación con Idempotency-Key y lo abre", async () => {
    URL.createObjectURL = vi.fn(() => "blob:pdf");
    URL.revokeObjectURL = vi.fn();
    const ventana = { location: { href: "about:blank" }, opener: {}, close: vi.fn() };
    const abrir = vi.spyOn(window, "open").mockImplementation(() => ventana as unknown as Window);
    try {
      responder("ABIERTA", [...TODOS, "etiquetas.imprimir"]);
      POST.mockResolvedValue({ data: new Blob(["%PDF"], { type: "application/pdf" }), response: new Response() });
      renderConConsulta(ui, { ruta: RUTA });
      await userEvent.click(await screen.findByRole("button", { name: "Imprimir etiquetas" }));
      expect(abrir).toHaveBeenCalledWith("", "_blank");
      await waitFor(() => expect(ventana.location.href).toBe("blob:pdf"));
      const [ruta, opciones] = POST.mock.calls[0]!;
      expect(ruta).toBe("/api/v1/etiquetas");
      expect(opciones.body).toEqual({ relacion_id: "r1", a_pedido: false });
      expect(opciones.parseAs).toBe("blob");
      expect(opciones.params.header["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
    } finally {
      abrir.mockRestore();
    }
  });

  it("un rechazo de etiquetas muestra el texto de su código, sin valores", async () => {
    responder("ABIERTA", [...TODOS, "etiquetas.imprimir"]);
    POST.mockResolvedValue({ error: { title: "SIN_BULTOS_POR_ETIQUETAR" }, response: new Response(null, { status: 409 }) });
    renderConConsulta(ui, { ruta: RUTA });
    await userEvent.click(await screen.findByRole("button", { name: "Imprimir etiquetas" }));
    expect(await screen.findByText(/No hay bultos por etiquetar/)).toBeInTheDocument();
  });

  it("un 409 CUENTA_CON_CONECTOR al imprimir muestra su texto", async () => {
    responder("ABIERTA", [...TODOS, "etiquetas.imprimir"]);
    POST.mockResolvedValue({ error: { title: "CUENTA_CON_CONECTOR" }, response: new Response(null, { status: 409 }) });
    renderConConsulta(ui, { ruta: RUTA });
    await userEvent.click(await screen.findByRole("button", { name: "Imprimir etiquetas" }));
    expect(await screen.findByText(/La cuenta usa un conector/)).toBeInTheDocument();
  });

  it("ABIERTA sin codigo_error no muestra el aviso de archivo a medias", async () => {
    responder("ABIERTA", TODOS);
    renderConConsulta(ui, { ruta: RUTA });
    await screen.findByTestId("cifra-esperados");
    expect(screen.queryByText(/no se procesó completo/)).not.toBeInTheDocument();
  });
});
