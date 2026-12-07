import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { descargar } from "./descargar";
import { ErrorApi } from "./errores";

const crear = vi.fn(() => "blob:x");
const revocar = vi.fn();
let clic: ReturnType<typeof vi.spyOn>;
let descargas: string[];
let conectado: boolean[];

beforeEach(() => {
  descargas = [];
  conectado = [];
  URL.createObjectURL = crear;
  URL.revokeObjectURL = revocar;
  clic = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    descargas.push(this.download);
    conectado.push(this.isConnected);
  });
});
afterEach(() => {
  crear.mockClear();
  revocar.mockClear();
  clic.mockRestore();
});

const respuesta = (cabecera?: string) =>
  new Response(null, { headers: cabecera ? { "Content-Disposition": cabecera } : {} });

describe("descargar", () => {
  it("crea el enlace temporal con el nombre de Content-Disposition", async () => {
    await descargar(
      Promise.resolve({ data: new Blob(["x"]), response: respuesta('attachment; filename="vencimientos-2026-12-07.xlsx"') }),
      "vencimientos.xlsx",
    );
    expect(descargas).toEqual(["vencimientos-2026-12-07.xlsx"]);
    expect(crear).toHaveBeenCalledOnce();
  });

  it("adjunta el enlace al documento al hacer clic (Firefox lo exige) y lo quita después", async () => {
    await descargar(Promise.resolve({ data: new Blob(["x"]), response: respuesta() }), "v.xlsx");
    expect(conectado).toEqual([true]);
    expect(document.querySelector("a[download]")).toBeNull();
  });

  it("no libera la URL en el mismo instante del clic: el navegador aún la está leyendo", async () => {
    vi.useFakeTimers();
    try {
      await descargar(Promise.resolve({ data: new Blob(["x"]), response: respuesta() }), "v.xlsx");
      expect(revocar).not.toHaveBeenCalled();
      vi.runAllTimers();
      expect(revocar).toHaveBeenCalledWith("blob:x");
    } finally {
      vi.useRealTimers();
    }
  });

  it("sin cabecera o con un nombre sospechoso usa el nombre fijo", async () => {
    await descargar(Promise.resolve({ data: new Blob(["x"]), response: respuesta() }), "vencimientos.xlsx");
    await descargar(
      Promise.resolve({ data: new Blob(["x"]), response: respuesta('attachment; filename="../a b.xlsx"') }),
      "vencimientos.xlsx",
    );
    expect(descargas).toEqual(["vencimientos.xlsx", "vencimientos.xlsx"]);
  });

  it("sin datos lanza ErrorApi con el estado y el detail de la API", async () => {
    const error = { title: "EXPORTACION_DEMASIADO_GRANDE", detail: "La exportación tiene demasiadas filas: filtre por fechas o por tipo" };
    const pedido = descargar(Promise.resolve({ error, response: new Response(null, { status: 422 }) }), "v.xlsx");
    await expect(pedido).rejects.toMatchObject({ status: 422, detalle: error.detail });
    await expect(pedido).rejects.toBeInstanceOf(ErrorApi);
    expect(crear).not.toHaveBeenCalled();
  });
});
