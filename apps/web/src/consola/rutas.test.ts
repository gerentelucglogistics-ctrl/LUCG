import { describe, expect, it, vi } from "vitest";
import { rutasConsola } from "./rutas";

// Las pantallas importan el cliente de la API; aquí solo se revisa la tabla de rutas.
vi.mock("../lib", () => ({ api: {}, supabase: {} }));

const porPath = (path: string) => rutasConsola.find((r) => r.path === path);

describe("rutas de la consola: sección Recepción (D-06)", () => {
  it.each([
    ["relaciones", "relaciones.ver", false],
    ["relaciones/:id", "relaciones.ver", true],
    ["recepcion/:id", "envios.recibir", true],
    ["actas", "actas.ver", false],
    ["actas/:id", "actas.ver", true],
  ])("%s pide %s y oculta=%s", (path, permiso, oculta) => {
    const ruta = porPath(path);
    expect(ruta).toBeDefined();
    expect(ruta?.seccion).toBe("Recepción");
    expect(ruta?.permiso).toBe(permiso);
    expect(Boolean(ruta?.oculta)).toBe(oculta);
  });

  it("no repite paths", () => {
    const paths = rutasConsola.map((r) => r.path);
    expect(new Set(paths).size).toBe(paths.length);
  });

  it("la sección va después de Envíos: el índice de la bodega sigue siendo «Buscar envío» (Pitfall 10)", () => {
    const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);
    expect(indice("envios")).toBeLessThan(indice("relaciones"));
  });
});

describe("rutas de la consola: «Nuevo envío» (fase 2.4, D-03)", () => {
  const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);

  it("pide envios.capturar, va en Envíos y se ve en el menú", () => {
    const ruta = porPath("envios/nuevo");
    expect(ruta?.seccion).toBe("Envíos");
    expect(ruta?.permiso).toBe("envios.capturar");
    expect(ruta?.texto).toBe("Nuevo envío");
    expect(Boolean(ruta?.oculta)).toBe(false);
  });

  it("va después de «Buscar envío» y antes de envios/:id (el path fijo gana al parámetro)", () => {
    expect(indice("envios")).toBeLessThan(indice("envios/nuevo"));
    expect(indice("envios/nuevo")).toBeLessThan(indice("envios/:id"));
  });

  it("la bodega (sin envios.capturar) sigue aterrizando en «Buscar envío» (Pitfall 10)", () => {
    const bodega = ["envios.ver", "envios.recibir", "relaciones.ver", "actas.ver", "etiquetas.imprimir"];
    const primera = rutasConsola.find((r) => !r.oculta && (!r.permiso || bodega.includes(r.permiso)));
    expect(primera?.path).toBe("envios");
  });
});
