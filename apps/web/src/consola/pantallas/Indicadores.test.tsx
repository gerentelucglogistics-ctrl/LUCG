import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { SIN_DESCARGA } from "../lib/textos";
import { COMO_SE_CALCULA, NOTA_INDICADORES, TEXTOS_INDICADORES as T } from "../lib/textosIndicadores";
import Indicadores from "./Indicadores";

const GET = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a) }, supabase: {} }));
const descargar = vi.fn();
vi.mock("../lib/descargar", () => ({ descargar: (...a: unknown[]) => descargar(...a) }));

const RUTA = "/api/v1/operacion/indicadores";
const EXCEL = "/api/v1/operacion/indicadores/excel";

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number, resto: Record<string, unknown> = {}) => ({
  data: undefined,
  error: { title, ...resto },
  response: new Response(null, { status }),
});

const razon = (numerador: number, divisor: number, porcentaje: string | null) => ({ numerador, divisor, porcentaje });

function fila(nombre: string, extra: Record<string, unknown> = {}) {
  return {
    nombre,
    recibidos: 50,
    envios_recibidos: 46,
    entrega_sobre_recibidos: razon(45, 50, "90.0"),
    cumplimiento: razon(40, 42, "95.2"),
    tasa_novedades: razon(0, 0, null),
    novedades_por_origen: { destinatario: 3, remitente: 1, lucg: 0, externo: 0, otro: 0 },
    intentos: 52,
    pendientes_cierre: 4,
    entregados: 57,
    entregas_sin_hoja: 12,
    ...extra,
  };
}

function reporte(extra: Record<string, unknown> = {}) {
  return {
    desde: "2026-11-30",
    hasta: "2026-12-06",
    cuenta_id: null,
    cuenta_nombre: null,
    calculado_en: "2026-12-08T03:00:00Z",
    maximo_dias: 31,
    no_derivables: 0,
    por_repartidor: [
      fila("Zulma Ríos"),
      fila("Ana Pérez", {
        envios_recibidos: 1,
        novedades_por_origen: { destinatario: 0, remitente: 0, lucg: 0, externo: 2, otro: 1 },
      }),
    ],
    por_municipio: [fila("Apartadó")],
    por_cuenta: [fila("Aliado Uno")],
    ...extra,
  };
}

let respuesta: () => unknown;

const pedidos = () => GET.mock.calls.filter((c) => c[0] === RUTA).map((c) => c[1].params.query);

beforeEach(() => {
  // 7 dic 2026, 22:00 en Bogotá (ya es 8 en UTC).
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(new Date("2026-12-08T03:00:00Z"));
  respuesta = () => ok(reporte());
  GET.mockReset();
  GET.mockImplementation((ruta: string) =>
    Promise.resolve(
      ruta === RUTA ? respuesta() : ruta === EXCEL ? ok(new Blob()) : ok([{ id: "c1", nombre: "Aliado Uno" }]),
    ),
  );
  descargar.mockReset();
  descargar.mockResolvedValue(undefined);
});

afterEach(() => {
  vi.useRealTimers();
  onlineManager.setOnline(true);
});

function Url() {
  return <span data-testid="url">{useLocation().search}</span>;
}

const montar = (query = "") =>
  renderConConsulta(
    <>
      <Indicadores />
      <Url />
    </>,
    { ruta: `/consola/operacion/indicadores${query}` },
  );

const tabla = () => screen.findByRole("table");
const url = () => screen.getByTestId("url").textContent;
const boton = () => screen.getByRole("button", { name: T.descargar });
const campo = (etiqueta: string) => screen.getByLabelText(etiqueta) as HTMLInputElement;
const nombres = (t: HTMLElement) =>
  within(t)
    .getAllByRole("row")
    .slice(1)
    .map((f) => f.querySelector("td")?.textContent);

