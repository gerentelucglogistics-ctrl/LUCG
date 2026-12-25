import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Facturables from "./Facturables";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));
const descargar = vi.fn();
vi.mock("../lib/descargar", () => ({ descargar: (...a: unknown[]) => descargar(...a) }));

const CUENTAS = "/api/v1/facturables/cuentas";
const MESES = "/api/v1/facturables/{cuenta_id}/meses";
const LISTA = "/api/v1/facturables/{cuenta_id}/{periodo}";
const POR_REVISAR = "/api/v1/facturables/{cuenta_id}/{periodo}/por-revisar";
const EXCEL = "/api/v1/facturables/{cuenta_id}/{periodo}/excel";

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...extra },
  response: new Response(null, { status }),
});

const UNO = { id: "c1", nombre: "Tienda Uno" };
const DOS = { id: "c2", nombre: "Aliado Dos" };

function lista(extra: Record<string, unknown> = {}, totales: Record<string, number> = {}) {
  return {
    cuenta: UNO,
    periodo: "2026-11",
    estado: "BORRADOR",
    huella: "a".repeat(64),
    hecho_facturado: { codigo: "ENTREGADO", nombre: "Entregado", es_entrega: true },
    totales: {
      envios: 40,
      bultos_totales: 55,
      bultos_entregados: 52,
      de_periodo_anterior: 3,
      por_revisar: 0,
      devueltos: 2,
      ...totales,
    },
    por_municipio: [
      { municipio: "Apartadó", envios: 30, bultos_entregados: 41 },
      { municipio: "", envios: 10, bultos_entregados: 11 },
    ],
    verificacion: [] as unknown[],
    puede_confirmar: true,
    confirmacion: null as { confirmada_en: string; confirmada_por_nombre: string | null } | null,
    corregidos_despues: [] as unknown[],
    ...extra,
  };
}

/** 2 dic 2026, 09:15 en Bogotá. */
const HORA = "2026-12-02T14:15:00Z";
const revision = (extra: Record<string, unknown> = {}) => ({
  envio_id: "e1",
  guia_lucg: "LUCG-000101",
  referencia: "REF-1",
  hecho_en: HORA,
  corregido_en: HORA,
  motivo: "CORREGIDO",
  motivo_texto: "Se corrigió a En bodega",
  ...extra,
});

let permisos: string[];
let cuentas: (typeof UNO)[];
let actual: ReturnType<typeof lista>;
let respuestaLista: () => unknown;
let meses: { periodo_inicial: string; meses: { periodo: string; estado: string; facturables: number }[] };

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  descargar.mockReset();
  descargar.mockResolvedValue(undefined);
  permisos = ["facturables.ver", "facturables.confirmar"];
  cuentas = [UNO, DOS];
  actual = lista();
  respuestaLista = () => ok(actual);
  meses = {
    periodo_inicial: "2026-11",
    meses: [
      { periodo: "2026-10", estado: "CONFIRMADA", facturables: 12 },
      { periodo: "2026-11", estado: "BORRADOR", facturables: 40 },
    ],
  };
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return ok({ usuario: "ana", permisos });
    if (ruta === CUENTAS) return ok(cuentas);
    if (ruta === MESES) return ok(meses);
    if (ruta === LISTA) return respuestaLista();
    if (ruta === POR_REVISAR) {
      return ok({ total: 1, posicion: 0, limite: 50, items: [revision({ referencia: null, hecho_en: null })] });
    }
    if (ruta === EXCEL) return ok(new Blob());
    return falla("NO_ESPERADA", 500);
  });
});

afterEach(() => {
  act(() => onlineManager.setOnline(true));
});

function Url() {
  const { search } = useLocation();
  return <p data-testid="url">{search}</p>;
}

function abrir(consulta = "?cuenta_id=c1&cuenta=c9") {
  renderConConsulta(
    <Routes>
      <Route
        path="/consola/reportes/facturables"
        element={
          <>
            <Link to="?cuenta=c2&cuenta_id=c1&periodo=2026-11">Cambiar la cuenta del encabezado</Link>
            <Facturables />
            <Url />
          </>
        }
      />
    </Routes>,
    { ruta: `/consola/reportes/facturables${consulta}` },
  );
}

/** La lista del mes ya en pantalla. */
async function cargada(consulta?: string) {
  abrir(consulta);
  await screen.findByRole("button", { name: /Descargar/ });
}

const llamadas = (ruta: string) => GET.mock.calls.filter((c) => c[0] === ruta);
const parametros = (ruta: string) => llamadas(ruta).map((c) => c[1].params);
const selector = (nombre: string) => screen.getByRole("combobox", { name: nombre });
async function elegir(campo: string, opcion: string) {
  await userEvent.click(selector(campo));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}
const textos = (tabla: string) =>
  within(screen.getByRole("table", { name: tabla }))
    .getAllByRole("cell")
    .map((c) => c.textContent);

