import { focusManager, onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import CierreMes from "./CierreMes";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));
const descargar = vi.fn();
vi.mock("../lib/descargar", () => ({ descargar: (...a: unknown[]) => descargar(...a) }));

const CUENTA = { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true };
const MUNICIPIOS = [{ codigo: "05837", nombre: "Turbo", activo: true }];

const OK = (codigo: string) => ({ codigo, cumplido: true, bloquea: true, conteo: 0, cuenta_id: null, detalle: null });
const VERIFICACION_LIBRE = {
  periodo: "2026-11",
  estado: "ABIERTO",
  puede_cerrar: true,
  items: [OK("IMPORTACIONES_EN_CURSO"), OK("DAS_PENDIENTES"), OK("MES_NO_TERMINADO")],
};
const VERIFICACION_BLOQUEADA = {
  periodo: "2026-11",
  estado: "ABIERTO",
  puede_cerrar: false,
  items: [
    OK("MES_NO_TERMINADO"),
    { codigo: "DAS_PENDIENTES", cumplido: false, bloquea: true, conteo: 3, cuenta_id: "c1", detalle: null },
    {
      codigo: "IMPORTACIONES_EN_CURSO",
      cumplido: false,
      bloquea: true,
      conteo: 1,
      cuenta_id: "c1",
      detalle: [{ id: "i1", tipo: "ENTREGAS", estado: "PROCESANDO", creado_en: "2026-12-01T15:00:00Z" }],
    },
  ],
};
const REPORTE = {
  periodo: "2026-11",
  cuenta_id: "c1",
  estado: "BORRADOR",
  mes_terminado: true,
  corte: "2026-12-01T04:59:59Z",
  huella: null,
  congelado_en: null,
  cerrado_por: null,
  reporte: {
    periodo: "2026-11",
    corte: "2026-12-01T04:59:59Z",
    entregas: {
      total: 40,
      por_municipio: [{ municipio_codigo: "05837", entregas: 40 }],
      por_repartidor: [
        { repartidor_id: "r1", nombre: "Ana Pérez", clase: "LIQUIDABLE", das: ["DA-1", "DA-2"], entregas: 30 },
        { repartidor_id: null, nombre: null, clase: "PENDIENTE", das: ["DA-9"], entregas: 10 },
      ],
    },
    pendientes_al_corte: 5,
    vencidos: [
      {
        guia: "IM1",
        guia_lucg: "LUCG-1",
        municipio_codigo: "05837",
        llegada: null,
        fecha_limite: "2026-11-20T04:59:00Z",
        entregado_en: null,
        retraso_dias: 10,
        multa_estado: "POR_CONFIRMAR",
        multa_monto: null,
      },
    ],
    tarde: [],
    multa: { estado: "POR_CONFIRMAR", tipo: null, total: null, leyenda: "por confirmar: gerencia" },
    aviso: {
      calculado_en: "2026-12-07T15:00:00Z",
      ultima_entrega_importada: "2026-11-30T20:00:00Z",
      ultima_importacion_entregas: "2026-12-01T05:00:00Z",
    },
  },
};
const REPORTE_CERRADO = {
  ...REPORTE,
  estado: "CERRADO",
  huella: "a".repeat(64),
  congelado_en: "2026-12-07T16:00:00Z",
  cerrado_por: "u1",
};
const CIERRE_OK = {
  periodo: "2026-11",
  estado: "CERRADO",
  cerrado_en: "2026-12-07T16:00:00Z",
  cerrado_por: "u1",
  huella: "b".repeat(64),
  reportes: [],
};

