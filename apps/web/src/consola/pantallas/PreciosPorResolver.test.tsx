import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import PreciosPorResolver from "./PreciosPorResolver";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
  supabase: {},
}));

// Datos y montos ficticios.
const LISTA = "/api/v1/tarifas/por-resolver";
const CUENTAS = "/api/v1/cuentas";
const OPCIONES = "/api/v1/tarifas/asignacion/opciones";
const EFECTO = "/api/v1/tarifas/asignacion/efecto";
const ASIGNAR = "/api/v1/tarifas/asignacion";
const PESOS = "/api/v1/bodega/pesos";
const MOTIVO = "Acordado con la cuenta";

const ok = (data: unknown) => ({ data, response: new Response() });
const falla = (title: string, status: number) => ({
  data: undefined,
  error: { title },
  response: new Response(null, { status }),
});

function fila(n: number, extra: Record<string, unknown> = {}) {
  return {
    envio_id: `e${n}`,
    guia_lucg: `LUCG-000${n}`,
    cuenta_id: "c1",
    cuenta: "Tienda Uno",
    municipio: "Turbo",
    zona: null,
    aceptado_el: "2027-01-05",
    provisional: false,
    peso_kg: null,
    bultos: 1,
    total: null,
    aviso: "SIN_TARIFA",
    motivo: "ANTERIOR_A_LA_TARIFA",
    acciones_permitidas: ["ASIGNAR"],
    ...extra,
  };
}
const sinPeso = (n: number, extra: Record<string, unknown> = {}) =>
  fila(n, { aviso: "SIN_PESO", motivo: "SIN_PESO", total: 8000, acciones_permitidas: ["CORREGIR_PESO"], ...extra });

let items: ReturnType<typeof fila>[];
let total: number | null;
let asignables: number;
let respuestaLista: (() => unknown) | null;
let respuestasAsignar: unknown[];

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  items = [fila(1)];
  total = null;
  asignables = 1;
  respuestaLista = null;
  respuestasAsignar = [ok({ envios: 1, total: 8000 })];
  GET.mockImplementation(async (ruta: string, opciones?: { params?: { query?: { posicion?: number } } }) => {
    if (ruta === CUENTAS) {
      return ok([
        { id: "c1", nombre: "Tienda Uno" },
        { id: "c2", nombre: "Tienda Dos" },
      ]);
    }
    if (ruta === OPCIONES) {
      return ok([{ id: "t1", general: false, vigente_desde: "2027-01-01", vigente_hasta: null, base: 8000 }]);
    }
    if (respuestaLista) return respuestaLista();
    const posicion = opciones?.params?.query?.posicion ?? 0;
    return ok({ total: total ?? items.length, asignables, posicion, limite: 50, items });
  });
  POST.mockImplementation(async (ruta: string) => {
    if (ruta === EFECTO) return ok({ envios: 1, total: 8000, huella: "h1" });
    if (ruta === PESOS) return ok({ envio_id: "e1", peso_kg: "7.2", precio: { anterior: 8000, nuevo: 9500, en_lista_confirmada: false } });
    return respuestasAsignar.length > 1 ? respuestasAsignar.shift() : respuestasAsignar[0];
  });
});

afterEach(() => act(() => onlineManager.setOnline(true)));

function Url() {
  const { search } = useLocation();
  return <p data-testid="url">{search}</p>;
}

function abrir(consulta = "?cuenta=c9") {
  return renderConConsulta(
    <Routes>
      <Route
        path="/consola/reportes/precios"
        element={
          <>
            <PreciosPorResolver />
            <Url />
          </>
        }
      />
    </Routes>,
    { ruta: `/consola/reportes/precios${consulta}` },
  );
}