describe("selección de cuenta y mes", () => {
  it("sin cuenta: pide elegirla, «Mes» está deshabilitado y no viaja ninguna petición con ese valor", async () => {
    abrir("");
    expect(await screen.findByText("Los facturables se revisan y se confirman por cuenta y mes.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Facturables" })).toBeInTheDocument();
    expect(selector("Cuenta")).toHaveTextContent("Elige una cuenta");
    expect(selector("Mes")).toBeDisabled();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(GET.mock.calls.map((c) => c[0]).sort()).toEqual([CUENTAS]);
  });

  it("una cuenta de la URL que no está en la lista no se usa", async () => {
    abrir("?cuenta_id=zzz");
    expect(await screen.findByText("Los facturables se revisan y se confirman por cuenta y mes.")).toBeInTheDocument();
    expect(llamadas(MESES)).toHaveLength(0);
  });

  it("con una sola cuenta ya viene elegida y queda en la URL", async () => {
    cuentas = [UNO];
    await cargada("");
    expect(selector("Cuenta")).toHaveTextContent("Tienda Uno");
    await waitFor(() => expect(screen.getByTestId("url")).toHaveTextContent("?cuenta_id=c1&periodo=2026-11"));
  });

  it("al elegir cuenta abre en el mes inicial; las opciones dicen su estado", async () => {
    abrir("");
    await screen.findByText("Los facturables se revisan y se confirman por cuenta y mes.");
    await elegir("Cuenta", "Tienda Uno");
    await screen.findByRole("button", { name: "Descargar borrador" });
    expect(selector("Mes")).toHaveTextContent("noviembre de 2026 (borrador)");
    expect(parametros(LISTA)).toEqual([{ path: { cuenta_id: "c1", periodo: "2026-11" } }]);
    await userEvent.click(selector("Mes"));
    expect(screen.getAllByRole("option").map((o) => o.textContent)).toEqual([
      "octubre de 2026 (confirmada)",
      "noviembre de 2026 (borrador)",
    ]);
    await userEvent.click(screen.getByRole("option", { name: "octubre de 2026 (confirmada)" }));
    await waitFor(() => expect(parametros(LISTA).at(-1)).toEqual({ path: { cuenta_id: "c1", periodo: "2026-10" } }));
  });

  it("la cuenta del encabezado no cambia la elegida", async () => {
    await cargada();
    await userEvent.click(screen.getByRole("link", { name: "Cambiar la cuenta del encabezado" }));
    expect(selector("Cuenta")).toHaveTextContent("Tienda Uno");
    expect(parametros(MESES).every((p) => p.path.cuenta_id === "c1")).toBe(true);
  });

  it("si no cargan las cuentas, lo dice con «Reintentar»", async () => {
    GET.mockImplementation(async () => falla("ERROR", 500));
    abrir("");
    expect(await screen.findByText("No pudimos cargar las cuentas.")).toBeInTheDocument();
  });

  it("un 403 muestra «Sin permiso»", async () => {
    GET.mockImplementation(async () => falla("SIN_PERMISO", 403));
    abrir("");
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });
});

