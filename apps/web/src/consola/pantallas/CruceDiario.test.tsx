import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import CruceDiario from "./CruceDiario";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

const DIA = "/api/v1/cruce/dias/{dia}";
const DIFERENCIAS = "/api/v1/cruce/dias/{dia}/diferencias";
const CUENTAS = [{ id: "c1", nombre: "IMILE", usa_conector: true, contrato_vigente: true }];

const ok = (data: unknown) => ({ data, response: new Response() });
const rechazo = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

function detalle(extra: Record<string, unknown> = {}) {
  return {
    dia: "2026-12-24",
    resultado: "POR_EXPLICAR",
    efecto: "DETIENE",
    numero: null,
    diferencias: 2,
    sin_causa: 2,
    entregas_sin_hoja: 0,
    cambio_despues: false,
    falta_reconteo: false,
    medido_en: "2026-12-25T13:40:00Z",
    medicion_id: "m1",
    archivos: [
      { importacion_id: "i1", tipo: "LLEGADA", nombre: "llegada.xlsx", cargado_en: "2026-12-24T12:00:00Z" },
      { importacion_id: "i2", tipo: "ENTREGAS", nombre: "entregas.xlsx", cargado_en: "2026-12-25T13:00:00Z" },
    ],
    comparacion: [
      { concepto: "LLEGADAS", archivo: 40, plataforma: 40, propios: 38, diferencias: 0 },
      { concepto: "ENTREGAS", archivo: 31, plataforma: 30, propios: 29, diferencias: 2 },
      { concepto: "PENDIENTES", archivo: 9, plataforma: 10, propios: null, diferencias: 0 },
    ],
    reconteo: { estado: "COINCIDE", diferencias: 0 },
    faltan: [],
    midiendo: false,
    error_plataforma: null,
    historial: [
      { tipo: "MEDICION", hora: "2026-12-25T13:40:00Z", resultado: "POR_EXPLICAR", motivo_medicion: "PRIMERA" },
    ],
    acciones_permitidas: [],
    ...extra,
  };
}

function diferencia(guia: string, extra: Record<string, unknown> = {}) {
  return {
    guia,
    envio_id: `e-${guia}`,
    concepto: "ENTREGAS",
    situacion: "APP_SIN_ARCHIVO",
    archivo: [],
    plataforma: [{ estado: "EN_RUTA" }],
    causa: null,
    acciones_permitidas: ["ANOTAR_CAUSA"],
    ...extra,
  };
}

const CAUSA = {
  id: "k1",
  codigo: "ARCHIVO_TARDIO",
  nombre: "Archivo cargado tarde",
  nota: "El archivo llegó al otro día",
  autor: "Coordinación",
  registrada_en: "2026-12-26T15:00:00Z",
};

let dia: ReturnType<typeof detalle>;
let items: ReturnType<typeof diferencia>[];
let pagina: Record<string, unknown>;
let permisos: string[];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  dia = detalle();
  items = [diferencia("IM-001"), diferencia("IM-002")];
  pagina = {};
  permisos = ["cruce.ver", "cruce.anotar", "indicadores.ver"];
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === DIA) return ok(dia);
    if (ruta === DIFERENCIAS) {
      return ok({
        medicion_id: "m1",
        total: items.length,
        sin_causa: items.filter((i) => !i.causa).length,
        posicion: 0,
        limite: 50,
        situaciones: ["APP_SIN_ARCHIVO", "FILA_ILEGIBLE"],
        items,
        acciones_permitidas: ["ANOTAR_CAUSAS"],
        ...pagina,
      });
    }
    if (ruta === "/api/v1/cruce/causas") return ok([{ codigo: "ARCHIVO_TARDIO", nombre: "Archivo cargado tarde" }]);
    if (ruta === "/api/v1/yo") return ok({ permisos });
    return ok(CUENTAS);
  });
  act(() => onlineManager.setOnline(true));
});

afterEach(() => act(() => onlineManager.setOnline(true)));

function abrir(ruta = "/consola/imile/cruce/2026-12-24?cuenta=c1") {
  renderConConsulta(
    <Routes>
      <Route path="/consola/imile/cruce/:dia" element={<CruceDiario />} />
    </Routes>,
    { ruta },
  );
}

const llamadas = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta);
const consultaDe = (ruta: string) => llamadas(ruta).at(-1)![1].params.query;
const seccion = (nombre: string) => screen.getByRole("region", { name: nombre });
const sinSeccion = (nombre: string | RegExp) =>
  expect(screen.queryByRole("heading", { level: 2, name: nombre })).not.toBeInTheDocument();