const NOMBRE = "Precios por resolver";
const tabla = () => within(screen.getByRole("table", { name: NOMBRE }));
const cargada = () => screen.findByRole("table", { name: NOMBRE });
const lecturas = () => GET.mock.calls.filter((c) => c[0] === LISTA);
const filtrosPedidos = () => lecturas().at(-1)![1].params.query;
const url = () => new URLSearchParams(screen.getByTestId("url").textContent ?? "");
const filas = () => tabla().getAllByRole("row").slice(1);
const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);
const botonLote = () => screen.queryByRole("button", { name: /^Asignar tarifa a los / });
const dialogo = () => within(screen.getByRole("dialog"));
async function elegir(selector: string, opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: selector }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}
async function asignarEnDialogo() {
  await waitFor(() => expect(dialogo().getByText("Precio: $ 8.000")).toBeInTheDocument());
  await userEvent.type(dialogo().getByRole("textbox", { name: "Motivo" }), MOTIVO);
  await userEvent.click(dialogo().getByRole("button", { name: "Asignar tarifa" }));
}

describe("Precios por resolver: lista (D-11, D-12)", () => {
  it("cada fila dice guía, cuenta, destino, aceptación, peso, precio, aviso, motivo y acción", async () => {
    abrir();
    await cargada();
    expect(screen.getByRole("heading", { level: 1, name: NOMBRE })).toBeInTheDocument();
    expect(
      screen.getByText("Envíos sin tarifa o sin peso. Se operan igual; resuélvelos antes de confirmar los facturables."),
    ).toBeInTheDocument();
    expect(tabla().getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Guía",
      "Cuenta",
      "Destino",
      "Aceptado el",
      "Peso",
      "Precio",
      "Aviso",
      "Acciones",
    ]);
    expect(within(filas()[0]!).getAllByRole("cell").map((c) => c.textContent)).toEqual([
      "LUCG-0001",
      "Tienda Uno",
      "Turbo",
      "5 ene 2027",
      "—",
      "—",
      "Sin tarifaAceptado antes de la primera tarifa",
      "Asignar tarifa",
    ]);
    expect(tabla().getByRole("link", { name: "LUCG-0001" })).toHaveAttribute("href", "/consola/envios/e1?cuenta=c9");
    expect(filtrosPedidos()).toEqual({ posicion: 0, limite: 50 });
  });

  it("los cinco motivos salen con su texto y con su acción o su enlace", async () => {
    items = [
      fila(1),
      fila(2, { motivo: "CUENTA_SIN_TARIFA", acciones_permitidas: [] }),
      fila(3, { motivo: "SIN_TARIFA_GENERAL", acciones_permitidas: [] }),
      fila(4, { motivo: "SIN_DESTINO", municipio: null }),
      sinPeso(5),
    ];
    abrir();
    await cargada();
    const [anterior, deCuenta, general, sinDestino, peso] = filas().map((f) => within(f));

    expect(anterior!.getByText("Aceptado antes de la primera tarifa")).toBeInTheDocument();
    expect(anterior!.getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" })).toHaveTextContent(
      "Asignar tarifa",
    );

    expect(deCuenta!.getByText("La cuenta no tiene tarifa")).toBeInTheDocument();
    expect(deCuenta!.getByRole("link", { name: "Ver tarifas de la cuenta: Tienda Uno" })).toHaveAttribute(
      "href",
      "/consola/cuentas/c1?cuenta=c9&pestana=tarifas",
    );
    expect(deCuenta!.queryByRole("button")).not.toBeInTheDocument();

    expect(general!.getByText("No hay tarifa general")).toBeInTheDocument();
    expect(general!.getByRole("link", { name: "Ver tarifa general" })).toHaveAttribute(
      "href",
      "/consola/tarifas/general?cuenta=c9",
    );
    expect(general!.queryByRole("button")).not.toBeInTheDocument();

    // D-22: sin municipio se asigna y además se llega al envío.
    expect(sinDestino!.getByText("El envío no tiene municipio")).toBeInTheDocument();
    expect(sinDestino!.getByRole("button", { name: "Asignar tarifa a la guía LUCG-0004" })).toBeInTheDocument();
    expect(sinDestino!.getByRole("link", { name: "LUCG-0004" })).toHaveAttribute("href", "/consola/envios/e4?cuenta=c9");

    expect(peso!.getByText("Sin peso")).toBeInTheDocument();
    expect(peso!.getByText("Cobrado con el precio base")).toBeInTheDocument();
    expect(peso!.getByText("$ 8.000")).toBeInTheDocument();
    expect(peso!.getByRole("button", { name: "Corregir peso de la guía LUCG-0005" })).toHaveTextContent("Corregir peso");
  });

  it("no ofrece lo que la API no permite", async () => {
    items = [fila(1, { acciones_permitidas: [] }), sinPeso(2, { acciones_permitidas: [] })];
    abrir();
    await cargada();
    expect(tabla().queryByRole("button")).not.toBeInTheDocument();
  });

  it("el destino nombra la zona si la API la manda y un nombre largo de cuenta pasa a otra línea", async () => {
    const largo = "Comercializadora de Productos Agrícolas del Golfo de Urabá y Compañía Limitada";
    items = [fila(1, { zona: "Currulao", cuenta: largo }), fila(2, { municipio: null })];
    abrir();
    await cargada();
    expect(within(filas()[0]!).getByText("Turbo · Currulao")).toBeInTheDocument();
    // jsdom no mide anchos: se comprueba que el texto puede partirse.
    expect(within(filas()[0]!).getByText(largo)).toHaveClass("wrap-anywhere");
    expect(within(filas()[1]!).getAllByRole("cell")[2]).toHaveTextContent("—");
  });

  it("una fecha provisional se dice en la fila y en el diálogo (D-21)", async () => {
    items = [fila(1, { provisional: true })];
    abrir();
    await cargada();
    expect(within(filas()[0]!).getByText("Provisional: falta la llegada")).toBeInTheDocument();
    await userEvent.click(tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    expect(
      dialogo().getByText("Guía LUCG-0001, aceptada el 5 ene 2027, provisional: falta la llegada."),
    ).toBeInTheDocument();
  });

  it("pagina en la URL", async () => {
    total = 120;
    abrir();
    await cargada();
    await userEvent.click(screen.getByRole("button", { name: /Siguiente/ }));
    await waitFor(() => expect(filtrosPedidos()).toMatchObject({ posicion: 50 }));
    expect(url().get("posicion")).toBe("50");
  });
});

