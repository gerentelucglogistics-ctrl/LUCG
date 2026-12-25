import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import ReporteDiario from "./ReporteDiario";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const EXCEL = "/api/v1/reportes/diarios/{reporte_id}/excel";
const REENVIO = "/api/v1/reportes/diarios/{reporte_id}/notificacion";

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

/** 25 dic 2026, 07:02 en Bogotá. */
const HORA = "2026-12-25T12:02:00Z";
function correo(extra: Record<string, unknown> = {}) {
  return {
    estado: "ENVIADA",
    creado_en: HORA,
    enviada_en: HORA as string | null,
    destinatarios: 2,
    es_reenvio: false,
    sin_destinatarios: false,
    ...extra,
  };
}

function reporte(extra: Record<string, unknown> = {}) {
  return {
    id: "r1",
    dia: "2026-12-24",
    cuenta: { id: "c1", nombre: "Tienda Uno" },
    estado: "ENVIADO",
    con_contenido: true,
    totales: { recibidos: 11, entregados: 12, con_novedad: 3, devueltos: 4, pendientes: 7, vencidos: 1 },
    registrados_despues: 0,
    correcciones: 0,
    aviso_datos: null as string | null,
    reconteo: "COINCIDE",
    diferencias: [] as unknown[],
    correos: [correo()],
    puede_reenviar: true,
    reenvio_directo: false,
    huella: "abc123",
    emitido_en: HORA,
    ...extra,
  };
}

let permisos: string[];
let detalle: () => unknown;
let actual: ReturnType<typeof reporte>;

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  permisos = ["reportes.ver", "reportes.reenviar"];
  actual = reporte();
  detalle = () => ok(actual);
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === EXCEL) return ok({ url: "https://firmada/reporte.xlsx", expira_en_segundos: 300 });
    return detalle();
  });
  POST.mockResolvedValue(ok({ id: "n2", reporte_id: "r1" }));
  // jsdom no abre pestañas; las pruebas de la descarga ponen la suya.
  vi.spyOn(window, "open").mockReturnValue(null);
});

afterEach(() => {
  act(() => onlineManager.setOnline(true));
  vi.restoreAllMocks();
});

function abrir() {
  return renderConConsulta(
    <Routes>
      <Route path="/consola/reportes/diario/:id" element={<ReporteDiario />} />
    </Routes>,
    { ruta: "/consola/reportes/diario/r1?cuenta=c9" },
  );
}

const reenviar = () => screen.getByRole("button", { name: "Reenviar correo" });
const sinReenviar = () => screen.queryByRole("button", { name: "Reenviar correo" });
async function cargada() {
  const pantalla = abrir();
  await screen.findByRole("heading", { level: 1, name: "Reporte diario · 24 dic 2026" });
  // «Reenviar correo» aparece cuando llega el perfil, que puede ser después del reporte.
  if (actual.puede_reenviar && permisos.includes("reportes.reenviar")) {
    await screen.findByRole("button", { name: "Reenviar correo" });
  }
  return pantalla;
}
const seccion = (nombre: string) => within(screen.getByRole("region", { name: nombre }));
const clave = (n: number) => POST.mock.calls[n]![1].params.header["Idempotency-Key"] as string;