let datos: { periodos: unknown; verificacion: unknown; reporte: unknown };

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  descargar.mockReset();
  descargar.mockResolvedValue(undefined);
  datos = {
    periodos: [
      { periodo: "2026-10", estado: "CERRADO", cerrado_en: "2026-11-05T15:00:00Z", cerrado_por: "u1", huella: "c".repeat(64) },
      { periodo: "2026-11", estado: "ABIERTO", cerrado_en: null, cerrado_por: null, huella: null },
    ],
    verificacion: VERIFICACION_LIBRE,
    reporte: REPORTE,
  };
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas") return { data: [CUENTA] };
    if (ruta === "/api/v1/catalogos/municipios") return { data: MUNICIPIOS };
    if (ruta === "/api/v1/liquidacion/periodos") return { data: datos.periodos };
    if (ruta === "/api/v1/cierres/imile/{periodo}/verificacion") return { data: datos.verificacion };
    if (ruta === "/api/v1/cierres/imile/{periodo}") return { data: datos.reporte };
    return { data: {} };
  });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

function Ubicacion() {
  return <span data-testid="ubicacion">{useLocation().pathname}</span>;
}

function renderCierre(ruta: string) {
  return renderConConsulta(
    <>
      <Routes>
        <Route path="/consola/imile/cierre" element={<CierreMes />} />
        <Route path="/consola/imile/cierre/:periodo" element={<CierreMes />} />
      </Routes>
      <Link to="/consola/imile/cierre/2026-12?cuenta=c1">Ir a diciembre</Link>
      <Ubicacion />
    </>,
    { ruta },
  );
}

async function cierreListo() {
  await screen.findByRole("heading", { name: /Cierre de mes IMILE/ });
  await screen.findByRole("heading", { name: /Reporte (en borrador|congelado)/ });
}

