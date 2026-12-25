import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import { Devoluciones } from "./Devoluciones";

// Se prueba dentro de `Devoluciones`, que es quien guarda la lista (`Pestanas` desmonta la pestaña inactiva).

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({ api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) } }));

const senal = vi.fn();
vi.mock("../lib/senal", () => ({ senalLectura: (bien: boolean) => senal(bien) }));

let leerConCamara: (codigo: string) => void;
vi.mock("../lib/Camara", () => ({
  Camara: ({ alLeer }: { alLeer: (codigo: string) => void }) => {
    leerConCamara = alLeer;
    return <p>cámara abierta</p>;
  },
}));

const PERMISOS = ["devoluciones.ver", "devoluciones.decidir", "devoluciones.armar"];
const CONSULTA = "/api/v1/devoluciones/consulta";
const MARCAS = "/api/v1/devoluciones/marcas";
const MOTIVOS = [
  { valor: "CATALOGO:DANADO", codigo: "DANADO", nombre: "Bulto dañado", exige_observacion: false },
  { valor: "CATALOGO:OTRO", codigo: "OTRO", nombre: "Otro motivo", exige_observacion: true },
];

/** Lo que la API diría de cada código; uno que no esté aquí se puede devolver y trae motivo derivado. */
let situaciones: Record<string, Record<string, unknown>>;
let consulta: (codigos: string[]) => unknown;
let marcado: (envios: string[]) => unknown;

const sePuede = (codigo: string) => ({
  codigo,
  resultado: "SE_PUEDE",
  envio_id: `e-${codigo}`,
  guia: `LUCG-${codigo}`,
  cuenta: "IMILE",
  bultos: 2,
  motivo: "Rechazado",
});
const respuesta = (data: unknown) => ({ data, response: new Response() });
const consultar = (codigos: string[]) => respuesta({ resultados: codigos.map((c) => ({ ...sePuede(c), ...situaciones[c] })) });
const marcarTodos = (envios: string[]) =>
  respuesta({ marcados: envios.length, envios: envios.map((envio_id) => ({ envio_id, resultado: "MARCADO" })) });
const sinRed = () => Promise.reject(new TypeError("Failed to fetch"));
const rechazo = (status: number, error: unknown) => ({ data: undefined, error, response: new Response(null, { status }) });

const llamadas = (ruta: string) => POST.mock.calls.filter((c) => c[0] === ruta);
const cuerpos = (ruta: string) => llamadas(ruta).map((c) => c[1].body);
const claves = () => llamadas(MARCAS).map((c) => c[1].params.header["Idempotency-Key"]);

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  senal.mockReset();
  situaciones = {};
  consulta = consultar;
  marcado = marcarTodos;
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos: PERMISOS } };
    if (ruta === "/api/v1/devoluciones/motivos") return { data: MOTIVOS };
    if (ruta === "/api/v1/devoluciones/cuentas") return { data: [] };
    return { data: { items: [], total: 0, posicion: 0, limite: 50 } };
  });
  POST.mockImplementation(async (ruta: string, opciones: { body: { codigos: string[]; envios: string[] } }) =>
    ruta === CONSULTA ? consulta(opciones.body.codigos) : marcado(opciones.body.envios),
  );
});
afterEach(() => act(() => onlineManager.setOnline(true)));

const campo = () => screen.getByRole("textbox", { name: "Guía o código del bulto" });
const tabla = () => screen.getByRole("table", { name: "Lista por marcar" });
/** Los códigos de la lista, en el orden en que se ven. */
const codigos = () =>
  within(tabla())
    .getAllByRole("row")
    .slice(1)
    .map((f) => within(f).getAllByRole("cell")[0]!.textContent);
const fila = (codigo: string) => within(tabla()).getByRole("cell", { name: codigo }).closest("tr")!;
const marcar = () => screen.getByRole("button", { name: "Marcar para devolver" });

async function abrir() {
  renderConConsulta(<Devoluciones />, { ruta: "/consola/bodega/devoluciones?tab=marcar" });
  await screen.findByRole("textbox", { name: "Guía o código del bulto" });
}

async function leer(codigo: string) {
  await userEvent.type(campo(), `${codigo}{Enter}`);
}

