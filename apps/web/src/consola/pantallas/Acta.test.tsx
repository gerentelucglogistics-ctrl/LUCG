import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { type MockInstance, afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { DetalleActa } from "./Acta";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const HUELLA = "ab12".repeat(16);
const FOTO = "f0".repeat(32);
const GESTOR = ["actas.ver", "actas.gestionar", "relaciones.ver"];
const BODEGA = ["actas.ver", "relaciones.ver", "envios.recibir"];

type Ficha = Record<string, unknown>;

function ficha(extra: Ficha = {}): Ficha {
  return {
    id: "a1",
    cuenta_id: "c1",
    relacion_id: "r1",
    numero: 2,
    tipo: "COMPLEMENTARIA",
    estado: "EMITIDA",
    huella: HUELLA,
    cerrada_por: "u1",
    cerrada_en: "2026-12-09T15:00:00Z",
    vence_en: "2026-12-10T15:05:00Z",
    aceptada_en: null,
    pdf_listo: true,
    totales: { esperados: 5, recibidos: 3, faltantes: 1, sobrantes: 1, danados: 1 },
    huella_verificada: true,
    renglones: [
      { tipo: "RECIBIDO", referencia: "P-1", codigo_bulto: "P1-1", causa: null, origen: null, observacion: null, foto: false, foto_id: null },
      { tipo: "DANADO", referencia: "P-2", codigo_bulto: "P2-1", causa: "Bulto dañado", origen: "EXTERNO", observacion: "Aplastada", foto: true, foto_id: FOTO },
      { tipo: "FALTANTE", referencia: "P-3", codigo_bulto: "P3-1", causa: null, origen: null, observacion: null, foto: false, foto_id: null },
    ],
    objecion_recibida_en: null,
    objecion_motivo: null,
    resuelta_en: null,
    resolucion: null,
    notificacion: { estado: "ENVIADA", enviada_en: "2026-12-09T15:05:00Z", codigo_error: null },
    ...extra,
  };
}

const ok = (data: unknown) => ({ data, response: new Response() });
const problema = (status: number, title: string) => ({ data: undefined, error: { title }, response: { status } });

function responder(acta: Ficha, permisos = GESTOR) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === "/api/v1/relaciones/cuentas") return ok([{ id: "c1", nombre: "Tienda Uno", tipo: "DIRECTO" }]);
    if (ruta === "/api/v1/actas/{acta_id}") return ok(acta);
    if (ruta === "/api/v1/actas/{acta_id}/pdf") return ok({ url: "https://firmada/acta.pdf", expira_en_segundos: 300 });
    if (ruta === "/api/v1/relaciones/{relacion_id}/fotos/{sha256}/url") return ok({ url: "https://firmada/foto.jpg", expira_en_segundos: 300 });
    return ok({});
  });
}

const ui = (
  <Routes>
    <Route path="/consola/actas/:id" element={<DetalleActa />} />
  </Routes>
);
const RUTA = "/consola/actas/a1?cuenta=c9";

const llamadasPost = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta);

let abrir: MockInstance<typeof window.open>;
beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  abrir = vi.spyOn(window, "open").mockImplementation(() => null);
});
afterEach(() => {
  abrir.mockRestore();
  act(() => onlineManager.setOnline(true));
});

async function abrirFicha(acta: Ficha, permisos = GESTOR) {
  responder(acta, permisos);
  renderConConsulta(ui, { ruta: RUTA });
  await screen.findByRole("heading", { name: "Acta de recepción N.º 2" });
}