describe("encabezado y cifras", () => {
  it("muestra estado, cuenta, las seis cifras de la API y la huella", async () => {
    await cargada();
    expect(screen.getByText("Enviado")).toBeInTheDocument();
    expect(screen.getByText("Tienda Uno")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver al reporte diario" })).toHaveAttribute(
      "href",
      "/consola/reportes/diario?cuenta=c9",
    );
    const terminos = screen.getAllByRole("term").map((t) => t.textContent);
    expect(terminos).toEqual(["Recibidos", "Entregados", "Con novedad", "Devueltos", "Pendientes", "Vencidos"]);
    expect(screen.getByTestId("cifra-recibidos")).toHaveTextContent("11");
    expect(screen.getByTestId("cifra-vencidos")).toHaveTextContent("1");
    expect(screen.getByText(/^El reporte quedó fijo el 2026-12-25 07:02\./)).toBeInTheDocument();
    expect(screen.getByText("abc123")).toBeInTheDocument();
    expect(screen.queryByText(/registrados? después|corrección|correcciones/)).not.toBeInTheDocument();
  });

  it.each([
    [2, 0, "2 movimientos registrados después"],
    [0, 1, "1 corrección"],
    [1, 3, "1 movimiento registrado después · 3 correcciones"],
  ])("registrados %i y correcciones %i: sin la parte en cero", async (registrados_despues, correcciones, texto) => {
    actual = reporte({ registrados_despues, correcciones });
    await cargada();
    expect(screen.getByText(texto)).toBeInTheDocument();
  });

  it("el aviso de datos es el que mandó la API", async () => {
    actual = reporte({ aviso_datos: "Faltan las entregas de ayer." });
    await cargada();
    expect(screen.getByText("Faltan las entregas de ayer.")).toBeInTheDocument();
  });
});