describe("Cierre de mes: verificación y reporte", () => {
  it("sin la verificación de la API todavía no pinta «Cerrar mes» (no se sabe si el mes sigue abierto)", async () => {
    let soltar: (v: { data: unknown }) => void = () => {};
    const enEspera = new Promise<{ data: unknown }>((r) => (soltar = r));
    const base = GET.getMockImplementation()!;
    GET.mockImplementation((ruta: string) =>
      ruta === "/api/v1/cierres/imile/{periodo}/verificacion" ? enEspera : base(ruta),
    );
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await screen.findByRole("heading", { name: /Cierre de mes IMILE/ });
    await waitFor(() => expect(GET).toHaveBeenCalledWith("/api/v1/cierres/imile/{periodo}/verificacion", expect.anything()));
    expect(screen.queryByRole("button", { name: "Cerrar mes" })).toBeNull();
    await act(async () => soltar({ data: VERIFICACION_LIBRE }));
    expect(await screen.findByRole("button", { name: "Cerrar mes" })).toBeEnabled();
  });

  it("con un bloqueo deshabilita «Cerrar mes» y muestra la cuenta, el conteo y la importación atascada", async () => {
    datos.verificacion = VERIFICACION_BLOQUEADA;
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(screen.getByRole("button", { name: "Cerrar mes" })).toBeDisabled();
    expect(screen.getByText("3 DA sin equivalencia resuelta.")).toBeInTheDocument();
    expect(await screen.findAllByText("Cuenta: IMILE")).toHaveLength(2);
    expect(screen.getByText("Hay 1 importación en curso o atascada.")).toBeInTheDocument();
    expect(screen.getByText(/Archivo de entregas · Procesando · 2026-12-01 10:00/)).toBeInTheDocument();
    expect(screen.getByText(/Vuelve a subir el mismo archivo en «Cargar archivo» para reanudarla/)).toBeInTheDocument();
    expect(screen.getAllByText("Bloquea el cierre")).toHaveLength(2);
    expect(screen.getByText("Resuelve los bloqueos de la verificación para poder cerrar el mes.")).toBeInTheDocument();
  });

  it("muestra el reporte: indicadores, repartidores, municipios, vencidos, multa por confirmar y la última entrega", async () => {
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(screen.getByText("Entregas del mes").nextSibling).toHaveTextContent("40");
    expect(screen.getByText("Pendientes al corte").nextSibling).toHaveTextContent("5");
    expect(screen.getAllByText("Multa")[0]!.nextSibling).toHaveTextContent("por confirmar: gerencia");
    expect(screen.getAllByText("Ana Pérez").length).toBeGreaterThan(0);
    expect(screen.getAllByText("DA-1, DA-2").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Sin repartidor").length).toBeGreaterThan(0);
    expect((await screen.findAllByText("Turbo")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("IM1").length).toBeGreaterThan(0);
    expect(screen.getByText(/Última entrega importada de este periodo: 2026-11-30 15:00/)).toBeInTheDocument();
    expect(screen.getByText(/mes de entrega y la liquidación, por periodo de destino/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descargar reporte .xlsx" })).toBeEnabled();
  });

  it("volver a la pestaña no recalcula la verificación ni el reporte (son costosos)", async () => {
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    const pedidos = () =>
      GET.mock.calls.filter((c) => c[0] === "/api/v1/cierres/imile/{periodo}/verificacion" || c[0] === "/api/v1/cierres/imile/{periodo}").length;
    const antes = pedidos();
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await new Promise((r) => setTimeout(r, 50));
    expect(pedidos()).toBe(antes);
  });

  it("descarga el .xlsx del reporte", async () => {
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    await userEvent.click(screen.getByRole("button", { name: "Descargar reporte .xlsx" }));
    expect(descargar).toHaveBeenCalledWith(expect.anything(), "reporte-cierre-imile-2026-11.xlsx");
    expect(GET).toHaveBeenCalledWith("/api/v1/cierres/imile/{periodo}/reporte.xlsx", {
      params: { path: { periodo: "2026-11" }, query: { cuenta_id: "c1" } },
      parseAs: "blob",
    });
  });
});

describe("Cierre de mes: vencidos en devolución al corte (D-16)", () => {
  const CIFRA = "Vencidos en devolución al corte";
  const fila = (n: number) => ({ ...REPORTE.reporte.vencidos[0]!, guia: `IMD${n}`, guia_lucg: `LUCG-D${n}`, retraso_dias: n });
  const conGrupo = (grupo: unknown) => ({ ...REPORTE, reporte: { ...REPORTE.reporte, vencidos_en_devolucion: grupo } });

  it("con envíos en el grupo pinta la cifra y la tabla con las columnas de «Vencidos al corte»", async () => {
    datos.reporte = conGrupo([fila(1), fila(2)]);
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(screen.getByText(CIFRA).nextSibling).toHaveTextContent("2");
    const columnas = (nombre: string) =>
      within(screen.getByRole("table", { name: nombre }))
        .getAllByRole("columnheader")
        .map((c) => c.textContent);
    expect(columnas("Vencidos en devolución")).toEqual(columnas("Vencidos al corte"));
    expect(within(screen.getByRole("table", { name: "Vencidos en devolución" })).getByText("IMD2")).toBeInTheDocument();
  });

  it("un mes sin casos muestra la cifra en 0 y ninguna tabla del grupo", async () => {
    datos.reporte = conGrupo([]);
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(screen.getByText(CIFRA).nextSibling).toHaveTextContent("0");
    expect(screen.queryByRole("table", { name: "Vencidos en devolución" })).not.toBeInTheDocument();
  });

  it.each([
    ["null", conGrupo(null)],
    ["ausente", REPORTE],
  ])("un mes congelado antes, con el grupo %s, no pinta cifra ni tabla", async (_, reporte) => {
    datos.reporte = reporte;
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(screen.queryByText(CIFRA)).not.toBeInTheDocument();
    expect(screen.queryByRole("table", { name: "Vencidos en devolución" })).not.toBeInTheDocument();
  });
});

describe("Cierre de mes: cerrar", () => {
  it("confirma sin motivo, llama al POST y muestra CERRADO, quién, cuándo y la huella", async () => {
    POST.mockImplementation(async () => {
      datos.reporte = REPORTE_CERRADO;
      datos.verificacion = { ...VERIFICACION_LIBRE, estado: "CERRADO", items: [] };
      return { data: CIERRE_OK };
    });
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar mes" }));
    const dialogo = await screen.findByRole("alertdialog");
    expect(within(dialogo).queryByLabelText("Motivo")).toBeNull();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Cerrar mes" }));

    expect(POST).toHaveBeenCalledWith("/api/v1/cierres/imile/{periodo}/cerrar", {
      params: { path: { periodo: "2026-11" } },
    });
    expect(await screen.findByText(/Estado: CERRADO/)).toBeInTheDocument();
    expect(screen.getByText(/Cerrado por u1/)).toBeInTheDocument();
    expect(screen.getByText(/Reporte congelado el 2026-12-07 11:00/)).toBeInTheDocument();
    expect(screen.getByText("b".repeat(64))).toBeInTheDocument();
    // Tras el cierre ya no se ofrece cerrar y el reporte se vuelve a pedir ya congelado.
    expect(screen.queryByRole("button", { name: "Cerrar mes" })).toBeNull();
    expect(await screen.findByText("Reporte congelado")).toBeInTheDocument();
  });

  it("al cerrar un mes y pasar a otro, el otro se muestra abierto y con «Cerrar mes» (no hereda el cierre)", async () => {
    POST.mockResolvedValue({ data: CIERRE_OK });
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar mes" }));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cerrar mes" }));
    expect(await screen.findByText(/Estado: CERRADO/)).toBeInTheDocument();

    await userEvent.click(screen.getByRole("link", { name: "Ir a diciembre" }));
    expect(await screen.findByRole("heading", { name: /diciembre de 2026/ })).toBeInTheDocument();
    expect(screen.queryByText(/Estado: CERRADO/)).toBeNull();
    expect(await screen.findByRole("button", { name: "Cerrar mes" })).toBeEnabled();
  });

  it("un 409 CIERRE_BLOQUEADO muestra los bloqueos que devolvió la API aunque la verificación dijera que sí", async () => {
    POST.mockResolvedValue({
      error: {
        title: "CIERRE_BLOQUEADO",
        detail: "El cierre del mes tiene bloqueos pendientes; revisa la verificación previa",
        extra: { bloqueos: [{ codigo: "DAS_PENDIENTES", cuenta_id: "c1", conteo: 2 }] },
      },
      response: { status: 409 },
    });
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar mes" }));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cerrar mes" }));
    const alerta = await screen.findByRole("alert");
    expect(alerta).toHaveTextContent("El cierre del mes tiene bloqueos pendientes");
    expect(alerta).toHaveTextContent("2 DA sin equivalencia resuelta.");
    expect(screen.getByRole("button", { name: "Cerrar mes" })).toBeEnabled();
  });

  it("un 403 dice que el usuario no puede cerrar el mes", async () => {
    POST.mockResolvedValue({ error: { title: "ACTOR_SIN_PERMISO", detail: "x" }, response: { status: 403 } });
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar mes" }));
    await userEvent.click(within(await screen.findByRole("alertdialog")).getByRole("button", { name: "Cerrar mes" }));
    expect(await screen.findByText("Tu usuario no puede cerrar el mes.")).toBeInTheDocument();
  });

  it("sin conexión deshabilita «Cerrar mes» y lo explica", async () => {
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("El cierre no está disponible sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cerrar mes" })).toBeDisabled();
  });

  it("con el periodo CERRADO no ofrece cerrar y dice que el reporte está congelado", async () => {
    datos.reporte = REPORTE_CERRADO;
    datos.verificacion = { ...VERIFICACION_LIBRE, estado: "CERRADO", items: [] };
    datos.periodos = [
      { periodo: "2026-11", estado: "CERRADO", cerrado_en: "2026-12-07T16:00:00Z", cerrado_por: "u1", huella: "a".repeat(64) },
    ];
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(screen.queryByRole("button", { name: "Cerrar mes" })).toBeNull();
    expect(screen.getByText(/Reporte congelado el 2026-12-07 11:00/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descargar reporte .xlsx" })).toBeEnabled();
    expect(screen.queryByText("Verificación previa")).toBeNull();
  });
});