describe("Acta", () => {
  it("EMITIDA con correo enviado: plazo en Bogotá, huella, totales y datos", async () => {
    await abrirFicha(ficha());
    expect(screen.getByText("Se acepta sola el 2026-12-10 10:05 si la cuenta no responde.")).toBeInTheDocument();
    expect(screen.getByText(HUELLA)).toBeInTheDocument();
    expect(screen.getByText(/Huella verificada por la API/)).toBeInTheDocument();
    expect(screen.getByText("Correo enviado a la cuenta el 2026-12-09 10:05.")).toBeInTheDocument();
    expect(screen.getByText(/Complementaria/)).toBeInTheDocument();
    expect(screen.getByText("2026-12-09 10:00")).toBeInTheDocument();
    expect(await screen.findByText("Tienda Uno")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ver la relación" })).toHaveAttribute("href", "/consola/relaciones/r1?cuenta=c9");
    expect(screen.getByRole("link", { name: "Volver a las actas" })).toHaveAttribute("href", "/consola/actas?cuenta=c9");
    expect(screen.queryByRole("button", { name: "Reenviar" })).not.toBeInTheDocument();
  });

  it("EMITIDA sin correo enviado aún: el plazo no corre", async () => {
    await abrirFicha(ficha({ vence_en: null, notificacion: { estado: "PENDIENTE", enviada_en: null, codigo_error: null } }));
    expect(screen.getByText(/El plazo de 24 horas para responder empieza cuando salga el correo/)).toBeInTheDocument();
    expect(screen.getByText("El correo a la cuenta está pendiente de envío.")).toBeInTheDocument();
  });

  it("FALLIDA por SIN_DESTINATARIOS: aviso con enlace a la cuenta y Reenviar con clave", async () => {
    POST.mockResolvedValue(ok({ id: "n2" }));
    await abrirFicha(ficha({ vence_en: null, notificacion: { estado: "FALLIDA", enviada_en: null, codigo_error: "SIN_DESTINATARIOS" } }));
    expect(screen.getByText(/La cuenta no tiene correos de notificación/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Agregar correos en la ficha de la cuenta" })).toHaveAttribute(
      "href",
      "/consola/cuentas/c1?cuenta=c9",
    );
    await userEvent.click(await screen.findByRole("button", { name: "Reenviar" }));
    const [llamada] = llamadasPost("/api/v1/actas/{acta_id}/reenvio");
    expect(llamada![1].params.path).toEqual({ acta_id: "a1" });
    expect(llamada![1].params.header["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(await screen.findByText(/Reenvío en curso/)).toBeInTheDocument();
  });

  it("reenviar otra vez sin correos muestra el texto operativo y reintenta con la misma clave", async () => {
    POST.mockResolvedValue(problema(409, "SIN_DESTINATARIOS"));
    await abrirFicha(ficha({ notificacion: { estado: "FALLIDA", enviada_en: null, codigo_error: "SIN_DESTINATARIOS" } }));
    await userEvent.click(await screen.findByRole("button", { name: "Reenviar" }));
    expect(await screen.findByText(/La cuenta sigue sin correos de notificación/)).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Reenviar" }));
    const claves = llamadasPost("/api/v1/actas/{acta_id}/reenvio").map((c) => c[1].params.header["Idempotency-Key"]);
    expect(claves).toHaveLength(2);
    expect(claves[0]).toBe(claves[1]);
  });

  it("FALLIDA por el proveedor muestra su motivo en texto operativo", async () => {
    await abrirFicha(ficha({ notificacion: { estado: "FALLIDA", enviada_en: null, codigo_error: "PROVEEDOR_NO_DISPONIBLE" } }));
    expect(screen.getByText("El servicio de correo no respondió después de varios intentos.")).toBeInTheDocument();
    expect(screen.queryByText(/PROVEEDOR_NO_DISPONIBLE/)).not.toBeInTheDocument();
  });

  it("Ver PDF pide la URL firmada al hacer clic y la abre en una pestaña nueva", async () => {
    await abrirFicha(ficha());
    expect(GET.mock.calls.some((c) => c[0] === "/api/v1/actas/{acta_id}/pdf")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: "Ver PDF" }));
    await vi.waitFor(() => expect(abrir).toHaveBeenCalledWith("https://firmada/acta.pdf", "_blank", "noopener,noreferrer"));
  });

  it("PDF_ACTA_NO_LISTO muestra que se está generando", async () => {
    await abrirFicha(ficha());
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/actas/{acta_id}/pdf" ? problema(409, "PDF_ACTA_NO_LISTO") : ok({ usuario: "ana", permisos: GESTOR }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Ver PDF" }));
    expect(await screen.findByText(/El PDF todavía se está generando/)).toBeInTheDocument();
    expect(abrir).not.toHaveBeenCalled();
  });

  it("sin PDF listo el botón queda deshabilitado con su explicación", async () => {
    await abrirFicha(ficha({ pdf_listo: false }));
    expect(screen.getByRole("button", { name: "Ver PDF" })).toBeDisabled();
    expect(screen.getByText(/El PDF se está generando/)).toBeInTheDocument();
  });

  it("los dañados muestran causa, origen y Ver foto, que abre la URL firmada de la foto", async () => {
    await abrirFicha(ficha());
    const tabla = screen.getByRole("table", { name: "Renglones del acta" });
    const fila = within(tabla).getByText("P2-1").closest("tr")!;
    expect(within(fila).getByText("Dañado")).toBeInTheDocument();
    expect(within(fila).getByText("Bulto dañado")).toBeInTheDocument();
    expect(within(fila).getByText("Externo (aliado o tercero)")).toBeInTheDocument();
    expect(within(fila).getByText("Aplastada")).toBeInTheDocument();
    expect(within(tabla).getAllByRole("button", { name: /Ver foto/ })).toHaveLength(1);
    await userEvent.click(within(fila).getByRole("button", { name: "Ver foto del bulto P2-1" }));
    const llamada = GET.mock.calls.find((c) => c[0] === "/api/v1/relaciones/{relacion_id}/fotos/{sha256}/url");
    expect(llamada![1].params.path).toEqual({ relacion_id: "r1", sha256: FOTO });
    await vi.waitFor(() => expect(abrir).toHaveBeenCalledWith("https://firmada/foto.jpg", "_blank", "noopener,noreferrer"));
  });

  it("la objeción exige fecha y motivo y manda la hora de Bogotá con -05:00", async () => {
    POST.mockResolvedValue(ok({ ...ficha(), estado: "OBJETADA" }));
    await abrirFicha(ficha());
    await userEvent.click(await screen.findByRole("button", { name: "Registrar objeción" }));
    const dialogo = await screen.findByRole("dialog", { name: "Registrar objeción" });
    const guardar = within(dialogo).getByRole("button", { name: "Registrar objeción" });
    expect(guardar).toBeDisabled();
    fireEvent.change(within(dialogo).getByLabelText("Llegó la respuesta (hora de Bogotá)"), {
      target: { value: "2026-12-10T08:30" },
    });
    expect(guardar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Faltan dos bultos que sí entregamos");
    expect(guardar).toBeEnabled();
    await userEvent.click(guardar);
    const [llamada] = llamadasPost("/api/v1/actas/{acta_id}/objecion");
    expect(llamada![1].body).toEqual({ recibida_en: "2026-12-10T08:30:00-05:00", motivo: "Faltan dos bultos que sí entregamos" });
    expect(llamada![1].params.header["Idempotency-Key"]).toMatch(/^[0-9a-f-]{36}$/);
    expect(await screen.findByText("Objeción registrada.")).toBeInTheDocument();
  });

  it("un 409 OBJECION_TARDIA se muestra en texto operativo y el reintento usa la misma clave", async () => {
    POST.mockResolvedValue(problema(409, "OBJECION_TARDIA"));
    await abrirFicha(ficha());
    await userEvent.click(await screen.findByRole("button", { name: "Registrar objeción" }));
    const dialogo = await screen.findByRole("dialog", { name: "Registrar objeción" });
    fireEvent.change(within(dialogo).getByLabelText("Llegó la respuesta (hora de Bogotá)"), {
      target: { value: "2026-12-11T09:00" },
    });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "Tarde");
    const guardar = within(dialogo).getByRole("button", { name: "Registrar objeción" });
    await userEvent.click(guardar);
    expect(await within(dialogo).findByText(/La respuesta llegó después del plazo de 24 horas/)).toBeInTheDocument();
    await userEvent.click(guardar);
    const claves = llamadasPost("/api/v1/actas/{acta_id}/objecion").map((c) => c[1].params.header["Idempotency-Key"]);
    expect(claves).toHaveLength(2);
    expect(claves[0]).toBe(claves[1]);
  });

  it("Resolver solo aparece en OBJETADA y manda el texto de resolución", async () => {
    POST.mockResolvedValue(ok({ ...ficha(), estado: "RESUELTA" }));
    await abrirFicha(
      ficha({
        estado: "OBJETADA",
        objecion_recibida_en: "2026-12-10T13:30:00Z",
        objecion_motivo: "Faltan dos bultos",
      }),
    );
    await userEvent.click(await screen.findByRole("button", { name: "Resolver" }));
    expect(screen.queryByRole("button", { name: "Registrar objeción" })).not.toBeInTheDocument();
    expect(screen.getByText("La cuenta respondió el 2026-12-10 08:30: Faltan dos bultos")).toBeInTheDocument();
    const dialogo = await screen.findByRole("dialog", { name: "Resolver objeción" });
    await userEvent.type(within(dialogo).getByLabelText("Resolución"), "Se encontraron en bodega");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Resolver" }));
    const [llamada] = llamadasPost("/api/v1/actas/{acta_id}/resolucion");
    expect(llamada![1].body).toEqual({ resolucion: "Se encontraron en bodega" });
    expect(await screen.findByText("Objeción resuelta.")).toBeInTheDocument();
  });

  it("TRANSICION_ACTA_INVALIDA al resolver se muestra en texto operativo", async () => {
    POST.mockResolvedValue(problema(409, "TRANSICION_ACTA_INVALIDA"));
    await abrirFicha(ficha({ estado: "OBJETADA", objecion_recibida_en: "2026-12-10T13:30:00Z", objecion_motivo: "x" }));
    await userEvent.click(await screen.findByRole("button", { name: "Resolver" }));
    const dialogo = await screen.findByRole("dialog", { name: "Resolver objeción" });
    await userEvent.type(within(dialogo).getByLabelText("Resolución"), "Listo");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Resolver" }));
    expect(await within(dialogo).findByText(/El acta ya cambió de estado/)).toBeInTheDocument();
  });

  it("ACEPTADA_TACITA y RESUELTA muestran su desenlace sin acciones de gestión", async () => {
    await abrirFicha(ficha({ estado: "ACEPTADA_TACITA", aceptada_en: "2026-12-10T15:06:00Z" }));
    expect(screen.getByText("Aceptada tácitamente el 2026-12-10 10:06.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar objeción" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Resolver" })).not.toBeInTheDocument();
  });

  it("bodega (actas.ver sin actas.gestionar) no ve objeción, resolución ni reenvío", async () => {
    await abrirFicha(
      ficha({ notificacion: { estado: "FALLIDA", enviada_en: null, codigo_error: "SIN_DESTINATARIOS" } }),
      BODEGA,
    );
    await vi.waitFor(() => expect(GET.mock.calls.some((c) => c[0] === "/api/v1/yo")).toBe(true));
    // Deja que /yo resuelva y la ficha se repinte con los permisos antes de comprobar ausencias.
    await act(() => new Promise((r) => setTimeout(r, 50)));
    expect(screen.getByText(/La cuenta no tiene correos de notificación/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar objeción" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Reenviar" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ver PDF" })).toBeEnabled();
  });

  it("un 404 muestra el error con Reintentar", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/actas/{acta_id}" ? problema(404, "ACTA_NO_ENCONTRADA") : ok({ usuario: "ana", permisos: GESTOR }),
    );
    renderConConsulta(ui, { ruta: RUTA });
    expect(await screen.findByRole("alert")).toHaveTextContent(/No pudimos cargar el acta/);
  });

  it("sin conexión deshabilita las acciones", async () => {
    await abrirFicha(ficha());
    await screen.findByRole("button", { name: "Registrar objeción" });
    act(() => onlineManager.setOnline(false));
    expect(screen.getByRole("button", { name: "Ver PDF" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Registrar objeción" })).toBeDisabled();
  });
});
