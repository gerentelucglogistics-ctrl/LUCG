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