describe("cifras y secciones", () => {
  it("cinco tarjetas con sus detalles, «Por municipio» y el aviso de borrador", async () => {
    await cargada();
    for (const texto of [
      "Envíos facturables",
      "40",
      "Bultos entregados",
      "de 55 bultos",
      "De periodo anterior",
      "Incluidos en los facturables",
      "Por revisar",
      "No suman",
      "Devueltos",
      "Se informan, no suman",
    ]) {
      expect(screen.getAllByText(texto).length).toBeGreaterThan(0);
    }
    expect(screen.getByText("Borrador: las cifras pueden cambiar hasta que se confirme la lista.")).toBeInTheDocument();
    expect(
      screen.getByText("Envíos que se cobran a una cuenta en un mes, por la fecha real de la entrega. Sin valores."),
    ).toBeInTheDocument();
    expect(textos("Por municipio")).toEqual(["Apartadó", "30", "41", "Sin municipio", "10", "11"]);
    expect(screen.queryByRole("heading", { name: /Por revisar \(/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /Corregidos después/ })).not.toBeInTheDocument();
    expect(llamadas(POR_REVISAR)).toHaveLength(0);
    expect(document.body.textContent).not.toContain("$");
  });

  it("«Por revisar ({n})» con enlace al envío", async () => {
    actual = lista({}, { por_revisar: 1 });
    await cargada();
    expect(screen.getByRole("heading", { level: 2, name: "Por revisar (1)" })).toBeInTheDocument();
    expect(
      screen.getByText("Una corrección deshizo el hecho que se cobraba. No suman mientras sigan así."),
    ).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Por revisar" })).toBeInTheDocument();
    expect(textos("Por revisar")).toEqual(["LUCG-000101", "—", "—", "2026-12-02 09:15", "Se corrigió a En bodega"]);
    expect(
      within(screen.getByRole("table", { name: "Por revisar" })).getByRole("link", { name: "LUCG-000101" }),
    ).toHaveAttribute("href", "/consola/envios/e1?cuenta=c9");
    expect(parametros(POR_REVISAR)[0]).toEqual({
      path: { cuenta_id: "c1", periodo: "2026-11" },
      query: { posicion: 0, limite: 50 },
    });
  });

  it("confirmada: quién, cuándo, huella y «Corregidos después de confirmar»; sin botón de confirmar", async () => {
    actual = lista({
      estado: "CONFIRMADA",
      puede_confirmar: false,
      confirmacion: { confirmada_en: HORA, confirmada_por_nombre: "Ana Coordinadora" },
      corregidos_despues: [revision()],
    });
    await cargada();
    expect(
      screen.getByText("Lista confirmada el 2026-12-02 09:15 por Ana Coordinadora. No cambia ni se vuelve a abrir."),
    ).toBeInTheDocument();
    expect(screen.getByText("a".repeat(64))).toBeInTheDocument();
    expect(screen.queryByText(/^Borrador:/)).not.toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Corregidos después de confirmar (1)" })).toBeInTheDocument();
    expect(
      screen.getByText(
        "1 envío de esta lista se corrigió después de confirmarla. La lista no cambia: tenlo en cuenta al cobrar.",
      ),
    ).toBeInTheDocument();
    expect(textos("Corregidos después de confirmar (1)")).toEqual([
      "LUCG-000101",
      "2026-12-02 09:15",
      "Se corrigió a En bodega",
    ]);
    expect(screen.queryByRole("button", { name: "Confirmar lista" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Verificación previa" })).not.toBeInTheDocument();
  });

  it("un hecho que no es la entrega usa la descripción y el vacío neutros", async () => {
    actual = lista(
      { hecho_facturado: { codigo: "EN_RUTA", nombre: "En ruta", es_entrega: false }, por_municipio: [] },
      { envios: 0, devueltos: 0 },
    );
    await cargada();
    expect(
      screen.getByText(
        "Envíos que se cobran a una cuenta en un mes, por la fecha real del hecho que se factura: En ruta. Sin valores.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Aparecen aquí cuando ocurre en ese mes el hecho que se factura. Prueba con otro mes."),
    ).toBeInTheDocument();
  });

  it("cero facturables sin nada más: vacío, sin cifras", async () => {
    actual = lista({ por_municipio: [] }, { envios: 0, bultos_entregados: 0, devueltos: 0 });
    await cargada();
    expect(screen.getByText("No hay envíos facturables en noviembre de 2026")).toBeInTheDocument();
    expect(
      screen.getByText("Aparecen aquí cuando se registran entregas de ese mes. Prueba con otro mes."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Envíos facturables")).not.toBeInTheDocument();
  });

  it.each<Record<string, number>>([{ devueltos: 2 }, { por_revisar: 1 }])("cero facturables con %o: cifras en 0 y sus secciones", async (hay) => {
    actual = lista({ por_municipio: [] }, { envios: 0, bultos_entregados: 0, devueltos: 0, ...hay });
    await cargada();
    expect(screen.getByText("Envíos facturables")).toBeInTheDocument();
    expect(screen.queryByText(/^No hay envíos facturables en/)).not.toBeInTheDocument();
    if ("por_revisar" in hay) expect(await screen.findByRole("table", { name: "Por revisar" })).toBeInTheDocument();
  });

  it("un fallo al cargar el mes ofrece «Reintentar»", async () => {
    respuestaLista = () => falla("ERROR", 500);
    abrir();
    expect(
      await screen.findByText("No pudimos cargar los facturables. Revisa la conexión y toca «Reintentar»."),
    ).toBeInTheDocument();
    respuestaLista = () => ok(actual);
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByRole("button", { name: "Descargar borrador" })).toBeInTheDocument();
  });

  it("una huella que no coincide lo dice y no ofrece nada", async () => {
    respuestaLista = () => falla("INTEGRIDAD_REPORTE", 500);
    abrir();
    expect(await screen.findByText("El documento no coincide con su huella. Avisa a soporte.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Descargar|Confirmar/ })).not.toBeInTheDocument();
  });
});

describe("descarga", () => {
  it.each([
    ["BORRADOR", "Descargar borrador", "facturables-2026-11-borrador.xlsx"],
    ["CONFIRMADA", "Descargar Excel", "facturables-2026-11.xlsx"],
  ])("%s: «%s»", async (estado, boton, archivo) => {
    actual = lista({ estado });
    await cargada();
    await userEvent.click(screen.getByRole("button", { name: boton }));
    expect(descargar).toHaveBeenCalledWith(expect.anything(), archivo);
    expect(llamadas(EXCEL)[0]![1]).toMatchObject({ params: { path: { cuenta_id: "c1", periodo: "2026-11" } } });
  });

  it("un fallo de la descarga se dice", async () => {
    descargar.mockRejectedValue(new Error("red"));
    await cargada();
    await userEvent.click(screen.getByRole("button", { name: "Descargar borrador" }));
    expect(await screen.findByText("No pudimos descargar el archivo. Inténtalo de nuevo.")).toBeInTheDocument();
  });

  it("sin conexión no se descarga ni se confirma", async () => {
    await cargada();
    act(() => onlineManager.setOnline(false));
    expect(screen.getByRole("button", { name: "Descargar borrador" })).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});
