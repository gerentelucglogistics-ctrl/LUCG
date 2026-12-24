import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { descargar } from "../lib/descargar";
import { renderConConsulta } from "../lib/prueba";
import LoteDevolucion from "./LoteDevolucion";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
vi.mock("../lib/escaner", () => ({ iniciarEscaneo: vi.fn(async () => () => undefined) }));
vi.mock("../lib/descargar", () => ({ descargar: vi.fn(async () => undefined) }));

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

const DETALLE = "/api/v1/devoluciones/lotes/{lote_id}";
const BULTOS = "/api/v1/devoluciones/lotes/{lote_id}/bultos";
const PDF = "/api/v1/devoluciones/lotes/{lote_id}/pdf";
const SALIDA = "/api/v1/devoluciones/lotes/{lote_id}/salida";
const REENVIO = "/api/v1/devoluciones/lotes/{lote_id}/notificacion";

const ACTA = {
  numero: 12,
  cerrada_en: "2026-12-21T15:00:00Z",
  cerrada_por_nombre: "Ana Bodega",
  envios: 3,
  bultos: 4,
  huella: "abc123",
};

const SALIDA_LUCG = {
  modalidad: "LUCG_ENVIA",
  transportador: "Coordinadora",
  placa: "ABC123",
  guia_transportador: "TR-9",
  listo_en: null,
  salida_en: "2026-12-22T15:00:00Z",
  registrada_por_nombre: "Carla Coordina",
};

function bulto(n: number, extra: Record<string, unknown> = {}) {
  return {
    bulto_id: `b${n}`,
    envio_id: `e${n}`,
    guia: `LUCG-00010${n}`,
    referencia: `REF-${n}`,
    codigo_mostrado: `LUCG-00010${n}-1`,
    motivo: "No contesta",
    leido_por_nombre: "Ana Bodega",
    leido_en: "2026-12-21T14:00:00Z",
    estado_operativo: "EN_DEVOLUCION",
    estado_nombre: "En proceso de devolución al remitente",
    grupo_panel: "NOVEDAD",
    marcas: [] as string[],
    acciones: [] as string[],
    ...extra,
  };
}

function ficha(extra: Record<string, unknown> = {}) {
  return {
    id: "l1",
    numero: 12,
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    estado: "CERRADO",
    referencia_aliado: null,
    abierto_en: "2026-12-20T15:00:00Z",
    anulado_en: null,
    motivo_anulacion: null,
    envios: 3,
    avance: { en_lote: 4, por_escanear: 0, envios_incompletos: 0 },
    puede_cerrar: false,
    razones: [],
    cambiaron: [],
    envios_para_otro_lote: 0,
    acta: ACTA,
    pdf_listo: true,
    salida: null,
    correo: null,
    recibos: [] as unknown[],
    diferencias: [] as unknown[],
    entregados_por_imile: [] as unknown[],
    acciones_permitidas: ["REGISTRAR_SALIDA", "EDITAR_REFERENCIA"],
    ...extra,
  };
}

const COORDINADOR = ["devoluciones.ver", "devoluciones.armar", "devoluciones.confirmar"];
const BODEGA = ["devoluciones.ver", "devoluciones.armar"];

let permisos: string[];
let detalle: unknown;
let bultos: ReturnType<typeof bulto>[];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  vi.mocked(descargar).mockClear();
  permisos = COORDINADOR;
  detalle = ficha();
  bultos = [bulto(1), bulto(2)];
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === DETALLE) return ok(detalle);
    if (ruta === BULTOS) return ok({ total: bultos.length, posicion: 0, limite: 50, items: bultos });
    if (ruta === PDF) return ok({ url: "https://firmada/acta.pdf", expira_en_segundos: 300 });
    return ok({});
  });
});

afterEach(() => vi.restoreAllMocks());

function abrir() {
  renderConConsulta(
    <Routes>
      <Route path="/consola/bodega/devoluciones/lotes/:id" element={<LoteDevolucion />} />
    </Routes>,
    { ruta: "/consola/bodega/devoluciones/lotes/l1?cuenta=c9" },
  );
}