describe("Precios por resolver: filtros en la URL", () => {
  it("abre con los filtros de los enlaces de Facturables y de las tarifas, sin perder la cuenta del encabezado", async () => {
    abrir("?cuenta=c9&cuenta_id=c1&aviso=SIN_PESO");
    await cargada();
    expect(filtrosPedidos()).toEqual({ cuenta_id: "c1", aviso: "SIN_PESO", posicion: 0, limite: 50 });
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Cuenta" })).toHaveTextContent("Tienda Uno"));
    expect(screen.getByRole("combobox", { name: "Aviso" })).toHaveTextContent("Sin peso");
  });

  it("un aviso desconocido no llega a la API", async () => {
    abrir("?aviso=OTRO");
    await cargada();
    expect(filtrosPedidos()).toEqual({ posicion: 0, limite: 50 });
    expect(screen.getByRole("combobox", { name: "Aviso" })).toHaveTextContent("Todos");
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeDisabled();
  });

  it("cambiar un filtro vuelve a la primera página y «Limpiar filtros» conserva la cuenta del encabezado", async () => {
    abrir("?cuenta=c9&posicion=50");
    await cargada();
    await elegir("Aviso", "Sin tarifa");
    await waitFor(() => expect(filtrosPedidos()).toEqual({ aviso: "SIN_TARIFA", posicion: 0, limite: 50 }));
    await elegir("Cuenta", "Tienda Dos");
    await waitFor(() => expect(filtrosPedidos()).toMatchObject({ cuenta_id: "c2", aviso: "SIN_TARIFA" }));
    await cargada();
    await userEvent.click(screen.getByRole("button", { name: "Limpiar filtros" }));
    await waitFor(() => expect(url().toString()).toBe("cuenta=c9"));
  });

  it("una cuenta escrita a mano que no está en la lista no deja el selector en blanco", async () => {
    abrir("?cuenta_id=zzz");
    await cargada();
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Cuenta" })).toHaveTextContent("Cuenta desconocida"),
    );
  });
});