describe("Cierre de mes: cuenta sin conector y nombres (fase 3.5.1, D-08, D-12)", () => {
  const fallaReporte = (status: number, title: string) => {
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/cierres/imile/{periodo}" ? { error: { title }, response: { status } } : base(ruta),
    );
  };

  it("un 409 CUENTA_SIN_CONECTOR del reporte muestra el estado de la cuenta, sin «Reintentar»", async () => {
    fallaReporte(409, "CUENTA_SIN_CONECTOR");
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    expect(await screen.findByText("Esta cuenta no usa el conector IMILE")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Ir a Envíos" })).toHaveAttribute("href", "/consola/envios?cuenta=c1");
    expect(screen.queryByRole("button", { name: "Reintentar" })).not.toBeInTheDocument();
  });

  it("un 404 del reporte sigue diciendo que la cuenta no tiene reporte en el periodo", async () => {
    fallaReporte(404, "NO_ENCONTRADO");
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    expect(await screen.findByText("Esta cuenta no tiene reporte IMILE en este periodo.")).toBeInTheDocument();
  });

  it("si las DA pendientes son de una cuenta inactiva, dice que hay que reactivarla en vez de enlazar a otra", async () => {
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, opciones?: { params?: { query?: { tipo?: string } } }) => {
      if (ruta === "/api/v1/cuentas") {
        const inactiva = { id: "c8", nombre: "Aliada Antigua", tipo: "ALIADO", estado: "INACTIVA" };
        return { data: opciones?.params?.query?.tipo ? [CUENTA] : [CUENTA, inactiva] };
      }
      if (ruta === "/api/v1/cierres/imile/{periodo}/verificacion") {
        const pendiente = { codigo: "DAS_PENDIENTES", cumplido: false, bloquea: true, conteo: 3, cuenta_id: "c8", detalle: null };
        return { data: { ...VERIFICACION_BLOQUEADA, items: [pendiente] } };
      }
      return base(ruta, opciones);
    });
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    expect(await screen.findByText(/La cuenta está inactiva\. Reactívala en Administración/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Resolver equivalencias" })).toBeNull();
  });

  it("los enlaces de un bloqueo abren la cuenta del ítem, no la del encabezado", async () => {
    const OTRA = { ...CUENTA, id: "c2", nombre: "IMILE Norte", estado: "ACTIVA" };
    datos.verificacion = { ...VERIFICACION_BLOQUEADA, items: VERIFICACION_BLOQUEADA.items.map((i) => ({ ...i, cuenta_id: i.cuenta_id && "c2" })) };
    const base = GET.getMockImplementation()!;
    GET.mockImplementation(async (ruta: string, o?: unknown) => (ruta === "/api/v1/cuentas" ? { data: [CUENTA, OTRA] } : base(ruta, o)));
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    expect(await screen.findByRole("link", { name: "Resolver equivalencias" })).toHaveAttribute("href", "/consola/imile/equivalencias?cuenta=c2");
    expect(screen.getByRole("link", { name: "Ver importaciones" })).toHaveAttribute("href", "/consola/imile/importaciones?cuenta=c2");
  });

  it("una importación en curso de una cuenta inactiva pide reactivarla, no volver a subir el archivo", async () => {
    datos.verificacion = { ...VERIFICACION_BLOQUEADA, items: [{ ...VERIFICACION_BLOQUEADA.items[2]!, cuenta_id: "c8" }] };
    const base = GET.getMockImplementation()!;
    const inactiva = { id: "c8", nombre: "Aliada Antigua", tipo: "ALIADO", estado: "INACTIVA" };
    GET.mockImplementation(async (ruta: string, o?: { params?: { query?: { tipo?: string } } }) =>
      ruta === "/api/v1/cuentas" ? { data: o?.params?.query?.tipo ? [CUENTA] : [CUENTA, inactiva] } : base(ruta, o),
    );
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    expect(await screen.findByText(/La cuenta está inactiva\. Reactívala/)).toBeInTheDocument();
    expect(screen.queryByText(/Vuelve a subir el mismo archivo/)).toBeNull();
    expect(screen.queryByRole("link", { name: "Ver importaciones" })).toBeNull();
  });

  it("la verificación nombra también las cuentas inactivas y de otros tipos", async () => {
    const INACTIVA = { id: "c8", nombre: "Aliada Antigua", tipo: "ALIADO", estado: "INACTIVA" };
    const DIRECTA = { id: "c9", nombre: "Tienda Directa", tipo: "DIRECTO", estado: "ACTIVA" };
    const item = VERIFICACION_BLOQUEADA.items[1]!;
    datos.verificacion = {
      ...VERIFICACION_BLOQUEADA,
      items: [
        { ...item, cuenta_id: "c8" },
        { ...item, cuenta_id: "c9" },
      ],
    };
    const base = GET.getMockImplementation()!;
    const consultas: { tipo?: string; estado?: string }[] = [];
    GET.mockImplementation(async (ruta: string, opciones?: { params: { query: { tipo?: string; estado?: string } } }) => {
      if (ruta !== "/api/v1/cuentas") return base(ruta);
      const query = opciones!.params.query;
      consultas.push(query);
      return { data: query.tipo ? [CUENTA] : [CUENTA, INACTIVA, DIRECTA] };
    });
    renderCierre("/consola/imile/cierre/2026-11?cuenta=c1");
    await cierreListo();
    expect(await screen.findByText("Cuenta: Aliada Antigua")).toBeInTheDocument();
    expect(screen.getByText("Cuenta: Tienda Directa")).toBeInTheDocument();
    expect(screen.queryByText(/Cuenta: c[89]/)).not.toBeInTheDocument();
    expect(consultas.some((q) => q.tipo === undefined && q.estado === undefined)).toBe(true);
  });
});