async function pegar(texto: string) {
  await userEvent.click(screen.getByRole("button", { name: "Pegar lista" }));
  const dialogo = await screen.findByRole("dialog");
  await userEvent.click(within(dialogo).getByLabelText("Guías"));
  await userEvent.paste(texto);
  await userEvent.click(within(dialogo).getByRole("button", { name: "Agregar a la lista" }));
}

async function confirmar() {
  await userEvent.click(marcar());
  const dialogo = await screen.findByRole("alertdialog");
  await userEvent.click(within(dialogo).getByRole("button", { name: "Marcar para devolver" }));
}

async function elegir(etiqueta: string, opcion: string) {
  await userEvent.click(screen.getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

describe("Marcar envíos: leer y pegar (D-05)", () => {
  it("empieza vacía, con el foco en el campo, el aviso fijo y sin «Abrir lote»", async () => {
    await abrir();
    expect(screen.getByText("Aún no hay envíos en la lista")).toBeInTheDocument();
    expect(screen.getByText("Escanea la primera guía o pega una lista.")).toBeInTheDocument();
    expect(screen.getByText("La lista no se guarda hasta que la marques.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Abrir lote" })).not.toBeInTheDocument();
    expect(campo()).toHaveFocus();
    expect(marcar()).toBeDisabled();
  });

  it("cada lectura se consulta, va arriba y el foco vuelve al campo", async () => {
    await abrir();
    await leer("A");
    await leer(" B ");
    await waitFor(() => expect(codigos()).toEqual(["B", "A"]));
    expect(cuerpos(CONSULTA)).toEqual([{ codigos: ["A"] }, { codigos: ["B"] }]);
    expect(campo()).toHaveValue("");
    expect(campo()).toHaveFocus();
    await userEvent.type(campo(), "C");
    await userEvent.click(screen.getByRole("button", { name: "Agregar" }));
    expect(campo()).toHaveFocus();
    expect(within(tabla()).getAllByRole("columnheader").map((c) => c.textContent)).toEqual([
      "Código leído", "Guía", "Cuenta", "Bultos", "Motivo", "Resultado", "",
    ]);
  });

  it("leer un código repetido no lo duplica: sube y se consulta otra vez", async () => {
    await abrir();
    await leer("A");
    await leer("B");
    await leer("A");
    await waitFor(() => expect(codigos()).toEqual(["A", "B"]));
  });

  it("pegar «A, B;C\\tA\\nD» agrega cuatro códigos sin repetir, los consulta y devuelve el foco", async () => {
    await abrir();
    await pegar("A, B;C\tA\nD");
    await waitFor(() => expect(codigos()).toEqual(["A", "B", "C", "D"]));
    expect(cuerpos(CONSULTA)).toEqual([{ codigos: ["A", "B", "C", "D"] }]);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    await waitFor(() => expect(campo()).toHaveFocus());
  });

  it("el tope de la API se muestra dentro del diálogo y no se agrega nada", async () => {
    consulta = () => rechazo(422, { detail: [{ loc: ["body", "codigos"], msg: "Debe tener como máximo 200 elementos." }] });
    await abrir();
    await pegar("A\nB");
    const dialogo = screen.getByRole("dialog");
    expect(await within(dialogo).findByText("Debe tener como máximo 200 elementos.")).toBeInTheDocument();
    expect(within(dialogo).getByLabelText("Guías")).toHaveValue("A\nB");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Volver" }));
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
    await waitFor(() => expect(campo()).toHaveFocus());
  });

  it("la cámara agrega lo que lee, y la señal dice si se puede", async () => {
    situaciones = { B: { resultado: "NO_ENCONTRADO", envio_id: null } };
    await abrir();
    await userEvent.click(screen.getByRole("button", { name: "Usar cámara" }));
    expect(screen.getByText("cámara abierta")).toBeInTheDocument();
    act(() => leerConCamara("A"));
    await waitFor(() => expect(senal).toHaveBeenLastCalledWith(true));
    act(() => leerConCamara("B"));
    await waitFor(() => expect(senal).toHaveBeenLastCalledWith(false));
    expect(codigos()).toEqual(["B", "A"]);
    await userEvent.click(screen.getByRole("button", { name: "Pegar lista" }));
    act(() => leerConCamara("C"));
    expect(cuerpos(CONSULTA)).toHaveLength(2);
  });

  it("cada resultado muestra su texto y el resumen dice cuántos se pueden y cuántos no", async () => {
    situaciones = {
      B: { resultado: "YA_POR_DEVOLVER" },
      C: { resultado: "EN_DEVOLUCION", lote_numero: 4 },
      D: { resultado: "NO_DEVOLVIBLE", estado_nombre: "Entregado" },
      E: { resultado: "AMBIGUO", envio_id: null, guia: null },
      F: { resultado: "NO_ENCONTRADO", envio_id: null, guia: null },
      G: { envio_id: "e-A" },
    };
    await abrir();
    await pegar("A B".replace(" ", "\n") + "\nC\nD\nE\nF\nG");
    await waitFor(() => expect(codigos()).toHaveLength(7));
    const textos = {
      A: "Se puede devolver",
      B: "Ya está por devolver",
      C: "Ya está en el lote N.º 4",
      D: "No se puede devolver: Entregado",
      E: "Coincide con varios envíos: usa la guía LUCG",
      F: "No encontramos un envío con ese código",
    };
    for (const [codigo, texto] of Object.entries(textos)) {
      expect(within(fila(codigo)).getByText(texto)).toBeInTheDocument();
    }
    // A y G son dos códigos del mismo envío: cuenta una vez.
    expect(screen.getByText("1 envío se puede devolver · 5 no")).toBeInTheDocument();
  });

  it("«Quitar» saca la fila y devuelve el foco al campo", async () => {
    await abrir();
    await leer("A");
    await userEvent.click(await within(await screen.findByRole("table")).findByRole("button", { name: "Quitar A" }));
    expect(screen.getByText("Aún no hay envíos en la lista")).toBeInTheDocument();
    expect(campo()).toHaveFocus();
  });

  it("sin red al consultar: fila «Sin consultar» con «Reintentar»", async () => {
    consulta = sinRed;
    await abrir();
    await leer("A");
    expect(await within(await screen.findByRole("table")).findByText("Sin consultar")).toBeInTheDocument();
    expect(senal).toHaveBeenLastCalledWith(false);
    expect(marcar()).toBeDisabled();
    consulta = consultar;
    await userEvent.click(within(tabla()).getByRole("button", { name: "Reintentar A" }));
    expect(await within(tabla()).findByText("Se puede devolver")).toBeInTheDocument();
  });

  it("sin red al pegar: las filas quedan sin consultar y un «Reintentar» consulta todas", async () => {
    consulta = sinRed;
    await abrir();
    await pegar("A\nB");
    await waitFor(() => expect(within(tabla()).getAllByText("Sin consultar")).toHaveLength(2));
    consulta = consultar;
    await userEvent.click(within(tabla()).getByRole("button", { name: "Reintentar B" }));
    await waitFor(() => expect(within(tabla()).getAllByText("Se puede devolver")).toHaveLength(2));
    expect(cuerpos(CONSULTA).at(-1)).toEqual({ codigos: ["A", "B"] });
  });

  it("sin conexión no se lee ni se marca", async () => {
    await abrir();
    await leer("A");
    await within(await screen.findByRole("table")).findByText("Se puede devolver");
    act(() => onlineManager.setOnline(false));
    expect(campo()).toBeDisabled();
    expect(screen.getByRole("button", { name: "Pegar lista" })).toBeDisabled();
    expect(marcar()).toBeDisabled();
  });

  it("cambiar de pestaña y volver conserva la lista", async () => {
    await abrir();
    await leer("A");
    await userEvent.click(screen.getByRole("tab", { name: "Lotes" }));
    expect(screen.queryByRole("textbox", { name: "Guía o código del bulto" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "Marcar envíos" }));
    await waitFor(() => expect(codigos()).toEqual(["A"]));
    expect(cuerpos(CONSULTA)).toHaveLength(1);
  });
});

describe("Marcar envíos: marcar (D-04, D-05)", () => {
  it("con todos los motivos derivados no hay selector y marca cada envío una vez", async () => {
    situaciones = { B: { resultado: "YA_POR_DEVOLVER" }, C: { envio_id: "e-A" } };
    await abrir();
    await pegar("A\nB\nC");
    await waitFor(() => expect(marcar()).toBeEnabled());
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Observación")).not.toBeInTheDocument();
    await userEvent.click(marcar());
    const dialogo = await screen.findByRole("alertdialog");
    expect(dialogo).toHaveTextContent("1 envío queda por devolver. Los que no se pueden devolver no cambian.");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Marcar para devolver" }));
    expect(await screen.findByText("1 envío quedó por devolver.")).toBeInTheDocument();
    expect(cuerpos(MARCAS)).toEqual([{ envios: ["e-A"] }]);
    expect(codigos()).toEqual(["B"]);
    await waitFor(() => expect(campo()).toHaveFocus());
  });

  it("si alguno no tiene motivo derivado el selector es obligatorio, y «Otro» exige observación", async () => {
    situaciones = { B: { motivo: null } };
    await abrir();
    await pegar("A\nB");
    await waitFor(() => expect(marcar()).toBeEnabled());
    await userEvent.click(marcar());
    expect(screen.getByText("Elige el motivo de la devolución.")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await elegir("Motivo para los envíos sin intento fallido", "Otro motivo");
    await userEvent.click(marcar());
    expect(screen.getByText("Este motivo exige una observación.")).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Observación"), "Caja abierta");
    await confirmar();
    expect(await screen.findByText("2 envíos quedaron por devolver.")).toBeInTheDocument();
    expect(cuerpos(MARCAS)).toEqual([{ envios: ["e-A", "e-B"], motivo_codigo: "OTRO", observacion: "Caja abierta" }]);
  });

  it("los que la API no marcó quedan en la lista con su razón", async () => {
    marcado = () =>
      respuesta({
        marcados: 1,
        envios: [
          { envio_id: "e-A", resultado: "MARCADO" },
          { envio_id: "e-B", resultado: "NO_DEVOLVIBLE", estado_nombre: "Entregado" },
        ],
      });
    await abrir();
    await pegar("A\nB");
    await waitFor(() => expect(marcar()).toBeEnabled());
    await confirmar();
    expect(await screen.findByText("1 envío quedó por devolver.")).toBeInTheDocument();
    expect(codigos()).toEqual(["B"]);
    expect(within(fila("B")).getByText("No se puede devolver: Entregado")).toBeInTheDocument();
  });

  it("sin red al marcar, la lista y la clave se conservan, también al cambiar de pestaña", async () => {
    marcado = sinRed;
    await abrir();
    await leer("A");
    await waitFor(() => expect(marcar()).toBeEnabled());
    await confirmar();
    const fallo = "No pudimos marcar los envíos. Revisa la conexión e inténtalo de nuevo.";
    expect(await screen.findByText(fallo)).toBeInTheDocument();
    expect(codigos()).toEqual(["A"]);
    await userEvent.click(screen.getByRole("tab", { name: "Por devolver" }));
    await userEvent.click(screen.getByRole("tab", { name: "Marcar envíos" }));
    expect(screen.getByText(fallo)).toBeInTheDocument();
    marcado = marcarTodos;
    await confirmar();
    expect(await screen.findByText("1 envío quedó por devolver.")).toBeInTheDocument();
    expect(claves()).toHaveLength(2);
    expect(claves()[1]).toBe(claves()[0]);
  });

  it("el tope de la API al marcar muestra su mensaje", async () => {
    marcado = () => rechazo(422, { detail: [{ loc: ["body", "envios"], msg: "Debe tener como máximo 200 elementos." }] });
    await abrir();
    await leer("A");
    await waitFor(() => expect(marcar()).toBeEnabled());
    await confirmar();
    expect(await screen.findByText("Debe tener como máximo 200 elementos.")).toBeInTheDocument();
    expect(codigos()).toEqual(["A"]);
  });
});

describe("Marcar envíos: la clave tras un éxito (H-02)", () => {
  it("marcar otra vez el mismo envío es otra intención y lleva otra clave", async () => {
    await abrir();
    for (const veces of [1, 2]) {
      await leer("A");
      await waitFor(() => expect(marcar()).toBeEnabled());
      await confirmar();
      expect(await screen.findByText("1 envío quedó por devolver.")).toBeInTheDocument();
      expect(claves()).toHaveLength(veces);
    }
    expect(cuerpos(MARCAS)[1]).toEqual(cuerpos(MARCAS)[0]);
    expect(claves()[1]).not.toBe(claves()[0]);
  });
});