const tabla = async () => within(await screen.findByRole("table", { name: "Diferencias del cruce" }));
const boton = (nombre: string | RegExp) => screen.queryByRole("button", { name: nombre });

async function guardarCausa() {
  const dialogo = within(screen.getByRole("dialog"));
  await userEvent.click(dialogo.getByRole("combobox", { name: "Causa" }));
  await userEvent.click(await screen.findByRole("option", { name: "Archivo cargado tarde" }));
  await userEvent.type(dialogo.getByLabelText("Qué pasó"), "El archivo llegó tarde");
  await userEvent.click(dialogo.getByRole("button", { name: "Guardar causa" }));
}

describe("cruce de un día", () => {
  it("muestra las secciones en su orden, con la comparación, los archivos y el reconteo", async () => {
    dia = detalle({ entregas_sin_hoja: 3 });
    abrir();
    await tabla();
    expect(screen.getByRole("heading", { level: 1, name: "Cruce del 24 dic 2026" })).toBeInTheDocument();
    expect(screen.getByText("Por explicar (2)")).toBeInTheDocument();
    expect(screen.getByText("Detiene el avance")).toBeInTheDocument();
    expect(screen.getByText("Medido el 25 dic 2026, 08:40")).toBeInTheDocument();
    expect(screen.getByText("Faltan 2 diferencias por explicar.")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Archivos de IMILE",
      "Comparación del día",
      "Diferencias (2)",
      "Entregas sin hoja de ruta",
      "Historial del día",
    ]);
    const archivos = within(seccion("Archivos de IMILE"));
    expect(archivos.getByText("llegada.xlsx")).toBeInTheDocument();
    expect(archivos.getByRole("link", { name: "Ver importación de entregas.xlsx" })).toHaveAttribute(
      "href",
      "/consola/imile/importaciones/i2?cuenta=c1",
    );
    const comparacion = within(screen.getByRole("table", { name: "Comparación del día" }));
    const filas = comparacion.getAllByRole("row").slice(1);
    expect(filas.map((f) => within(f).getAllByRole("cell").map((c) => c.textContent))).toEqual([
      ["Llegadas", "40", "40", "38", "0"],
      ["Entregas", "31", "30", "29", "2"],
      ["Pendientes al cierre", "9", "10", "—", "0"],
    ]);
    expect(screen.getByText("Reconteo desde los eventos: coincide.")).toBeInTheDocument();
    expect(screen.getByText(/Los archivos se leen de nuevo desde el original/)).toBeInTheDocument();
    expect(consultaDe(DIA)).toEqual({ cuenta_id: "c1" });
  });

  it("las entregas sin hoja de ruta van aparte y el enlace a indicadores pide su permiso", async () => {
    dia = detalle({ entregas_sin_hoja: 3 });
    abrir();
    await tabla();
    const s = within(seccion("Entregas sin hoja de ruta"));
    expect(
      s.getByText("3 entregas llegaron en el archivo de IMILE sin recepción en la app. No son diferencias."),
    ).toBeInTheDocument();
    expect(await s.findByRole("link", { name: "Ver por repartidor" })).toHaveAttribute(
      "href",
      "/consola/operacion/indicadores?desde=2026-12-24&hasta=2026-12-24&cuenta_id=c1&cuenta=c1",
    );
  });

  it("sin «indicadores.ver» no hay enlace por repartidor", async () => {
    dia = detalle({ entregas_sin_hoja: 1 });
    permisos = ["cruce.ver"];
    abrir();
    await tabla();
    await waitFor(() => expect(llamadas("/api/v1/yo")).toHaveLength(1));
    expect(screen.queryByRole("link", { name: "Ver por repartidor" })).not.toBeInTheDocument();
  });

  it.each([
    ["SIN_DIFERENCIAS", { diferencias: 0, sin_causa: 0, efecto: "SUMA", numero: 3 }, "Todo coincide."],
    [
      "EXPLICADO",
      { sin_causa: 0, efecto: "SUMA", numero: 3 },
      "Todas las diferencias tienen causa. El día suma.",
    ],
    ["EXPLICADO", { sin_causa: 0, efecto: "NO_SUMA" }, "Todas las diferencias tienen causa."],
  ])("%s %o dice «%s» y muestra la comparación", async (resultado, extra, texto) => {
    dia = detalle({ resultado, ...extra });
    abrir();
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Comparación del día" })).toBeInTheDocument();
    expect(Boolean(screen.queryByRole("heading", { name: /^Diferencias \(/ }))).toBe(dia.diferencias! > 0);
    expect(screen.getByRole("heading", { name: "Historial del día" })).toBeInTheDocument();
  });

  it("un error de la plataforma sin corregir lo dice y ofrece marcarlo solo si la API lo permite", async () => {
    dia = detalle({
      resultado: "ERROR_PLATAFORMA",
      efecto: "REINICIA",
      error_plataforma: { corregido_en: null },
      acciones_permitidas: ["MARCAR_ERROR_CORREGIDO"],
    });
    abrir();
    expect(
      await screen.findByText(
        "Hay un error de la plataforma sin corregir. Los días vuelven a empezar cuando se corrija.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Comparación del día" })).toBeInTheDocument();
    expect(await tabla()).toBeDefined();
    await userEvent.click(screen.getByRole("button", { name: "Marcar error corregido" }));
    expect(screen.getByRole("dialog")).toHaveAccessibleName("Marcar error corregido");
  });

  it("un error corregido dice cuándo y no ofrece marcarlo", async () => {
    dia = detalle({
      resultado: "ERROR_PLATAFORMA",
      efecto: "REINICIA",
      error_plataforma: { corregido_en: "2026-12-26T15:00:00Z" },
    });
    abrir();
    expect(
      await screen.findByText(
        "El error de la plataforma se corrigió el 26 dic 2026, 10:00. Los días volvieron a empezar.",
      ),
    ).toBeInTheDocument();
    expect(boton("Marcar error corregido")).not.toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Comparación del día" })).toBeInTheDocument();
  });

  it("en espera de un archivo solo quedan el encabezado, el aviso, los archivos y el historial", async () => {
    dia = detalle({
      resultado: "EN_ESPERA",
      efecto: "POR_DEFINIR",
      diferencias: null,
      sin_causa: null,
      entregas_sin_hoja: 4,
      faltan: ["ENTREGAS"],
      archivos: [{ importacion_id: "i1", tipo: "LLEGADA", nombre: "llegada.xlsx", cargado_en: "2026-12-24T12:00:00Z" }],
      comparacion: [],
    });
    abrir();
    expect(
      await screen.findByText("Falta el archivo de entregas de IMILE. El día se mide cuando se cargue."),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Cargar archivo" })).toHaveAttribute(
      "href",
      "/consola/imile/carga?cuenta=c1",
    );
    expect(within(seccion("Archivos de IMILE")).getByText("Sin cargar")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toEqual([
      "Archivos de IMILE",
      "Historial del día",
    ]);
    expect(llamadas(DIFERENCIAS)).toHaveLength(0);
  });

  it("en espera solo por el reconteo no ofrece cargar", async () => {
    dia = detalle({ resultado: "EN_ESPERA", diferencias: null, falta_reconteo: true, comparacion: [] });
    abrir();
    expect(await screen.findByText("Falta el reconteo")).toBeInTheDocument();
    expect(screen.getByText("Los archivos de IMILE ya están. Falta el reconteo del día.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Cargar archivo" })).not.toBeInTheDocument();
  });

  it("sin movimiento no compara nada", async () => {
    dia = detalle({ resultado: "SIN_MOVIMIENTO", efecto: "NO_SUMA", diferencias: 0, sin_causa: 0 });
    abrir();
    expect(
      await screen.findByText("Ese día no hubo operación. No suma ni interrumpe los días seguidos."),
    ).toBeInTheDocument();
    sinSeccion("Comparación del día");
    sinSeccion(/^Diferencias/);
    expect(screen.getByRole("heading", { name: "Historial del día" })).toBeInTheDocument();
  });

  it("mientras se mide lo dice, se actualiza solo y no ofrece ninguna acción", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      dia = detalle({
        resultado: "ERROR_PLATAFORMA",
        error_plataforma: { corregido_en: null },
        midiendo: true,
        acciones_permitidas: ["MARCAR_ERROR_CORREGIDO"],
      });
      items = [
        diferencia("IM-001"),
        diferencia("IM-002"),
        diferencia("IM-003", { causa: CAUSA, acciones_permitidas: ["CORREGIR_CAUSA"] }),
      ];
      abrir();
      await tabla();
      expect(screen.getByText("Estamos midiendo este día. La página se actualiza sola.")).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /causa|corregido/i })).not.toBeInTheDocument();
      expect(screen.queryByRole("columnheader", { name: "Acciones" })).not.toBeInTheDocument();
      const antes = llamadas(DIA).length;
      await act(() => vi.advanceTimersByTimeAsync(5000));
      expect(llamadas(DIA).length).toBeGreaterThan(antes);
    } finally {
      vi.useRealTimers();
    }
  });

  it("una guía que falta en un lado dice «No está» y sin envío su número no es enlace", async () => {
    items = [diferencia("IM-001"), diferencia("IM-009", { envio_id: null, plataforma: [] })];
    abrir();
    const t = await tabla();
    expect(t.getByRole("link", { name: "IM-001" })).toHaveAttribute("href", "/consola/envios/e-IM-001?cuenta=c1");
    expect(t.queryByRole("link", { name: "IM-009" })).not.toBeInTheDocument();
    const [primera, segunda] = t.getAllByRole("row").slice(1);
    expect(within(primera!).getAllByRole("cell")[2]).toHaveTextContent("No está");
    expect(within(segunda!).getAllByRole("cell")[3]).toHaveTextContent("No está");
    expect(within(primera!).getByText("Sin causa")).toBeInTheDocument();
  });

  it("los valores de una misma guía y situación salen en una sola fila", async () => {
    items = [
      diferencia("IM-001", {
        concepto: "RECONTEO",
        situacion: "RECONTEO_NO_COINCIDE",
        plataforma: [
          { total: "RECIBIDOS", situacion: "SOLO_REPORTE" },
          { total: "ENTREGADOS", situacion: "SOLO_RECONTEO" },
        ],
      }),
      diferencia("IM-002", {
        concepto: "ARCHIVO",
        situacion: "FILA_ILEGIBLE",
        archivo: [
          { archivo: "abcd1234", fila: 7, motivo: "GUIA_ILEGIBLE" },
          { archivo: "abcd1234", fila: 9, motivo: "HORA_ILEGIBLE" },
        ],
        plataforma: [],
      }),
    ];
    abrir();
    const t = await tabla();
    const [primera, segunda] = t.getAllByRole("row").slice(1);
    expect(t.getAllByRole("row")).toHaveLength(3);
    expect(within(primera!).getByText("Recibidos: solo en el reporte")).toBeInTheDocument();
    expect(within(primera!).getByText("Entregados: solo en el reconteo")).toBeInTheDocument();
    expect(within(segunda!).getByText("Fila 7: guía ilegible")).toBeInTheDocument();
    expect(within(segunda!).getByText("Fila 9: hora ilegible")).toBeInTheDocument();
  });

  it("una fila ilegible sin guía se ve sin enlace y se puede anotar su causa", async () => {
    items = [
      diferencia("archivo abcd1234 fila 7", {
        envio_id: null,
        concepto: "ARCHIVO",
        situacion: "FILA_ILEGIBLE",
        archivo: [{ archivo: "abcd1234", fila: 7, motivo: "GUIA_ILEGIBLE" }],
        plataforma: [],
      }),
    ];
    POST.mockResolvedValue(ok({ medicion_id: "m1", lote_id: null, cantidad: 1 }));
    abrir();
    const t = await tabla();
    expect(t.getByText("archivo abcd1234 fila 7")).toBeInTheDocument();
    expect(t.queryByRole("link", { name: /abcd1234/ })).not.toBeInTheDocument();
    expect(t.getByText("Fila 7: guía ilegible")).toBeInTheDocument();
    await userEvent.click(t.getByRole("button", { name: "Anotar causa a la guía archivo abcd1234 fila 7" }));
    await guardarCausa();
    await waitFor(() => expect(POST).toHaveBeenCalled());
    expect(POST.mock.calls[0]![1].body.diferencia).toEqual({
      guia: "archivo abcd1234 fila 7",
      concepto: "ARCHIVO",
      situacion: "FILA_ILEGIBLE",
    });
  });

  it("el lote sale aunque la página visible solo tenga diferencias con causa", async () => {
    items = [diferencia("IM-051", { causa: CAUSA, acciones_permitidas: ["CORREGIR_CAUSA"] })];
    pagina = { total: 80, sin_causa: 50 };
    abrir();
    await tabla();
    expect(boton("Anotar causa a las 50")).toBeEnabled();
  });

  it("con una sola sin causa no sale la acción en lote", async () => {
    pagina = { acciones_permitidas: [] };
    items = [diferencia("IM-001"), diferencia("IM-002", { causa: CAUSA, acciones_permitidas: ["CORREGIR_CAUSA"] })];
    abrir();
    const t = await tabla();
    expect(boton(/^Anotar causa a las/)).not.toBeInTheDocument();
    expect(t.getByText("Archivo cargado tarde")).toBeInTheDocument();
    expect(t.getByText("El archivo llegó al otro día")).toBeInTheDocument();
    expect(t.getByText("Coordinación · 26 dic 2026, 10:00")).toBeInTheDocument();
    await userEvent.click(t.getByRole("button", { name: "Corregir causa de la guía IM-002" }));
    expect(screen.getByRole("dialog")).toHaveAccessibleName("Corregir causa");
  });

  it("sin acciones permitidas no sale ningún botón de causa", async () => {
    items = [diferencia("IM-001", { acciones_permitidas: [] }), diferencia("IM-002", { acciones_permitidas: [] })];
    pagina = { acciones_permitidas: [] };
    abrir();
    await tabla();
    expect(screen.queryByRole("button", { name: /causa/i })).not.toBeInTheDocument();
  });

  it("los filtros viven en la URL y el lote usa el filtro y la medición que se veían", async () => {
    pagina = { total: 80, sin_causa: 70 };
    POST.mockResolvedValue(ok({ medicion_id: "m1", lote_id: "l1", cantidad: 70 }));
    abrir("/consola/imile/cruce/2026-12-24?cuenta=c1&situacion=APP_SIN_ARCHIVO&causa=SIN_CAUSA");
    await tabla();
    expect(consultaDe(DIFERENCIAS)).toEqual({
      cuenta_id: "c1",
      situacion: "APP_SIN_ARCHIVO",
      causa: "SIN_CAUSA",
      posicion: 0,
      limite: 50,
    });
    expect(screen.getByRole("combobox", { name: "Causa" })).toHaveTextContent("Sin causa");
    await userEvent.click(screen.getByRole("button", { name: "Anotar causa a las 70" }));
    await guardarCausa();
    await waitFor(() => expect(POST).toHaveBeenCalled());
    expect(POST.mock.calls[0]![1].body).toMatchObject({
      medicion_id: "m1",
      filtro: { situacion: "APP_SIN_ARCHIVO" },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Limpiar filtros" }));
    await waitFor(() => expect(consultaDe(DIFERENCIAS).situacion).toBeUndefined());
    expect(consultaDe(DIFERENCIAS).causa).toBeUndefined();
  });

  it("un filtro desconocido de la URL no viaja a la API", async () => {
    abrir("/consola/imile/cruce/2026-12-24?cuenta=c1&situacion=NADA&causa=toString");
    await tabla();
    expect(consultaDe(DIFERENCIAS)).toEqual({ cuenta_id: "c1", posicion: 0, limite: 50 });
  });

  it("mientras cambia el filtro no deja anotar sobre las filas anteriores", async () => {
    abrir();
    await tabla();
    const base = GET.getMockImplementation()!;
    GET.mockImplementation((ruta: string, opciones: unknown) =>
      ruta === DIFERENCIAS ? new Promise(() => {}) : base(ruta, opciones),
    );
    await userEvent.click(screen.getByRole("combobox", { name: "Causa" }));
    await userEvent.click(await screen.findByRole("option", { name: "Sin causa" }));
    expect(screen.getByRole("button", { name: "Anotar causa a las 2" })).toBeDisabled();
    const t = await tabla();
    expect(t.getByRole("button", { name: "Anotar causa a la guía IM-001" })).toBeDisabled();
  });

  it("sin resultados con filtros lo dice y deja limpiarlos", async () => {
    items = [];
    abrir("/consola/imile/cruce/2026-12-24?cuenta=c1&causa=CON_CAUSA");
    expect(await screen.findByText("Ninguna diferencia coincide")).toBeInTheDocument();
    expect(screen.getByText("Cambia o limpia los filtros.")).toBeInTheDocument();
  });

  it("al guardar muestra el aviso de éxito y le pasa el foco, aunque la fila ya no esté", async () => {
    POST.mockResolvedValue(ok({ medicion_id: "m1", lote_id: null, cantidad: 1 }));
    abrir();
    const t = await tabla();
    await userEvent.click(t.getByRole("button", { name: "Anotar causa a la guía IM-001" }));
    items = [diferencia("IM-002")];
    await guardarCausa();
    const aviso = await screen.findByText("Causa anotada en 1 diferencia.");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(aviso.closest("[tabindex='-1']")).toHaveFocus());
    // El foco no vuelve después al botón.
    await new Promise((listo) => setTimeout(listo, 20));
    expect(aviso.closest("[tabindex='-1']")).toHaveFocus();
  });

  it("si el día se midió de nuevo (409) avisa y recarga", async () => {
    POST.mockResolvedValue(rechazo("DIA_MEDIDO_DE_NUEVO", 409));
    abrir();
    const t = await tabla();
    await userEvent.click(t.getByRole("button", { name: "Anotar causa a la guía IM-001" }));
    const antes = llamadas(DIFERENCIAS).length;
    await guardarCausa();
    const texto =
      "Este día se midió otra vez mientras lo revisabas y no se anotó nada. Revisa las diferencias e inténtalo de nuevo.";
    await screen.findByText(texto);
    await waitFor(() => expect(llamadas(DIFERENCIAS).length).toBeGreaterThan(antes));
    await userEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Volver" }));
    const aviso = screen.getByText(texto);
    await waitFor(() => expect(aviso.closest("[tabindex='-1']")).toHaveFocus());
  });

  it("el historial va como lo manda la API, lo más reciente arriba, con autor y hora", async () => {
    dia = detalle({
      historial: [
        {
          tipo: "CAUSA_ANOTADA",
          hora: "2026-12-26T15:00:00Z",
          autor: "Coordinación",
          cantidad: 2,
          causa: { codigo: "ARCHIVO_TARDIO", nombre: "Archivo cargado tarde" },
          nota: "Llegó tarde el archivo",
        },
        { tipo: "MEDICION", hora: "2026-12-25T13:40:00Z", resultado: "POR_EXPLICAR", motivo_medicion: "PRIMERA" },
      ],
    });
    abrir();
    await tabla();
    const entradas = within(seccion("Historial del día")).getAllByRole("listitem");
    expect(entradas).toHaveLength(2);
    expect(entradas[0]).toHaveTextContent("Causa anotada en 2 diferencias: Archivo cargado tarde");
    expect(entradas[0]).toHaveTextContent("Llegó tarde el archivo");
    expect(entradas[0]).toHaveTextContent("Coordinación · 26 dic 2026, 10:00");
    expect(entradas[1]).toHaveTextContent("Primera medición: Por explicar");
    expect(entradas[1]).toHaveTextContent("25 dic 2026, 08:40");
  });

  it("un nombre de archivo largo pasa a otra línea", async () => {
    const nombre = `${"a".repeat(115)}.xlsx`;
    dia = detalle({
      archivos: [{ importacion_id: "i1", tipo: "LLEGADA", nombre, cargado_en: "2026-12-24T12:00:00Z" }],
    });
    abrir();
    expect(await screen.findByText(nombre)).toHaveClass("break-all");
  });

  it("no muestra nombre, teléfono ni dirección del destinatario, aunque llegaran", async () => {
    items = [
      diferencia("IM-001", {
        destinatario_nombre: "Persona Ficticia",
        destinatario_telefono: "3000000000",
        direccion: "Calle Falsa 123",
      }),
    ];
    abrir();
    const t = await tabla();
    expect(t.getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Guía",
      "Situación",
      "Archivo de IMILE",
      "Plataforma",
      "Causa",
      "Acciones",
    ]);
    expect(document.body.textContent).not.toMatch(/Persona Ficticia|3000000000|Calle Falsa/);
  });

  it.each(["ayer", "2026-13-01", "2026-02-30", "24-12-2026"])("«%s» no es un día: no consulta el cruce", (valor) => {
    abrir(`/consola/imile/cruce/${valor}?cuenta=c1`);
    expect(screen.getByText("No encontramos el cruce de ese día.")).toBeInTheDocument();
    expect(GET.mock.calls.filter((c) => String(c[0]).startsWith("/api/v1/cruce"))).toHaveLength(0);
    expect(screen.getByRole("link", { name: "Volver al cruce diario" })).toHaveAttribute(
      "href",
      "/consola/imile/cruce?cuenta=c1",
    );
  });

  it("un día que la API no tiene (404) lo dice", async () => {
    GET.mockImplementation(async (ruta: string) =>
      ruta === DIA ? rechazo("CRUCE_DIA_NO_ENCONTRADO", 404) : ok(CUENTAS),
    );
    abrir();
    expect(await screen.findByText("No encontramos el cruce de ese día.")).toBeInTheDocument();
  });
});