describe("Indicadores: rango", () => {
  it("abre en los últimos siete días hasta ayer, en hora de Bogotá", async () => {
    montar();
    await tabla();
    expect(campo(T.filtroDesde).value).toBe("2026-11-30");
    expect(campo(T.filtroHasta).value).toBe("2026-12-06");
    expect(campo(T.filtroHasta).max).toBe("2026-12-07");
    expect(pedidos()).toEqual([{ desde: "2026-11-30", hasta: "2026-12-06", cuenta_id: undefined }]);
  });

  it("con «Desde» posterior a «Hasta», error en «Desde» y no consulta", async () => {
    montar("?desde=2026-12-05&hasta=2026-12-01");
    expect(screen.getByText(T.desdePosterior)).toBeInTheDocument();
    expect(campo(T.filtroDesde)).toHaveAttribute("aria-invalid", "true");
    expect(pedidos()).toEqual([]);
    expect(boton()).toBeDisabled();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("con «Hasta» futura, error en «Hasta» y no consulta", () => {
    montar("?desde=2026-12-01&hasta=2026-12-08");
    expect(screen.getByText(T.fechaFutura)).toBeInTheDocument();
    expect(campo(T.filtroHasta)).toHaveAttribute("aria-invalid", "true");
    expect(pedidos()).toEqual([]);
  });

  it("con el rango mayor al máximo de la respuesta, error en «Hasta» y no consulta", async () => {
    respuesta = () => ok(reporte({ maximo_dias: 10 }));
    montar();
    await tabla();
    fireEvent.change(campo(T.filtroDesde), { target: { value: "2026-11-26" } });
    expect(screen.getByText("Elige un rango de 10 días o menos.")).toBeInTheDocument();
    expect(campo(T.filtroHasta)).toHaveAttribute("aria-invalid", "true");
    expect(pedidos()).toHaveLength(1);
    // Justo en el máximo (10 días contando los dos extremos) sí consulta.
    fireEvent.change(campo(T.filtroDesde), { target: { value: "2026-11-27" } });
    await waitFor(() => expect(pedidos()).toHaveLength(2));
    expect(screen.queryByText(/Elige un rango/)).not.toBeInTheDocument();
  });

  it("antes de la primera respuesta, el 422 de la API va en el campo que diga", async () => {
    respuesta = () => falla("RANGO_MUY_LARGO", 422, { extra: { campo: "hasta", maximo: 31 } });
    montar("?desde=2026-10-01&hasta=2026-12-01");
    expect(await screen.findByText("Elige un rango de 31 días o menos.")).toBeInTheDocument();
    expect(campo(T.filtroHasta)).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByText(T.errorCarga)).not.toBeInTheDocument();
  });
});

describe("Indicadores: tablas", () => {
  it("tres pestañas en la URL que conservan los filtros, con las mismas columnas", async () => {
    montar("?desde=2026-12-01&hasta=2026-12-03&cuenta_id=c1");
    const encabezados = (t: HTMLElement) =>
      within(t)
        .getAllByRole("columnheader")
        .map((c) => c.textContent);
    const primera = encabezados(await tabla());
    expect(primera).toHaveLength(10);
    expect(primera[0]).toBe("Repartidor");
    expect(primera[1]).toBe("Recibidospor día de recepción");

    await userEvent.click(screen.getByRole("tab", { name: "Por municipio" }));
    expect(url()).toContain("tab=municipio");
    expect(url()).toContain("desde=2026-12-01&hasta=2026-12-03&cuenta_id=c1");
    expect(encabezados(await tabla())).toEqual(["Municipio", ...primera.slice(1)]);
    await userEvent.click(screen.getByRole("tab", { name: "Por cuenta" }));
    expect(nombres(await tabla())).toEqual(["Aliado Uno"]);
    expect(pedidos()).toEqual([{ desde: "2026-12-01", hasta: "2026-12-03", cuenta_id: "c1" }]);
  });

  it("respeta el orden de la API y los títulos no ordenan", async () => {
    montar();
    const t = await tabla();
    expect(nombres(t)).toEqual(["Zulma Ríos", "Ana Pérez"]);
    await userEvent.click(within(t).getByRole("columnheader", { name: "Repartidor" }));
    expect(nombres(t)).toEqual(["Zulma Ríos", "Ana Pérez"]);
    expect(within(t).queryByRole("button")).not.toBeInTheDocument();
    expect(within(t).queryByRole("link")).not.toBeInTheDocument();
  });

  it("porcentajes con sus dos números o «Sin datos», y bultos con sus envíos debajo", async () => {
    montar();
    const [, zulma, ana] = within(await tabla()).getAllByRole("row");
    expect(within(zulma!).getByText("45 de 50, 90 %")).toBeInTheDocument();
    expect(within(zulma!).getByText("40 de 42, 95,2 %")).toBeInTheDocument();
    expect(within(zulma!).getByText("Sin datos")).toBeInTheDocument();
    expect(within(zulma!).getByText("50")).toBeInTheDocument();
    expect(within(zulma!).getByText("46 envíos")).toBeInTheDocument();
    expect(within(ana!).getByText("1 envío")).toBeInTheDocument();
  });

  it("tres orígenes siempre; «Externo» y «Otro» solo si son mayores que 0", async () => {
    montar();
    const [, zulma, ana] = within(await tabla()).getAllByRole("row");
    for (const texto of ["Destinatario 3", "Remitente 1", "LUCG 0"]) {
      expect(within(zulma!).getByText(texto)).toBeInTheDocument();
    }
    expect(within(zulma!).queryByText(/Externo|Otro/)).not.toBeInTheDocument();
    for (const texto of ["Destinatario 0", "Externo 2", "Otro 1"]) {
      expect(within(ana!).getByText(texto)).toBeInTheDocument();
    }
  });

  it("sin filas muestra el vacío y no deja descargar", async () => {
    respuesta = () => ok(reporte({ por_repartidor: [], por_municipio: [], por_cuenta: [] }));
    montar();
    expect(await screen.findByText(T.vacioTitulo)).toBeInTheDocument();
    expect(boton()).toBeDisabled();
  });

  it("un fallo de carga deja reintentar y un 403 muestra «Sin permiso»", async () => {
    respuesta = () => falla("ERROR", 500);
    const { unmount } = montar();
    expect(await screen.findByText(T.errorCarga)).toBeInTheDocument();
    respuesta = () => ok(reporte());
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    await tabla();
    unmount();
    respuesta = () => falla("SIN_PERMISO", 403);
    montar();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });
});

describe("Indicadores: avisos y fórmulas", () => {
  it("las diez fórmulas, el aviso de los últimos días y la nota están sin abrir nada", async () => {
    montar();
    await tabla();
    expect(COMO_SE_CALCULA).toHaveLength(10);
    for (const [, texto] of COMO_SE_CALCULA) expect(screen.getByText(texto)).toBeVisible();
    expect(screen.getByRole("heading", { level: 2, name: T.tituloComoSeCalcula })).toBeInTheDocument();
    expect(screen.getByText(T.avisoUltimosDias)).toBeInTheDocument();
    expect(screen.getByText(NOTA_INDICADORES)).toBeInTheDocument();
    expect(screen.queryByText(/no se pud/)).not.toBeInTheDocument();
  });

  it("con `no_derivables` mayor que 0 avisa cuántos, y la nota sigue aunque no haya filas", async () => {
    respuesta = () => ok(reporte({ no_derivables: 2, por_repartidor: [], por_municipio: [], por_cuenta: [] }));
    montar();
    expect(await screen.findByText(/Hay 2 envíos que no se pudieron leer/)).toBeInTheDocument();
    expect(screen.getByText(NOTA_INDICADORES)).toBeInTheDocument();
  });
});

describe("Indicadores: Excel", () => {
  it("descarga con los filtros de la pantalla", async () => {
    montar("?desde=2026-12-01&hasta=2026-12-03&cuenta_id=c1&tab=cuenta");
    await tabla();
    await userEvent.click(boton());
    expect(GET).toHaveBeenCalledWith(EXCEL, {
      params: { query: { desde: "2026-12-01", hasta: "2026-12-03", cuenta_id: "c1" } },
      parseAs: "blob",
    });
    expect(descargar).toHaveBeenCalledWith(expect.anything(), "indicadores-2026-12-01-a-2026-12-03.xlsx");
  });

  it("el fallo muestra su texto y sin conexión queda deshabilitado", async () => {
    descargar.mockRejectedValue(new Error("red"));
    montar();
    await tabla();
    await userEvent.click(boton());
    expect(await screen.findByText(T.falloDescarga)).toBeInTheDocument();

    act(() => onlineManager.setOnline(false));
    expect(boton()).toBeDisabled();
    expect(screen.getByText(SIN_DESCARGA)).toBeInTheDocument();
  });
});