/** La página con el perfil ya cargado: «Agregar referencia» solo sale con los permisos en la mano. */
async function abrirCargada() {
  abrir();
  await screen.findByRole("button", { name: "Agregar referencia" });
}

const seccion = (nombre: string) => within(screen.getByRole("region", { name: nombre }));
const RECIBO = "/consola/bodega/devoluciones/lotes/l1/recibo?cuenta=c9";

describe("lote cerrado: la acción principal según el estado", () => {
  it.each(["CERRADO", "LISTO_PARA_RECOGER"])("%s: registrar salida, con el acta y el Excel", async (estado) => {
    detalle = ficha({ estado });
    await abrirCargada();
    expect(screen.getByRole("button", { name: "Registrar salida" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Ver acta en PDF" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Descargar Excel" })).toBeEnabled();
    expect(screen.queryByRole("link", { name: /Confirmar/ })).not.toBeInTheDocument();
  });

  it.each([
    ["CON_SALIDA", "Confirmar recibo"],
    ["CON_DIFERENCIAS", "Confirmar lo que apareció"],
  ])("%s: «%s» lleva a la ruta del recibo", async (estado, texto) => {
    detalle = ficha({ estado, salida: SALIDA_LUCG, acciones_permitidas: ["CONFIRMAR_RECIBO", "EDITAR_REFERENCIA"] });
    await abrirCargada();
    expect(screen.getByRole("link", { name: texto })).toHaveAttribute("href", RECIBO);
    expect(screen.queryByRole("button", { name: "Registrar salida" })).not.toBeInTheDocument();
    expect(screen.queryByText("Falta que el coordinador confirme el recibo.")).not.toBeInTheDocument();
  });

  it("sin devoluciones.confirmar dice qué falta en vez del enlace", async () => {
    permisos = BODEGA;
    detalle = ficha({ estado: "CON_SALIDA", salida: SALIDA_LUCG, acciones_permitidas: ["CONFIRMAR_RECIBO"] });
    abrir();
    expect(await screen.findByText("Falta que el coordinador confirme el recibo.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Confirmar recibo" })).not.toBeInTheDocument();
  });

  it.each(["RECIBIDO", "SIN_RECIBO"])("%s: solo acta y Excel", async (estado) => {
    detalle = ficha({ estado, salida: SALIDA_LUCG, acciones_permitidas: [] });
    abrir();
    expect(await screen.findByRole("button", { name: "Ver acta en PDF" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descargar Excel" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar salida" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Confirmar/ })).not.toBeInTheDocument();
    const aviso = screen.queryByText("Ningún bulto quedó por recibir: revisa su situación abajo.");
    expect(aviso === null).toBe(estado === "RECIBIDO");
  });

  it("ANULADO: solo fecha y motivo", async () => {
    detalle = ficha({
      estado: "ANULADO",
      acta: null,
      anulado_en: "2026-12-21T15:00:00Z",
      motivo_anulacion: "Se armó por error",
      acciones_permitidas: [],
    });
    abrir();
    expect(await screen.findByText(/^Anulado el .*: Se armó por error$/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /acta|Excel|salida/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { level: 2 })).not.toBeInTheDocument();
  });

  it("registrar la salida abre el diálogo y lo cierra al pasar", async () => {
    POST.mockImplementation(async () => {
      detalle = ficha({ estado: "CON_SALIDA", salida: SALIDA_LUCG, acciones_permitidas: ["CONFIRMAR_RECIBO"] });
      return ok({});
    });
    detalle = ficha({
      estado: "LISTO_PARA_RECOGER",
      salida: { ...SALIDA_LUCG, modalidad: "CUENTA_RECOGE", salida_en: null, listo_en: "2026-12-21T16:00:00Z" },
    });
    await abrirCargada();
    await userEvent.click(screen.getByRole("button", { name: "Registrar salida" }));
    const dialogo = await screen.findByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Registrar salida" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(POST.mock.calls[0][0]).toBe(SALIDA);
    expect(await screen.findByRole("link", { name: "Confirmar recibo" })).toBeInTheDocument();
  });
});