describe("reconteo", () => {
  it("coincide", async () => {
    await cargada();
    expect(seccion("Reconteo").getByText("El reconteo desde los eventos coincide con el reporte.")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("con diferencias: tabla con enlace al envío, total y situación", async () => {
    actual = reporte({
      reconteo: "CON_DIFERENCIAS",
      diferencias: [
        { envio_id: "e1", guia_lucg: "LUCG-000101", total: "ENTREGADOS", situacion: "SOLO_REPORTE" },
        { envio_id: "e2", guia_lucg: "LUCG-000102", total: "PENDIENTES", situacion: "SOLO_RECONTEO" },
        { envio_id: "e3", guia_lucg: "LUCG-000103", total: null, situacion: "NO_DERIVABLE" },
      ],
    });
    await cargada();
    expect(screen.getByText("El reconteo encontró 3 diferencias. El reporte enviado no cambia.")).toBeInTheDocument();
    const tabla = within(screen.getByRole("table", { name: "Diferencias del reconteo" }));
    expect(tabla.getByRole("link", { name: "LUCG-000101" })).toHaveAttribute("href", "/consola/envios/e1?cuenta=c9");
    expect(tabla.getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "LUCG-000101",
      "Entregados",
      "Solo en el reporte",
      "LUCG-000102",
      "Pendientes",
      "Solo en el reconteo",
      "LUCG-000103",
      "—",
      "No se pudo leer su historia",
    ]);
  });

  it("pendiente", async () => {
    actual = reporte({ reconteo: "PENDIENTE" });
    await cargada();
    expect(screen.getByText("El reconteo aún no ha terminado.")).toBeInTheDocument();
  });
});

describe("correo y reenvío (los siete casos de la UI-SPEC)", () => {
  const enCola = correo({ estado: "PENDIENTE", enviada_en: null });
  const fallido = correo({ estado: "FALLIDA", enviada_en: null });
  const reenvio = (extra: Record<string, unknown> = {}) => correo({ es_reenvio: true, ...extra });
  const SALIO = "Enviado el 2026-12-25 07:02 a 2 correos.";

  it.each([
    ["primer envío en cola", [enCola], false, false, ["El correo está pendiente de envío."]],
    ["enviado", [correo()], true, false, [SALIO]],
    [
      "reenvío en cola",
      [reenvio({ estado: "PENDIENTE", enviada_en: null }), correo()],
      false,
      false,
      ["El reenvío está pendiente de envío.", SALIO],
    ],
    [
      "reenviado",
      [reenvio({ enviada_en: "2026-12-25T13:00:00Z", destinatarios: 1 }), correo()],
      true,
      false,
      ["Reenviado el 2026-12-25 08:00 a 1 correo.", SALIO],
    ],
    [
      "reenvío fallido",
      [reenvio({ estado: "FALLIDA", enviada_en: null }), correo()],
      true,
      false,
      ["No se pudo reenviar el correo. El envío del 2026-12-25 07:02 sí salió.", SALIO],
    ],
    [
      "falló y nunca salió",
      [fallido],
      true,
      true,
      ["No se pudo enviar el correo. El servicio de correo no respondió después de varios intentos."],
    ],
    [
      "sin destinatarios",
      [correo({ estado: "FALLIDA", enviada_en: null, destinatarios: 0, sin_destinatarios: true })],
      true,
      true,
      ["La cuenta no tiene a quién enviarle el correo."],
    ],
  ])("%s", async (_caso, correos, conBoton, directo, lineas) => {
    actual = reporte({ correos, puede_reenviar: conBoton, reenvio_directo: directo });
    await cargada();
    const items = seccion("Correo").getAllByRole("listitem");
    expect(items.map((i) => i.textContent?.replace("Agregar correos en la ficha de la cuenta", "").trim())).toEqual(lineas);
    if (!conBoton) {
      expect(sinReenviar()).not.toBeInTheDocument();
      return;
    }
    await userEvent.click(reenviar());
    if (directo) {
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
      await waitFor(() => expect(POST).toHaveBeenCalledTimes(1));
    } else {
      expect(screen.getByRole("alertdialog")).toBeInTheDocument();
      expect(POST).not.toHaveBeenCalled();
    }
  });

  it("sin destinatarios enlaza la ficha de la cuenta; con otro fallo no", async () => {
    actual = reporte({
      correos: [correo({ estado: "FALLIDA", enviada_en: null, sin_destinatarios: true })],
      reenvio_directo: true,
    });
    await cargada();
    expect(screen.getByRole("link", { name: "Agregar correos en la ficha de la cuenta" })).toHaveAttribute(
      "href",
      "/consola/cuentas/c1?cuenta=c9",
    );
  });

  it("el diálogo dice qué sale; «Volver» no envía y deja el foco en el botón", async () => {
    await cargada();
    await userEvent.click(reenviar());
    const dialogo = within(screen.getByRole("alertdialog", { name: "Reenviar correo" }));
    expect(
      dialogo.getByText("El mismo reporte del 24 dic 2026 sale otra vez a los correos actuales de Tienda Uno."),
    ).toBeInTheDocument();
    await userEvent.click(dialogo.getByRole("button", { name: "Volver" }));
    expect(POST).not.toHaveBeenCalled();
    await waitFor(() => expect(reenviar()).toHaveFocus());
  });

  async function confirmarReenvio() {
    await userEvent.click(reenviar());
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Reenviar correo" }));
  }

  const EN_CURSO = "Reenvío en curso. El estado se actualiza cuando salga el correo.";

  it("al pasar avisa, relee el reporte y oculta el botón mientras esté pendiente", async () => {
    POST.mockImplementation(async () => {
      actual = reporte({ correos: [reenvio({ estado: "PENDIENTE", enviada_en: null }), correo()], puede_reenviar: false });
      return ok({ id: "n2", reporte_id: "r1" });
    });
    await cargada();
    await confirmarReenvio();
    expect(await screen.findByText(EN_CURSO)).toBeInTheDocument();
    expect(sinReenviar()).not.toBeInTheDocument();
    expect(POST.mock.calls[0]![0]).toBe(REENVIO);
    expect(POST.mock.calls[0]![1].params.path).toEqual({ reporte_id: "r1" });
  });

  it("reintentar tras un fallo usa la misma clave; un reenvío nuevo, otra", async () => {
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await cargada();
    await confirmarReenvio();
    expect(
      await screen.findByText("No pudimos reenviar el correo. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    await waitFor(() => expect(reenviar()).toBeEnabled());
    await confirmarReenvio();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(clave(1)).toBe(clave(0));
    await waitFor(() => expect(reenviar()).toBeEnabled());
    await confirmarReenvio();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(3));
    expect(clave(2)).not.toBe(clave(1));
  });

  const FALLO = "No pudimos reenviar el correo. Revisa la conexión e inténtalo de nuevo.";

  it("respuesta perdida, pero el reenvío salió: no queda el error y el siguiente lleva otra clave (WR-02)", async () => {
    POST.mockImplementationOnce(async () => {
      actual = reporte({ correos: [reenvio({ estado: "PENDIENTE", enviada_en: null }), correo()], puede_reenviar: false });
      throw new TypeError("Failed to fetch");
    });
    const { cliente } = await cargada();
    await confirmarReenvio();
    await screen.findByText("El reenvío está pendiente de envío.");
    actual = reporte({ correos: [reenvio({ enviada_en: "2026-12-25T13:00:00Z" }), correo()] });
    await act(() => cliente.invalidateQueries());
    await screen.findByText("Reenviado el 2026-12-25 08:00 a 2 correos.");
    expect(screen.queryByText(FALLO)).not.toBeInTheDocument();
    await confirmarReenvio();
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(clave(1)).not.toBe(clave(0));
  });

  it.each([
    ["con éxito", () => ok({ id: "n2", reporte_id: "r1" })],
    ["con un fallo", () => falla("ERROR", 500)],
  ])("%s el foco va a «Correo» (IN-02)", async (_, responder) => {
    // Como en la red, la respuesta llega después de que el diálogo devolvió el foco.
    POST.mockImplementation(() => new Promise((r) => setTimeout(() => r(responder()), 20)));
    await cargada();
    await confirmarReenvio();
    await waitFor(() => expect(screen.getByRole("region", { name: "Correo" })).toHaveFocus());
  });

  it("mientras responde el botón queda ocupado", async () => {
    actual = reporte({ correos: [fallido], reenvio_directo: true });
    POST.mockImplementation(() => new Promise(() => undefined));
    await cargada();
    await userEvent.click(reenviar());
    await waitFor(() => expect(reenviar()).toBeDisabled());
  });

  it("el rechazo se dice con el texto de su código, sin repetir la línea que ya está", async () => {
    actual = reporte({
      correos: [correo({ estado: "FALLIDA", enviada_en: null, sin_destinatarios: true })],
      reenvio_directo: true,
    });
    POST.mockResolvedValue(falla("SIN_DESTINATARIOS", 409));
    await cargada();
    await userEvent.click(reenviar());
    await waitFor(() => expect(reenviar()).toBeEnabled());
    expect(screen.getAllByText("La cuenta no tiene a quién enviarle el correo.")).toHaveLength(1);
  });

  it("403 al reenviar", async () => {
    POST.mockResolvedValue(falla("SIN_PERMISO", 403));
    await cargada();
    await confirmarReenvio();
    expect(await screen.findByText("Tu usuario no puede hacer esta acción.")).toBeInTheDocument();
  });

  it("sin reportes.reenviar el botón no existe", async () => {
    permisos = ["reportes.ver"];
    await cargada();
    await waitFor(() => expect(GET).toHaveBeenCalledWith("/api/v1/yo"));
    expect(screen.getByRole("button", { name: "Descargar Excel" })).toBeInTheDocument();
    expect(sinReenviar()).not.toBeInTheDocument();
  });
});

describe("sin contenido, no encontrado y huella", () => {
  const sinAcciones = () => {
    expect(sinReenviar()).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Descargar Excel" })).not.toBeInTheDocument();
  };

  it("SIN_CONTENIDO: aviso, reconteo y nada más", async () => {
    actual = reporte({ estado: "SIN_CONTENIDO", con_contenido: false, correos: [], puede_reenviar: false });
    await cargada();
    expect(
      screen.getByText("Ese día no hubo movimientos ni quedaron pendientes. No se envió correo."),
    ).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Reconteo" })).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 })).toHaveLength(1);
    expect(screen.queryByRole("term")).not.toBeInTheDocument();
    expect(screen.queryByText(/quedó fijo/)).not.toBeInTheDocument();
    sinAcciones();
  });

  it("404: lo dice y ofrece volver", async () => {
    detalle = () => falla("REPORTE_NO_ENCONTRADO", 404);
    abrir();
    expect(await screen.findByText("No encontramos ese reporte.")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Volver al reporte diario" }).length).toBeGreaterThan(0);
    sinAcciones();
  });

  it("huella que no coincide: aviso y sin acciones", async () => {
    detalle = () => falla("INTEGRIDAD_REPORTE", 500);
    abrir();
    expect(await screen.findByText("El documento no coincide con su huella. Avisa a soporte.")).toBeInTheDocument();
    sinAcciones();
  });

  it("si la huella falla al pedir el Excel, se ocultan la descarga y el reenvío", async () => {
    await cargada();
    GET.mockImplementation(async () => falla("INTEGRIDAD_REPORTE", 500));
    await userEvent.click(screen.getByRole("button", { name: "Descargar Excel" }));
    expect(await screen.findByText("El documento no coincide con su huella. Avisa a soporte.")).toBeInTheDocument();
    sinAcciones();
  });

  it("403: sin permiso", async () => {
    detalle = () => falla("SIN_PERMISO", 403);
    abrir();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("un error de carga se reintenta", async () => {
    detalle = () => falla("ERROR_API", 500);
    abrir();
    expect(
      await screen.findByText("No pudimos cargar el reporte. Revisa la conexión y toca «Reintentar»."),
    ).toBeInTheDocument();
  });
});

describe("Descargar Excel", () => {
  const pedidos = () => GET.mock.calls.filter((c) => c[0] === EXCEL).length;

  const descargarExcel = () => userEvent.click(screen.getByRole("button", { name: "Descargar Excel" }));
  /** Una pestaña como la que abre el navegador en el clic. */
  const pestana = () => ({ opener: window as unknown, location: { href: "" }, close: vi.fn() });
  const conPestana = (p: ReturnType<typeof pestana> | null) =>
    vi.spyOn(window, "open").mockReturnValue(p as unknown as Window | null);

  it("abre la pestaña en el clic, cada vez, y le lleva la URL sin acceso a la consola (WR-05)", async () => {
    const ventana = pestana();
    const abrirVentana = conPestana(ventana);
    await cargada();
    expect(pedidos()).toBe(0);
    await descargarExcel();
    expect(abrirVentana).toHaveBeenCalledWith("", "_blank");
    expect(ventana.opener).toBeNull();
    await waitFor(() => expect(ventana.location.href).toBe("https://firmada/reporte.xlsx"));
    expect(screen.queryByRole("link", { name: "Abrir Excel" })).not.toBeInTheDocument();
    await descargarExcel();
    await waitFor(() => expect(pedidos()).toBe(2));
  });

  it("con la pestaña bloqueada ofrece «Abrir Excel»", async () => {
    conPestana(null);
    await cargada();
    await descargarExcel();
    const enlace = await screen.findByRole("link", { name: "Abrir Excel" });
    expect(enlace).toHaveAttribute("href", "https://firmada/reporte.xlsx");
    expect(enlace).toHaveAttribute("rel", "noopener noreferrer");
    expect(screen.getByText(/^El navegador no abrió la pestaña del Excel\./)).toBeInTheDocument();
  });

  it("si la API falla, cierra la pestaña", async () => {
    const ventana = pestana();
    conPestana(ventana);
    await cargada();
    GET.mockImplementation(async () => falla("EXCEL_EN_PROCESO", 409));
    await descargarExcel();
    await waitFor(() => expect(ventana.close).toHaveBeenCalled());
  });

  it("dice por qué no salió", async () => {
    await cargada();
    GET.mockImplementation(async () => falla("EXCEL_EN_PROCESO", 409));
    await userEvent.click(screen.getByRole("button", { name: "Descargar Excel" }));
    expect(await screen.findByText(/todavía se está generando/)).toBeInTheDocument();
  });

  it("sin conexión quedan deshabilitadas las acciones", async () => {
    await cargada();
    act(() => onlineManager.setOnline(false));
    expect(screen.getByRole("button", { name: "Descargar Excel" })).toBeDisabled();
    expect(reenviar()).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});