describe("Precios por resolver: estados", () => {
  it("cargando: esqueleto y sin acciones", () => {
    respuestaLista = () => new Promise(() => {});
    abrir("?cuenta_id=c1&aviso=SIN_TARIFA");
    expect(screen.getByRole("status")).toHaveTextContent("Cargando…");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    expect(botonLote()).not.toBeInTheDocument();
  });

  it("vacío sin filtros", async () => {
    items = [];
    abrir();
    expect(await screen.findByText("No hay precios por resolver")).toBeInTheDocument();
    expect(screen.getByText("Aquí salen los envíos sin tarifa o sin peso.")).toBeInTheDocument();
  });

  it("vacío con filtros ofrece limpiarlos", async () => {
    items = [];
    abrir("?cuenta_id=c1");
    expect(await screen.findByText("Ningún envío coincide")).toBeInTheDocument();
    expect(screen.getByText("Cambia o limpia los filtros.")).toBeInTheDocument();
    await userEvent.click(screen.getAllByRole("button", { name: "Limpiar filtros" }).at(-1)!);
    expect(await screen.findByText("No hay precios por resolver")).toBeInTheDocument();
  });

  it("un fallo de carga ofrece «Reintentar»", async () => {
    respuestaLista = () => falla("ERROR", 500);
    abrir();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "No pudimos cargar los precios por resolver. Revisa la conexión y toca «Reintentar».",
    );
    respuestaLista = null;
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await cargada()).toBeInTheDocument();
  });

  it("un 403 dice que no hay permiso", async () => {
    respuestaLista = () => falla("NO_AUTORIZADO", 403);
    abrir();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión conserva los datos y deshabilita las acciones", async () => {
    asignables = 2;
    items = [fila(1), fila(2)];
    abrir("?cuenta_id=c1&aviso=SIN_TARIFA");
    await cargada();
    act(() => onlineManager.setOnline(false));
    expect(botonLote()).toBeDisabled();
    expect(tabla().getAllByRole("button", { name: /^Asignar tarifa a la guía / })[0]).toBeDisabled();
    expect(screen.getByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
  });
});