describe("lote cerrado: acta, PDF y Excel (D-10, D-17)", () => {
  it("muestra el acta, su huella y que no cambió", async () => {
    abrir();
    await screen.findByRole("region", { name: "Acta de devolución N.º 12" });
    const acta = seccion("Acta de devolución N.º 12");
    expect(acta.getByText("Cerrada por").parentElement).toHaveTextContent("Ana Bodega");
    expect(acta.getByText("Bultos").parentElement).toHaveTextContent("4");
    expect(acta.getByText("El acta no cambió desde que se emitió.")).toBeInTheDocument();
    expect(acta.getByText("abc123")).toBeInTheDocument();
  });

  it("pide la URL firmada al hacer clic y la abre en otra pestaña", async () => {
    const abrirVentana = vi.spyOn(window, "open").mockReturnValue(null);
    abrir();
    const boton = await screen.findByRole("button", { name: "Ver acta en PDF" });
    expect(GET.mock.calls.some((c) => c[0] === PDF)).toBe(false);
    await userEvent.click(boton);
    await waitFor(() =>
      expect(abrirVentana).toHaveBeenCalledWith("https://firmada/acta.pdf", "_blank", "noopener,noreferrer"),
    );
  });

  it("con el PDF en proceso el botón está deshabilitado y dice por qué", async () => {
    detalle = ficha({ pdf_listo: false });
    abrir();
    const boton = await screen.findByRole("button", { name: "Ver acta en PDF" });
    expect(boton).toBeDisabled();
    expect(boton).toHaveAccessibleDescription("El PDF se está generando. Se habilita en unos segundos.");
    expect(screen.getByRole("button", { name: "Descargar Excel" })).toBeEnabled();
  });

  it("descarga el Excel, también con permisos de bodega, y avisa si falla", async () => {
    permisos = BODEGA;
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Descargar Excel" }));
    expect(vi.mocked(descargar).mock.calls[0][1]).toBe("devolucion-12.xlsx");
    vi.mocked(descargar).mockRejectedValueOnce(new Error("ERROR"));
    await userEvent.click(screen.getByRole("button", { name: "Descargar Excel" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("No pudimos descargar el Excel.");
  });

  it("si la huella no coincide avisa y no hay PDF ni Excel", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === DETALLE ? falla("INTEGRIDAD_LOTE", 500) : ok({ usuario: "ana", permisos }),
    );
    abrir();
    expect(await screen.findByRole("alert")).toHaveTextContent("El acta no coincide con su huella. Avisa a soporte.");
    expect(screen.queryByRole("button", { name: /PDF|Excel/ })).not.toBeInTheDocument();
  });
});

describe("lote cerrado: salida y correo (D-09, D-13)", () => {
  it("muestra los datos de la salida", async () => {
    detalle = ficha({ estado: "CON_SALIDA", salida: SALIDA_LUCG, acciones_permitidas: [] });
    abrir();
    await screen.findByRole("region", { name: "Salida" });
    const salida = seccion("Salida");
    expect(salida.getByText("Modalidad").parentElement).toHaveTextContent("LUCG lo envía");
    expect(salida.getByText("Transportador").parentElement).toHaveTextContent("Coordinadora");
    expect(salida.getByText("Placa").parentElement).toHaveTextContent("ABC123");
    expect(salida.getByText("Guía del transportador").parentElement).toHaveTextContent("TR-9");
    expect(salida.getByText("Hora").parentElement).toHaveTextContent("2026-12-22 10:00");
    expect(salida.getByText("Registrada por").parentElement).toHaveTextContent("Carla Coordina");
  });

  it("listo para recoger no pinta los datos que no hay", async () => {
    detalle = ficha({
      estado: "LISTO_PARA_RECOGER",
      salida: {
        modalidad: "CUENTA_RECOGE",
        transportador: null,
        placa: null,
        guia_transportador: null,
        listo_en: "2026-12-21T16:00:00Z",
        salida_en: null,
        registrada_por_nombre: null,
      },
    });
    abrir();
    await screen.findByRole("region", { name: "Salida" });
    const salida = seccion("Salida");
    expect(salida.getByText("Listo para recoger desde").parentElement).toHaveTextContent("2026-12-21 11:00");
    expect(salida.queryByText(/Transportador|Placa|Hora|Registrada por/)).not.toBeInTheDocument();
  });

  it.each([
    [null, "Aún no se ha enviado el correo a la cuenta."],
    [{ estado: "PENDIENTE", enviada_en: null }, "El correo a la cuenta está pendiente de envío."],
    [{ estado: "ENVIADA", enviada_en: "2026-12-22T15:05:00Z" }, "Correo enviado a la cuenta el 2026-12-22 10:05."],
  ])("correo %#", async (correo, texto) => {
    detalle = ficha({ correo: correo && { codigo_error: null, destinatarios: 1, sin_correos: false, ...correo } });
    abrir();
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reenviar" })).not.toBeInTheDocument();
  });

  const fallido = (sin_correos: boolean) => ({
    estado: "FALLIDA",
    enviada_en: null,
    codigo_error: sin_correos ? "SIN_DESTINATARIOS" : "ERROR",
    destinatarios: sin_correos ? 0 : 1,
    sin_correos,
  });

  it("correo fallido: se reenvía y queda en curso", async () => {
    detalle = ficha({ correo: fallido(false), acciones_permitidas: ["REENVIAR_CORREO", "EDITAR_REFERENCIA"] });
    POST.mockImplementation(async () => {
      detalle = ficha({ correo: { ...fallido(false), estado: "PENDIENTE" } });
      return ok({ id: "n2", lote_id: "l1" });
    });
    await abrirCargada();
    expect(screen.getByText("El servicio de correo no respondió después de varios intentos.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reenviar" }));
    expect(await screen.findByText("Reenvío en curso. El estado se actualiza al salir el correo.")).toBeInTheDocument();
    expect(await screen.findByText("El correo a la cuenta está pendiente de envío.")).toBeInTheDocument();
    expect(POST.mock.calls[0][0]).toBe(REENVIO);
    expect(POST.mock.calls[0][1].params.header["Idempotency-Key"]).toBeTruthy();
  });

  it("correo fallido sin destinatarios: enlaza a la ficha; bodega no puede reenviar", async () => {
    permisos = BODEGA;
    detalle = ficha({ correo: fallido(true), acciones_permitidas: ["REENVIAR_CORREO", "EDITAR_REFERENCIA"] });
    await abrirCargada();
    expect(screen.getByRole("link", { name: "Agregar correos en la ficha de la cuenta" })).toHaveAttribute(
      "href",
      "/consola/cuentas/c1?cuenta=c9",
    );
    expect(screen.queryByRole("button", { name: "Reenviar" })).not.toBeInTheDocument();
  });
});

