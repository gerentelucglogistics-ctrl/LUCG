import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { claves } from "../lib/consultas";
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
const ENVIOS = "/api/v1/facturables/{cuenta_id}/{periodo}/envios";

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number, extra: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...extra },
  response: new Response(null, { status }),
});

const UNO = { id: "c1", nombre: "Tienda Uno" };
const DOS = { id: "c2", nombre: "Aliado Dos" };

type Item = { codigo: string; cumplido: boolean; bloquea: boolean; conteo: number; periodo: string | null };
const item = (codigo: string, extra: Partial<Item> = {}): Item => ({
  codigo,
  cumplido: true,
  bloquea: true,
  conteo: 0,
  periodo: null,
  ...extra,
});

function lista(extra: Record<string, unknown> = {}, totales: Record<string, number | null> = {}) {
  return {
    cuenta: UNO,
    periodo: "2026-11",
    estado: "BORRADOR",
    huella: "a".repeat(64),
    hecho_facturado: { codigo: "ENTREGADO", nombre: "Entregado", es_entrega: true },
    con_valores: true,
    totales: {
      envios: 40,
      bultos_totales: 55,
      bultos_entregados: 52,
      de_periodo_anterior: 3,
      por_revisar: 0,
      devueltos: 2,
      total: 1234000,
      total_entregas: 1234000,
      total_devoluciones: 0,
      devueltos_cobrados: 0,
      sin_tarifa: 0,
      sin_peso: 0,
      ...totales,
    },
    por_municipio: [
      { municipio: "Apartadó", envios: 30, bultos_entregados: 41, valor_entregas: 1234000 },
      { municipio: "", envios: 10, bultos_entregados: 11, valor_entregas: null },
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

const envio = (extra: Record<string, unknown> = {}) => ({
  envio_id: "e1",
  guia_lucg: "LUCG-000101",
  referencia: "REF-1",
  concepto: "ENTREGA",
  hecho_en: HORA,
  municipio: "Apartadó",
  bultos: 2,
  peso_kg: "7.200",
  valor: 11500,
  aviso: null,
  ...extra,
});

let permisos: string[];
let envios: ReturnType<typeof envio>[];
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
  envios = [envio()];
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
    if (ruta === ENVIOS) return ok({ total: envios.length, posicion: 0, limite: 50, items: envios });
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
  return renderConConsulta(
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
  const pantalla = abrir(consulta);
  await screen.findByRole("button", { name: /Descargar/ });
  return pantalla;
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

describe("mes de la URL que la lista de meses todavía no trae (WR-01)", () => {
  const conSeptiembre = () => ({
    ...meses,
    meses: [{ periodo: "2026-09", estado: "BORRADOR", facturables: 1 }, ...meses.meses],
  });

  it("«Ir a {mes}» lo abre, el selector lo muestra y los meses se vuelven a pedir", async () => {
    actual = lista({
      verificacion: [item("MES_ANTERIOR_SIN_CONFIRMAR", { cumplido: false, conteo: 1, periodo: "2026-09" })],
      puede_confirmar: false,
    });
    await cargada();
    // Llegó una entrega de septiembre después de pedir los meses.
    meses = conSeptiembre();
    await userEvent.click(screen.getByRole("link", { name: "Ir a septiembre de 2026" }));
    await waitFor(() => expect(parametros(LISTA).at(-1)).toEqual({ path: { cuenta_id: "c1", periodo: "2026-09" } }));
    await waitFor(() => expect(llamadas(MESES)).toHaveLength(2));
    await waitFor(() => expect(selector("Mes")).toHaveTextContent("septiembre de 2026 (borrador)"));
    expect(screen.getByTestId("url")).toHaveTextContent("periodo=2026-09");
  });

  it("aunque los meses sigan sin traerlo, se respeta y el selector lo muestra", async () => {
    await cargada("?cuenta_id=c1&periodo=2026-09");
    expect(parametros(LISTA)).toEqual([{ path: { cuenta_id: "c1", periodo: "2026-09" } }]);
    expect(selector("Mes")).toHaveTextContent("septiembre de 2026");
    expect(screen.getByTestId("url")).toHaveTextContent("periodo=2026-09");
    await waitFor(() => expect(llamadas(MESES)).toHaveLength(2));
  });

  it.each(["2026-13", "noviembre", "1999-01"])("«%s» tiene mala forma: abre en el mes inicial", async (pedido) => {
    await cargada(`?cuenta_id=c1&periodo=${pedido}`);
    expect(parametros(LISTA)).toEqual([{ path: { cuenta_id: "c1", periodo: "2026-11" } }]);
    expect(llamadas(MESES)).toHaveLength(1);
  });
});

describe("refrescos fallidos (WR-04, IN-01)", () => {
  it("si el refresco de las cuentas falla, la pantalla y el diálogo siguen", async () => {
    const { cliente } = await conBoton();
    await userEvent.click(confirmar());
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, o: unknown) => (ruta === CUENTAS ? falla("ERROR", 500) : base(ruta, o)));
    await act(() => cliente.refetchQueries({ queryKey: claves.cuentasFacturables }));
    // TanStack avisa a la pantalla en la siguiente vuelta del reloj.
    await act(() => new Promise((r) => setTimeout(r, 20)));
    expect(llamadas(CUENTAS)).toHaveLength(2);
    expect(screen.queryByText("No pudimos cargar las cuentas.")).not.toBeInTheDocument();
    expect(screen.getByRole("alertdialog")).toBeInTheDocument();
  });

  it("el diálogo que quitó un fallo del mes no reaparece al reintentar", async () => {
    const { cliente } = await conBoton();
    await userEvent.click(confirmar());
    respuestaLista = () => falla("ERROR", 500);
    await act(() => cliente.invalidateQueries());
    await screen.findByRole("button", { name: "Reintentar" });
    respuestaLista = () => ok(actual);
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await screen.findByRole("button", { name: "Confirmar lista" });
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });
});

describe("cifras y secciones", () => {
  it("sin valores: cinco tarjetas, «Por municipio», «Sin valores.» y nada de precios", async () => {
    actual = lista({ con_valores: false });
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
    for (const texto of ["Total", "Sin tarifa", "Sin peso", "Valor de entregas"]) {
      expect(screen.queryByText(texto)).not.toBeInTheDocument();
    }
    expect(screen.queryByRole("heading", { name: /^Envíos/ })).not.toBeInTheDocument();
    expect(llamadas(ENVIOS)).toHaveLength(0);
  });

  it("«Por revisar ({n})» con enlace al envío", async () => {
    actual = lista({}, { por_revisar: 1 });
    await cargada();
    expect(screen.getByRole("heading", { level: 2, name: "Por revisar (1)" })).toBeInTheDocument();
    expect(
      screen.getByText("No suman mientras sigan así. El motivo dice qué revisar en cada uno."),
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

  it("una página de «Por revisar» que quedó vacía vuelve a una con filas", async () => {
    actual = lista({}, { por_revisar: 1 });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, opciones: { params: { query: { posicion: number } } }) =>
      ruta === POR_REVISAR && opciones.params.query.posicion > 0
        ? ok({ total: 1, posicion: 50, limite: 50, items: [] })
        : base(ruta, opciones),
    );
    await cargada("?cuenta_id=c1&periodo=2026-11&posicion=50");
    expect(await screen.findByRole("table", { name: "Por revisar" })).toBeInTheDocument();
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
      { con_valores: false, hecho_facturado: { codigo: "EN_RUTA", nombre: "En ruta", es_entrega: false }, por_municipio: [] },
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

  it("mientras descarga, el botón queda ocupado y no se repite (IN-06)", async () => {
    let terminar!: () => void;
    descargar.mockReturnValue(new Promise<void>((r) => (terminar = r)));
    await cargada();
    const boton = screen.getByRole("button", { name: "Descargar borrador" });
    await userEvent.click(boton);
    expect(boton).toBeDisabled();
    expect(boton).toHaveAttribute("aria-busy", "true");
    await act(async () => terminar());
    expect(boton).toBeEnabled();
    expect(descargar).toHaveBeenCalledTimes(1);
  });

  it("sin conexión no se descarga ni se confirma", async () => {
    await cargada();
    act(() => onlineManager.setOnline(false));
    expect(screen.getByRole("button", { name: "Descargar borrador" })).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});

const confirmar = () => screen.getByRole("button", { name: "Confirmar lista" });
const dialogo = () => within(screen.getByRole("alertdialog"));
const enviado = (n: number) => POST.mock.calls[n]![1];
const clave = (n: number) => enviado(n).params.header["Idempotency-Key"] as string;
const confirmada = (extra: Record<string, unknown> = {}) =>
  lista({
    estado: "CONFIRMADA",
    puede_confirmar: false,
    confirmacion: { confirmada_en: HORA, confirmada_por_nombre: "Ana Coordinadora" },
    ...extra,
  });
const AVISO_CONFIRMADA = "Lista confirmada el 2026-12-02 09:15 por Ana Coordinadora. No cambia ni se vuelve a abrir.";

async function confirmarEnElDialogo() {
  await userEvent.click(confirmar());
  await userEvent.click(dialogo().getByRole("button", { name: "Confirmar lista" }));
}
/** Espera a que llegue el perfil: sin él no hay botón. */
async function conBoton() {
  const pantalla = await cargada();
  await screen.findByRole("button", { name: "Confirmar lista" });
  return pantalla;
}

describe("verificación previa", () => {
  const pendientes = [
    item("MES_NO_TERMINADO", { cumplido: false }),
    item("MES_ANTERIOR_SIN_CONFIRMAR", { cumplido: false, conteo: 1, periodo: "2026-10" }),
    item("IMPORTACIONES_SIN_TERMINAR", { cumplido: false, conteo: 2 }),
    item("CONFLICTOS_ABIERTOS", { cumplido: false, conteo: 1, bloquea: false }),
    item("ENVIOS_POR_REVISAR", { cumplido: false, conteo: 3, bloquea: false }),
  ];
  const verificacion = () => within(screen.getByRole("list", { name: "Verificación previa" }));

  it("los cinco ítems pendientes, con sus enlaces y la marca de los que bloquean", async () => {
    actual = lista({ verificacion: pendientes, puede_confirmar: false });
    await conBoton();
    const items = verificacion().getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      "Pendiente: El mes aún no terminaBloquea la confirmación",
      "Pendiente: Hay 1 mes anterior por confirmarBloquea la confirmaciónIr a octubre de 2026",
      "Pendiente: 2 importaciones sin terminarBloquea la confirmaciónVer importaciones",
      "Pendiente: 1 conflicto abierto puede cambiar esta listaVer conflictos de todas las cuentas",
      "Pendiente: 3 envíos por revisar no suman",
    ]);
    // Las importaciones son las de la cuenta elegida aquí, no la del encabezado.
    expect(screen.getByRole("link", { name: "Ver importaciones" })).toHaveAttribute(
      "href",
      "/consola/imile/importaciones?cuenta=c1",
    );
    expect(screen.getByRole("link", { name: "Ver conflictos de todas las cuentas" })).toHaveAttribute(
      "href",
      "/consola/rutas/conflictos?cuenta=c9",
    );
    await userEvent.click(screen.getByRole("link", { name: "Ir a octubre de 2026" }));
    await waitFor(() => expect(parametros(LISTA).at(-1)).toEqual({ path: { cuenta_id: "c1", periodo: "2026-10" } }));
    expect(screen.getByTestId("url")).toHaveTextContent("cuenta_id=c1");
    expect(screen.getByTestId("url")).toHaveTextContent("cuenta=c9");
  });

  it("los cumplidos se dicen y no traen enlaces", async () => {
    actual = lista({ verificacion: pendientes.map((i) => ({ ...i, cumplido: true })) });
    await conBoton();
    expect(verificacion().getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "Cumplido: El mes ya terminó",
      "Cumplido: Los meses anteriores están confirmados",
      "Cumplido: Las importaciones terminaron",
      "Cumplido: No hay conflictos abiertos",
      "Cumplido: No hay envíos por revisar",
    ]);
    expect(verificacion().queryByRole("link")).not.toBeInTheDocument();
    expect(confirmar()).toBeEnabled();
    expect(screen.queryByText(/para poder confirmar|para confirmar en este mes/)).not.toBeInTheDocument();
  });

  it("con un bloqueo el botón queda deshabilitado y dice por qué", async () => {
    actual = lista({ verificacion: [pendientes[0]], puede_confirmar: false });
    await conBoton();
    expect(confirmar()).toBeDisabled();
    expect(
      screen.getByText("Resuelve los bloqueos de la verificación para poder confirmar la lista."),
    ).toBeInTheDocument();
  });

  it("con cero facturables el botón queda deshabilitado y dice por qué", async () => {
    actual = lista({ puede_confirmar: false }, { envios: 0 });
    await conBoton();
    expect(confirmar()).toBeDisabled();
    expect(screen.getByText("No hay envíos facturables para confirmar en este mes.")).toBeInTheDocument();
  });

  it("sin «facturables.confirmar» el botón no existe", async () => {
    permisos = ["facturables.ver"];
    actual = lista({ verificacion: [pendientes[0]], puede_confirmar: false });
    await cargada();
    await waitFor(() => expect(llamadas("/api/v1/yo")).toHaveLength(1));
    expect(screen.queryByRole("button", { name: "Confirmar lista" })).not.toBeInTheDocument();
    expect(screen.queryByText(/para poder confirmar/)).not.toBeInTheDocument();
  });
});

describe("confirmar la lista", () => {
  beforeEach(() => {
    // La API congela la lista cuya huella viajó.
    POST.mockImplementation(async (_ruta: string, opciones: { body: { huella: string } }) => {
      actual = confirmada({ huella: opciones.body.huella });
      return ok(actual);
    });
  });

  it("el diálogo dice cuenta, mes y cifras; al volver no confirma y el foco regresa al botón", async () => {
    await conBoton();
    await userEvent.click(confirmar());
    expect(dialogo().getByRole("heading", { name: "Confirmar facturables de noviembre de 2026" })).toBeInTheDocument();
    expect(
      dialogo().getByText(
        "Tienda Uno: 40 envíos y 52 bultos entregados. Total: $ 1.234.000, antes de impuestos. " +
          "La lista queda fija y no se puede cambiar ni volver a abrir. " +
          "Lo que llegue después entra en el siguiente mes por confirmar.",
      ),
    ).toBeInTheDocument();
    await userEvent.click(dialogo().getByRole("button", { name: "Seguir revisando" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(confirmar()).toHaveFocus();
    expect(POST).not.toHaveBeenCalled();
  });

  it.each([
    [{ envios: 1, bultos_entregados: 1, por_revisar: 1 }, true, /^Tienda Uno: 1 envío y 1 bulto entregado\. .*1 envío por revisar queda por fuera\.$/],
    [{ por_revisar: 2 }, true, /2 envíos por revisar quedan por fuera\.$/],
    [{}, false, /^Tienda Uno: 40 envíos\. Total: \$ 1\.234\.000, antes de impuestos\. La lista queda fija/],
  ])("cuerpo con %o y entrega=%s", async (totales, esEntrega, cuerpo) => {
    actual = lista({ hecho_facturado: { codigo: "X", nombre: "En ruta", es_entrega: esEntrega } }, totales);
    await conBoton();
    await userEvent.click(confirmar());
    expect(dialogo().getByText(cuerpo)).toBeInTheDocument();
  });

  it("manda la huella que se veía y pasa a la vista confirmada, sin cambiar de mes", async () => {
    // Al confirmar, el mes por el que abriría la pantalla cambia.
    POST.mockImplementation(async () => {
      actual = confirmada();
      meses = { ...meses, periodo_inicial: "2026-12" };
      meses.meses.push({ periodo: "2026-12", estado: "BORRADOR", facturables: 4 });
      return ok(actual);
    });
    await conBoton();
    await confirmarEnElDialogo();
    expect(await screen.findByText("Lista de facturables confirmada.")).toBeInTheDocument();
    expect(enviado(0)).toMatchObject({
      params: { path: { cuenta_id: "c1", periodo: "2026-11" } },
      body: { huella: "a".repeat(64) },
    });
    expect(clave(0)).toBeTruthy();
    expect(screen.getByText(AVISO_CONFIRMADA)).toBeInTheDocument();
    expect(screen.getByText("a".repeat(64))).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descargar Excel" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Confirmar lista" })).not.toBeInTheDocument();
    expect(selector("Mes")).toHaveTextContent("noviembre de 2026");
  });

  it("si la lista cambia con el diálogo abierto, viaja la huella que se veía", async () => {
    const { cliente } = await conBoton();
    await userEvent.click(confirmar());
    actual = lista({ huella: "b".repeat(64) }, { envios: 77 });
    await act(() => cliente.invalidateQueries());
    await waitFor(() => expect(llamadas(LISTA)).toHaveLength(2));
    expect(dialogo().getByText(/^Tienda Uno: 40 envíos/)).toBeInTheDocument();
    await userEvent.click(dialogo().getByRole("button", { name: "Confirmar lista" }));
    expect(enviado(0).body).toEqual({ huella: "a".repeat(64) });
  });

  it("LISTA_CAMBIO: avisa, recarga las cifras, sigue en borrador y no confirma sola; luego manda la nueva", async () => {
    POST.mockImplementationOnce(async () => {
      actual = lista({ huella: "b".repeat(64) }, { envios: 77 });
      return falla("LISTA_CAMBIO", 409);
    });
    await conBoton();
    await confirmarEnElDialogo();
    expect(
      await screen.findByText(
        "La lista cambió mientras la revisabas y no se confirmó. Revisa las cifras nuevas y confirma otra vez.",
      ),
    ).toBeInTheDocument();
    expect(await screen.findByText("77")).toBeInTheDocument();
    expect(screen.getByText(/^Borrador:/)).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(POST).toHaveBeenCalledTimes(1);
    await waitFor(() => expect(confirmar()).toBeEnabled());
    await confirmarEnElDialogo();
    expect(enviado(1).body).toEqual({ huella: "b".repeat(64) });
    expect(clave(1)).not.toBe(clave(0));
    expect(await screen.findByText("Lista de facturables confirmada.")).toBeInTheDocument();
    expect(screen.queryByText(/La lista cambió/)).not.toBeInTheDocument();
  });

  it("LISTA_BLOQUEADA: dice los bloqueos que devolvió la API", async () => {
    POST.mockResolvedValue(
      falla("LISTA_BLOQUEADA", 409, {
        extra: { bloqueos: [{ codigo: "IMPORTACIONES_SIN_TERMINAR", conteo: 1 }, "raro"] },
      }),
    );
    await conBoton();
    await confirmarEnElDialogo();
    expect(await screen.findByText("1 importación sin terminar")).toBeInTheDocument();
    expect(
      screen.getByText("Resuelve los bloqueos de la verificación para poder confirmar la lista."),
    ).toBeInTheDocument();
  });

  it("ya confirmada por otra persona: vista confirmada, sin error", async () => {
    POST.mockImplementation(async () => {
      actual = confirmada();
      return falla("ERROR", 500);
    });
    await conBoton();
    await confirmarEnElDialogo();
    expect(await screen.findByText(AVISO_CONFIRMADA)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.queryByText("Lista de facturables confirmada.")).not.toBeInTheDocument();
  });

  const OTRA_LISTA =
    "Otra persona ya había confirmado este mes y su lista no es la que revisabas. Revisa las cifras.";

  it("confirmada antes por otra persona con otra lista: alerta y no éxito (WR-03)", async () => {
    POST.mockImplementation(async () => {
      actual = confirmada({ huella: "b".repeat(64) });
      return ok(actual);
    });
    await conBoton();
    await confirmarEnElDialogo();
    expect(await screen.findByText(OTRA_LISTA)).toBeInTheDocument();
    expect(screen.queryByText("Lista de facturables confirmada.")).not.toBeInTheDocument();
    expect(screen.getByText(AVISO_CONFIRMADA)).toBeInTheDocument();
  });

  it.each([
    ["con éxito", () => ok((actual = confirmada())), "Lista de facturables confirmada."],
    ["con un rechazo", () => falla("LISTA_CAMBIO", 409), /^La lista cambió/],
  ])("%s el foco va al resultado (IN-02)", async (_, responder, texto) => {
    // Como en la red, la respuesta llega después de que el diálogo devolvió el foco.
    POST.mockImplementation(() => new Promise((r) => setTimeout(() => r(responder()), 20)));
    await conBoton();
    await confirmarEnElDialogo();
    const aviso = await screen.findByText(texto);
    await waitFor(() => expect(document.activeElement).toContainElement(aviso));
    expect(document.activeElement).not.toBe(document.body);
  });

  it("después de confirmar, un refresco posterior manda (IN-03)", async () => {
    const { cliente } = await conBoton();
    await confirmarEnElDialogo();
    await screen.findByText("Lista de facturables confirmada.");
    actual = confirmada({ corregidos_despues: [revision()] });
    await act(() => cliente.invalidateQueries());
    expect(
      await screen.findByRole("heading", { level: 2, name: "Corregidos después de confirmar (1)" }),
    ).toBeInTheDocument();
    respuestaLista = () => falla("INTEGRIDAD_REPORTE", 500);
    await act(() => cliente.invalidateQueries());
    expect(await screen.findByText("El documento no coincide con su huella. Avisa a soporte.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Descargar/ })).not.toBeInTheDocument();
  });

  it("error de red: su aviso y la misma clave al reintentar", async () => {
    POST.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    await conBoton();
    await confirmarEnElDialogo();
    expect(
      await screen.findByText("No pudimos confirmar la lista. Revisa la conexión e inténtalo de nuevo."),
    ).toBeInTheDocument();
    await waitFor(() => expect(confirmar()).toBeEnabled());
    await confirmarEnElDialogo();
    expect(await screen.findByText("Lista de facturables confirmada.")).toBeInTheDocument();
    expect(clave(1)).toBe(clave(0));
  });

  it("mientras responde el botón queda ocupado", async () => {
    POST.mockReturnValue(new Promise(() => {}));
    await conBoton();
    await confirmarEnElDialogo();
    expect(confirmar()).toBeDisabled();
    expect(confirmar()).toHaveAttribute("aria-busy", "true");
  });

  it("al cambiar de mes no se hereda el aviso", async () => {
    POST.mockRejectedValue(new TypeError("Failed to fetch"));
    await conBoton();
    await confirmarEnElDialogo();
    await screen.findByText(/^No pudimos confirmar la lista/);
    await elegir("Mes", "octubre de 2026 (confirmada)");
    expect(screen.queryByText(/^No pudimos confirmar la lista/)).not.toBeInTheDocument();
  });
});

/** La cifra y el detalle de una tarjeta, por su etiqueta. */
const tarjeta = (etiqueta: string) => screen.getByText(etiqueta, { selector: "div > span" }).parentElement!.textContent;

describe("facturables con valores (5.1)", () => {
  it("«Total» primero, «Sin tarifa», «Sin peso», «Valor de entregas» y la descripción con valores", async () => {
    await cargada();
    expect(tarjeta("Total")).toBe("Total$ 1.234.000Antes de impuestos");
    expect(tarjeta("Devueltos")).toBe("Devueltos2No se cobran");
    expect(tarjeta("Sin tarifa")).toBe("Sin tarifa0Sin valor");
    expect(tarjeta("Sin peso")).toBe("Sin peso0Con el precio base");
    expect(
      screen.getByText(
        "Envíos que se cobran a una cuenta en un mes, por la fecha real de la entrega. Valores antes de impuestos; no es una factura.",
      ),
    ).toBeInTheDocument();
    expect(textos("Por municipio")).toEqual(["Apartadó", "30", "41", "$ 1.234.000", "Sin municipio", "10", "11", "—"]);
  });

  it("sin ningún valor el total es «—»; con sin tarifa dice cuántos no incluye", async () => {
    actual = lista({}, { total: null, total_entregas: null, total_devoluciones: null, sin_tarifa: 1 });
    await cargada();
    expect(tarjeta("Total")).toBe("Total—Antes de impuestos. No incluye 1 envío sin tarifa");
  });

  it("con devoluciones cobradas: las dos cifras, las que da la API", async () => {
    actual = lista({}, { total: 999, total_entregas: 1200000, total_devoluciones: 34000, devueltos_cobrados: 1 });
    await cargada();
    expect(tarjeta("Total")).toBe("Total$ 999Antes de impuestos. Entregas $ 1.200.000 · Devoluciones $ 34.000");
    expect(tarjeta("Devueltos")).toBe("Devueltos21 se cobra");
  });

  it("un mes con solo devoluciones cobradas no está vacío y se puede confirmar", async () => {
    actual = lista({ por_municipio: [] }, { envios: 0, bultos_entregados: 0, devueltos: 2, devueltos_cobrados: 2 });
    await conBoton();
    expect(screen.queryByText(/^No hay envíos facturables en/)).not.toBeInTheDocument();
    expect(confirmar()).toBeEnabled();
    expect(await screen.findByRole("table", { name: "Envíos" })).toBeInTheDocument();
  });

  it("avisos sin tarifa y sin peso, con su enlace a la cuenta elegida aquí", async () => {
    actual = lista({
      verificacion: [
        item("ENVIOS_SIN_TARIFA", { cumplido: false, conteo: 1, bloquea: false }),
        item("ENVIOS_SIN_PESO", { cumplido: false, conteo: 2, bloquea: false }),
      ],
    });
    await conBoton();
    const items = within(screen.getByRole("list", { name: "Verificación previa" })).getAllByRole("listitem");
    expect(items.map((li) => li.textContent)).toEqual([
      "Pendiente: 1 envío sin tarifa va sin valorVer precios por resolver",
      "Pendiente: 2 envíos sin peso van con el precio baseVer precios por resolver",
    ]);
    expect(screen.getAllByRole("link", { name: "Ver precios por resolver" }).map((a) => a.getAttribute("href"))).toEqual([
      "/consola/reportes/precios?cuenta=c9&cuenta_id=c1&aviso=SIN_TARIFA",
      "/consola/reportes/precios?cuenta=c9&cuenta_id=c1&aviso=SIN_PESO",
    ]);
    expect(confirmar()).toBeEnabled();
  });

  it("el diálogo dice el total y cuántos quedan sin valor", async () => {
    actual = lista({}, { sin_tarifa: 1 });
    await conBoton();
    await userEvent.click(confirmar());
    expect(
      dialogo().getByText(
        /Total: \$ 1\.234\.000, antes de impuestos\. 1 envío sin tarifa queda sin valor en esta lista y no se podrá corregir después\./,
      ),
    ).toBeInTheDocument();
  });

  it.each([
    ["LISTA_CAMBIO", "La lista cambió mientras la revisabas y no se confirmó. Revisa las cifras nuevas y confirma otra vez."],
    ["LISTA_OCUPADA", "Hay envíos de esta lista cambiando en este momento. Intenta de nuevo."],
  ])("%s: su mensaje y nada confirmado", async (codigo, texto) => {
    POST.mockResolvedValue(falla(codigo, 409));
    await conBoton();
    await confirmarEnElDialogo();
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.getByText(/^Borrador:/)).toBeInTheDocument();
  });

  it("YA_COBRADO_EN_OTRA_LISTA sale en «Por revisar» con el texto de la API", async () => {
    const motivo_texto = "Ya se cobró su devolución en la lista de octubre de 2026";
    actual = lista({}, { por_revisar: 1 });
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, o: unknown) =>
      ruta === POR_REVISAR
        ? ok({ total: 1, posicion: 0, limite: 50, items: [revision({ motivo: "YA_COBRADO_EN_OTRA_LISTA", motivo_texto })] })
        : base(ruta, o),
    );
    await cargada();
    expect(await screen.findByText(motivo_texto, { selector: "td" })).toBeInTheDocument();
  });
});

describe("carga y textos largos (5.1)", () => {
  const pendiente = (ruta: string) => {
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (r: string, o: unknown) => (r === ruta ? new Promise(() => {}) : base(r, o)));
  };

  it("mientras carga el mes sale el esqueleto y ningún monto", async () => {
    pendiente(LISTA);
    abrir();
    await waitFor(() => expect(llamadas(LISTA)).toHaveLength(1));
    expect(await screen.findByText("Cargando…")).toBeInTheDocument();
    expect(screen.queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("mientras carga «Envíos» sale su esqueleto, sin filas ni conteo", async () => {
    pendiente(ENVIOS);
    await cargada();
    const seccion = (await screen.findByRole("heading", { level: 2, name: "Envíos" })).parentElement!;
    expect(within(seccion).getByText("Cargando…")).toBeInTheDocument();
    expect(within(seccion).queryByText(/\$/)).not.toBeInTheDocument();
  });

  it("una referencia y un municipio largos parten línea en todas las tablas del mes", async () => {
    const referencia = "R".repeat(80);
    const municipio = "San Juan de ".repeat(8).trim();
    envios = [envio({ referencia, municipio })];
    actual = lista(
      { por_municipio: [{ municipio, envios: 1, bultos_entregados: 2, valor_entregas: 11500 }] },
      { por_revisar: 1 },
    );
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, o: unknown) =>
      ruta === POR_REVISAR ? ok({ total: 1, posicion: 0, limite: 50, items: [revision({ referencia })] }) : base(ruta, o),
    );
    await cargada();
    for (const [tabla, textosLargos] of [
      ["Envíos", [referencia, municipio]],
      ["Por municipio", [municipio]],
      ["Por revisar", [referencia]],
    ] as const) {
      const pintada = await screen.findByRole("table", { name: tabla });
      for (const texto of textosLargos) expect(within(pintada).getByText(texto)).toHaveClass("wrap-anywhere");
    }
  });
});

describe("«Envíos» con su valor (5.1)", () => {
  const AVISO_LARGO = { envio_id: "e2", guia_lucg: "LUCG-000102", referencia: null, concepto: "DEVOLUCION", peso_kg: null };

  it("cada envío con su valor, su peso y su aviso", async () => {
    envios = [envio(), envio({ ...AVISO_LARGO, municipio: "", valor: null, aviso: "SIN_TARIFA" })];
    await cargada();
    expect(await screen.findByRole("heading", { level: 2, name: "Envíos (2)" })).toBeInTheDocument();
    expect(textos("Envíos")).toEqual([
      "LUCG-000101", "REF-1", "Entrega", "2026-12-02 09:15", "Apartadó", "2", "7,2 kg", "$ 11.500", "—",
      "LUCG-000102", "—", "Devolución", "2026-12-02 09:15", "Sin municipio", "2", "—", "—", "Sin tarifa",
    ]);
    expect(within(screen.getByRole("table", { name: "Envíos" })).getByRole("link", { name: "LUCG-000101" })).toHaveAttribute(
      "href",
      "/consola/envios/e1?cuenta=c9",
    );
    expect(parametros(ENVIOS)).toEqual([{ path: { cuenta_id: "c1", periodo: "2026-11" }, query: { posicion: 0, limite: 50 } }]);
  });

  it("sin envíos la sección no sale", async () => {
    envios = [];
    await cargada();
    await waitFor(() => expect(llamadas(ENVIOS)).toHaveLength(1));
    await waitFor(() => expect(screen.queryByRole("heading", { name: /^Envíos/ })).not.toBeInTheDocument());
  });

  it("el filtro va a la URL y limpia la página; con filtro y sin filas, lo dice", async () => {
    await cargada("?cuenta_id=c1&periodo=2026-11&pagina_envios=50&posicion=50");
    await screen.findByRole("table", { name: "Envíos" });
    envios = [];
    await elegir("Aviso", "Sin peso");
    expect(await screen.findByText("Ningún envío coincide")).toBeInTheDocument();
    const url = screen.getByTestId("url");
    expect(url).toHaveTextContent("aviso_envios=SIN_PESO");
    expect(url).not.toHaveTextContent("pagina_envios");
    expect(url).toHaveTextContent("posicion=50");
    expect(parametros(ENVIOS).at(-1)).toEqual({
      path: { cuenta_id: "c1", periodo: "2026-11" },
      query: { aviso: "SIN_PESO", posicion: 0, limite: 50 },
    });
  });

  it("la página sale de la URL y un aviso desconocido se ignora", async () => {
    envios = Array.from({ length: 2 }, (_, i) => envio({ envio_id: `e${i}` }));
    await cargada("?cuenta_id=c1&periodo=2026-11&pagina_envios=50&aviso_envios=OTRO");
    await waitFor(() =>
      expect(parametros(ENVIOS)[0]).toEqual({ path: { cuenta_id: "c1", periodo: "2026-11" }, query: { posicion: 50, limite: 50 } }),
    );
  });

  const VIEJOS = "&posicion=50&pagina_envios=50&aviso_envios=SIN_PESO";
  const limpia = () => {
    for (const clave of ["posicion", "pagina_envios", "aviso_envios"]) {
      expect(screen.getByTestId("url")).not.toHaveTextContent(clave);
    }
  };

  it.each([
    ["Mes", "octubre de 2026 (confirmada)", "periodo=2026-10"],
    ["Cuenta", "Aliado Dos", "cuenta_id=c2"],
  ])("cambiar %s limpia las tres claves", async (campo, opcion, queda) => {
    await cargada(`?cuenta_id=c1&periodo=2026-11${VIEJOS}`);
    await elegir(campo, opcion);
    await waitFor(() => expect(screen.getByTestId("url")).toHaveTextContent(queda));
    limpia();
  });

  it("el enlace a un mes anterior también las limpia", async () => {
    actual = lista({
      verificacion: [item("MES_ANTERIOR_SIN_CONFIRMAR", { cumplido: false, conteo: 1, periodo: "2026-10" })],
    });
    await cargada(`?cuenta_id=c1&periodo=2026-11${VIEJOS}`);
    await userEvent.click(screen.getByRole("link", { name: "Ir a octubre de 2026" }));
    await waitFor(() => expect(screen.getByTestId("url")).toHaveTextContent("periodo=2026-10"));
    limpia();
  });

  it("si falla, ofrece «Reintentar»", async () => {
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, o: unknown) => (ruta === ENVIOS ? falla("ERROR", 500) : base(ruta, o)));
    await cargada();
    expect(
      await screen.findByText("No pudimos cargar los envíos. Revisa la conexión y toca «Reintentar»."),
    ).toBeInTheDocument();
  });
});