describe("Precios por resolver: asignar y corregir (D-11, D-12, D-22)", () => {
  it.each([
    ["sin cuenta", "?aviso=SIN_TARIFA", 2],
    ["sin aviso", "?cuenta_id=c1", 2],
    ["con «Sin peso»", "?cuenta_id=c1&aviso=SIN_PESO", 2],
    ["con uno solo que la admita", "?cuenta_id=c1&aviso=SIN_TARIFA", 1],
  ])("no ofrece asignar a todos %s", async (_caso, consulta, n) => {
    asignables = n;
    items = [fila(1), fila(2)];
    abrir(consulta);
    await cargada();
    expect(botonLote()).not.toBeInTheDocument();
  });

  it("no ofrece asignar a todos a quien la API no le deja asignar", async () => {
    asignables = 2;
    items = [fila(1, { acciones_permitidas: [] }), fila(2, { acciones_permitidas: [] })];
    abrir("?cuenta_id=c1&aviso=SIN_TARIFA");
    await cargada();
    expect(botonLote()).not.toBeInTheDocument();
  });

  it("mientras llega el filtro nuevo no ofrece el lote con las cifras del anterior", async () => {
    asignables = 2;
    items = [fila(1), fila(2)];
    abrir("?cuenta_id=c1");
    await cargada();
    respuestaLista = () => new Promise(() => {});
    await elegir("Aviso", "Sin tarifa");
    await waitFor(() => expect(filtrosPedidos()).toMatchObject({ aviso: "SIN_TARIFA" }));
    expect(botonLote()).not.toBeInTheDocument();
  });

  it("con 600 sin tarifa pagina y los asigna con una sola petición de la cuenta", async () => {
    total = 600;
    asignables = 600;
    items = Array.from({ length: 50 }, (_, i) => fila(i + 1));
    POST.mockImplementation(async (ruta: string) =>
      ruta === EFECTO ? ok({ envios: 600, total: 4800000, huella: "h6" }) : ok({ envios: 600, total: 4800000 }),
    );
    abrir("?cuenta_id=c1&aviso=SIN_TARIFA");
    await cargada();
    expect(filas()).toHaveLength(50);
    expect(screen.getByRole("button", { name: /Siguiente/ })).toBeEnabled();
    await userEvent.click(screen.getByRole("button", { name: "Asignar tarifa a los 600" }));
    await waitFor(() => expect(dialogo().getByText("Total de los 600 envíos: $ 4.800.000")).toBeInTheDocument());
    await userEvent.type(dialogo().getByRole("textbox", { name: "Motivo" }), MOTIVO);
    await userEvent.click(dialogo().getByRole("button", { name: "Asignar tarifa" }));
    expect(await screen.findByText("Tarifa asignada a 600 envíos.")).toBeInTheDocument();
    expect(llamadas(ASIGNAR)).toHaveLength(1);
    expect(llamadas(ASIGNAR)[0].body).toMatchObject({ alcance: { cuenta_id: "c1", aviso: "SIN_TARIFA" } });
  });

  it("el diálogo del lote muestra los envíos del efecto, no los asignables de la lista", async () => {
    asignables = 3;
    items = [fila(1), fila(2), fila(3, { motivo: "SIN_DESTINO" })];
    POST.mockImplementation(async () => ok({ envios: 2, total: 16000, huella: "h2" }));
    abrir("?cuenta_id=c1&aviso=SIN_TARIFA");
    await cargada();
    await userEvent.click(screen.getByRole("button", { name: "Asignar tarifa a los 3" }));
    await waitFor(() =>
      expect(
        dialogo().getByText("Se asigna la misma tarifa a 2 envíos sin tarifa de Tienda Uno."),
      ).toBeInTheDocument(),
    );
    expect(llamadas(EFECTO)[0].body).toEqual({ alcance: { cuenta_id: "c1", aviso: "SIN_TARIFA" }, tarifa_id: "t1" });
  });

  it("asigna a uno, avisa con el foco y recarga la lista", async () => {
    items = [fila(1, { motivo: "SIN_DESTINO", municipio: null })];
    abrir();
    await cargada();
    await userEvent.click(tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    expect(dialogo().getByText("Guía LUCG-0001, aceptada el 5 ene 2027.")).toBeInTheDocument();
    expect(dialogo().getByText("A un envío sin municipio se le aplica el precio de todos los destinos.")).toBeInTheDocument();
    const antes = lecturas().length;
    items = [];
    await asignarEnDialogo();
    const aviso = await screen.findByText("Tarifa asignada a 1 envío.");
    await waitFor(() => expect(aviso.closest("[tabindex='-1']")).toHaveFocus());
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(llamadas(EFECTO)[0].body).toEqual({ alcance: { envio_id: "e1" }, tarifa_id: "t1" });
    expect(lecturas().length).toBeGreaterThan(antes);
    expect(await screen.findByText("No hay precios por resolver")).toBeInTheDocument();
  });

  it("no se envía dos veces y un fallo conserva tarifa y motivo", async () => {
    let responder!: (valor: unknown) => void;
    respuestasAsignar = [new Promise((r) => (responder = r))];
    abrir();
    await cargada();
    await userEvent.click(tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    await asignarEnDialogo();
    await userEvent.click(dialogo().getByRole("button", { name: "Asignar tarifa" }));
    expect(dialogo().getByRole("button", { name: "Asignar tarifa" })).toBeDisabled();
    expect(llamadas(ASIGNAR)).toHaveLength(1);
    await act(async () => responder(falla("ERROR", 500)));
    expect(await dialogo().findByRole("alert")).toHaveTextContent("No pudimos asignar la tarifa.");
    expect(dialogo().getByRole("textbox", { name: "Motivo" })).toHaveValue(MOTIVO);
    expect(dialogo().getByRole("combobox", { name: "Tarifa" })).toHaveTextContent("Desde el 1 ene 2027");
  });

  it("corrige el peso desde la lista, avisa con el foco y recarga", async () => {
    items = [sinPeso(1)];
    abrir();
    await cargada();
    await userEvent.click(tabla().getByRole("button", { name: "Corregir peso de la guía LUCG-0001" }));
    expect(dialogo().getByText("Guía LUCG-0001")).toBeInTheDocument();
    expect(dialogo().getByText("Sin peso registrado.")).toBeInTheDocument();
    await userEvent.type(dialogo().getByRole("textbox", { name: "Peso total (kg)" }), "7,2");
    items = [];
    await userEvent.click(dialogo().getByRole("button", { name: "Guardar peso" }));
    const aviso = await screen.findByText("Peso guardado: 7,2 kg. Precio: $ 8.000 → $ 9.500.");
    await waitFor(() => expect(aviso.closest("[tabindex='-1']")).toHaveFocus());
    expect(llamadas(PESOS)[0].body).toEqual({ envio_id: "e1", peso: "7,2" });
    expect(await screen.findByText("No hay precios por resolver")).toBeInTheDocument();
  });

  it("con varios bultos, corregir el peso recuerda pesarlos juntos", async () => {
    items = [sinPeso(1, { bultos: 3 })];
    abrir();
    await cargada();
    await userEvent.click(tabla().getByRole("button", { name: "Corregir peso de la guía LUCG-0001" }));
    expect(dialogo().getByText("Pesa los 3 bultos juntos o suma sus pesos.")).toBeInTheDocument();
  });

  it.each(["ENVIO_CON_PRECIO", "ENVIO_NO_ASIGNABLE"])("si otra persona ya lo resolvió (%s), recarga la lista", async (codigo) => {
    abrir();
    await cargada();
    POST.mockImplementation(async () => falla(codigo, 409));
    items = [];
    await userEvent.click(tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    expect(await dialogo().findByRole("alert")).toBeInTheDocument();
    await userEvent.click(dialogo().getByRole("button", { name: "Cancelar" }));
    expect(await screen.findByText("No hay precios por resolver")).toBeInTheDocument();
  });

  it("al cancelar, el foco vuelve a su botón", async () => {
    abrir();
    await cargada();
    const boton = tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" });
    await userEvent.click(boton);
    await userEvent.click(dialogo().getByRole("button", { name: "Cancelar" }));
    await waitFor(() => expect(boton).toHaveFocus());
  });

  it("si al asignar se vacía la página, vuelve a la anterior", async () => {
    total = 51;
    abrir("?posicion=50");
    await cargada();
    await userEvent.click(tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    respuestaLista = () => {
      const { posicion } = filtrosPedidos();
      return ok({ total: 50, asignables: 1, posicion, limite: 50, items: posicion === 50 ? [] : [fila(2)] });
    };
    await asignarEnDialogo();
    await waitFor(() => expect(filtrosPedidos()).toMatchObject({ posicion: 0 }));
    expect(url().get("posicion")).toBeNull();
    expect(await screen.findByText("Tarifa asignada a 1 envío.")).toBeInTheDocument();
  });

  it("al cambiar de cuenta no hereda el aviso", async () => {
    abrir("?cuenta_id=c1");
    await cargada();
    await userEvent.click(tabla().getByRole("button", { name: "Asignar tarifa a la guía LUCG-0001" }));
    await asignarEnDialogo();
    await screen.findByText("Tarifa asignada a 1 envío.");
    await elegir("Cuenta", "Tienda Dos");
    await waitFor(() => expect(screen.queryByText("Tarifa asignada a 1 envío.")).not.toBeInTheDocument());
  });
});