describe("Cierre de mes sin periodo en la URL", () => {
  it("va al periodo ABIERTO más antiguo", async () => {
    datos.periodos = [
      { periodo: "2026-10", estado: "CERRADO", cerrado_en: null, cerrado_por: null, huella: null },
      { periodo: "2026-11", estado: "ABIERTO", cerrado_en: null, cerrado_por: null, huella: null },
      { periodo: "2026-12", estado: "ABIERTO", cerrado_en: null, cerrado_por: null, huella: null },
    ];
    renderCierre("/consola/imile/cierre?cuenta=c1");
    await waitFor(() => expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/imile/cierre/2026-11"));
  });

  it("con todos cerrados va al más reciente, en solo lectura", async () => {
    datos.periodos = [
      { periodo: "2026-10", estado: "CERRADO", cerrado_en: "2026-11-05T15:00:00Z", cerrado_por: "u1", huella: "c".repeat(64) },
      { periodo: "2026-11", estado: "CERRADO", cerrado_en: "2026-12-07T16:00:00Z", cerrado_por: "u1", huella: "a".repeat(64) },
    ];
    datos.reporte = REPORTE_CERRADO;
    datos.verificacion = { ...VERIFICACION_LIBRE, estado: "CERRADO", items: [] };
    renderCierre("/consola/imile/cierre?cuenta=c1");
    await cierreListo();
    expect(screen.getByTestId("ubicacion")).toHaveTextContent("/consola/imile/cierre/2026-11");
    expect(screen.queryByRole("button", { name: "Cerrar mes" })).toBeNull();
  });

  it("sin periodos muestra el estado vacío con instrucción y no redirige", async () => {
    datos.periodos = [];
    renderCierre("/consola/imile/cierre");
    expect(
      await screen.findByText("Aún no hay periodos de liquidación. Se crean al importar entregas."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("ubicacion")).toHaveTextContent(/^\/consola\/imile\/cierre$/);
  });
});