describe("lote cerrado: IMILE y bultos del lote (D-15)", () => {
  it("avisa qué reportó IMILE como entregado, solo si hay", async () => {
    const entregado = bulto(1, { marcas: ["ENTREGADO_POR_IMILE"] });
    detalle = ficha({ entregados_por_imile: [entregado, { ...entregado, bulto_id: "b9" }, bulto(2)] });
    abrir();
    expect(
      await screen.findByText("IMILE lo reportó entregado: LUCG-000101, LUCG-000102. El acta no cambia."),
    ).toBeInTheDocument();
  });

  it("sin entregas de IMILE no hay aviso", async () => {
    abrir();
    await screen.findByRole("region", { name: "Bultos del lote" });
    expect(screen.queryByText(/IMILE lo reportó entregado/)).not.toBeInTheDocument();
  });

  it("lista los bultos con su situación de hoy y sus marcas", async () => {
    bultos = [bulto(1, { marcas: ["ENTREGADO_POR_IMILE"], estado_nombre: "Entregado", grupo_panel: "ENTREGADO" })];
    abrir();
    const tabla = await screen.findByRole("table", { name: "Bultos del lote" });
    const fila = within(tabla).getAllByRole("row")[1];
    expect(fila).toHaveTextContent("LUCG-000101");
    expect(fila).toHaveTextContent("REF-1");
    expect(fila).toHaveTextContent("No contesta");
    expect(fila).toHaveTextContent("Entregado");
    expect(fila).toHaveTextContent("IMILE lo reportó entregado");
    expect(screen.getByText("La situación se actualiza; el acta no cambia.")).toBeInTheDocument();
  });
});
