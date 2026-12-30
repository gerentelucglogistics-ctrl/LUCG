import { CalendarClock, ChartColumn, CircleDollarSign, Gauge, MessageSquareWarning, ReceiptText } from "lucide-react";
import { matchRoutes } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { rutaLoteDevolucion } from "./lib/textosDevolucion";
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

describe("rutas de la consola: sección Bodega (fase 2.5, D-01, D-07, D-18)", () => {
  const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);

  it.each([
    ["bodega/clasificar", "Clasificar", "envios.clasificar", false],
    ["bodega/retenidos", "Retenidos", "envios.bloquear", false],
    ["bodega/conteos", "Inventario", "inventario.contar", false],
    ["bodega/conteos/:id", "Conteo de inventario", "inventario.contar", true],
    ["bodega/devoluciones", "Devoluciones", "devoluciones.ver", false],
    ["bodega/devoluciones/lotes/:id", "Lote de devolución", "devoluciones.ver", true],
    ["bodega/devoluciones/lotes/:id/recibo", "Confirmar recibo", "devoluciones.confirmar", true],
  ])("%s («%s») pide %s y oculta=%s", (path, texto, permiso, oculta) => {
    const ruta = porPath(path);
    expect(ruta).toBeDefined();
    expect(ruta?.seccion).toBe("Bodega");
    expect(ruta?.texto).toBe(texto);
    expect(ruta?.permiso).toBe(permiso);
    expect(Boolean(ruta?.oculta)).toBe(oculta);
  });

  it("va después de Recepción y antes de Administración, en el orden Clasificar, Retenidos, Inventario", () => {
    expect(indice("actas/:id")).toBeLessThan(indice("bodega/clasificar"));
    expect(indice("bodega/clasificar")).toBeLessThan(indice("bodega/retenidos"));
    expect(indice("bodega/retenidos")).toBeLessThan(indice("bodega/conteos"));
    expect(indice("bodega/conteos")).toBeLessThan(indice("bodega/conteos/:id"));
    expect(indice("bodega/conteos/:id")).toBeLessThan(indice("bodega/devoluciones"));
    expect(indice("bodega/devoluciones")).toBeLessThan(indice("bodega/devoluciones/lotes/:id"));
    expect(indice("bodega/devoluciones/lotes/:id")).toBeLessThan(indice("cuentas"));
  });

  it("las rutas de Bodega van juntas (una sola sección en el menú)", () => {
    const posiciones = rutasConsola.flatMap((r, i) => (r.seccion === "Bodega" ? [i] : []));
    expect(posiciones).toHaveLength(7);
    expect(posiciones[5]! - posiciones[0]!).toBe(5);
  });

  it("«Devoluciones» sale con y sin conector (4.1: vale para cualquier cuenta)", () => {
    expect(porPath("bodega/devoluciones")?.conector).toBeUndefined();
  });

  it("el enlace al lote de las pantallas abre la ruta registrada", () => {
    expect(rutaLoteDevolucion(":id", "")).toBe("/consola/bodega/devoluciones/lotes/:id");
  });

  it("el menú oculta Bodega sin sus permisos", () => {
    const visibles = (permisos: string[]) =>
      rutasConsola
        .filter((r) => !r.oculta && r.seccion === "Bodega" && (!r.permiso || permisos.includes(r.permiso)))
        .map((r) => r.path);
    expect(visibles(["envios.ver"])).toEqual([]);
    expect(visibles(["envios.clasificar"])).toEqual(["bodega/clasificar"]);
    expect(visibles(["devoluciones.ver"])).toEqual(["bodega/devoluciones"]);
    expect(visibles(["envios.clasificar", "envios.bloquear", "inventario.contar"])).toEqual([
      "bodega/clasificar",
      "bodega/retenidos",
      "bodega/conteos",
    ]);
  });

  it("la bodega con permisos de 2.5 sigue aterrizando en «Buscar envío» (Pitfall 10)", () => {
    const bodega = ["envios.ver", "envios.recibir", "envios.clasificar", "envios.bloquear", "inventario.contar"];
    const primera = rutasConsola.find((r) => !r.oculta && (!r.permiso || bodega.includes(r.permiso)));
    expect(primera?.path).toBe("envios");
  });
});

describe("rutas de la consola: sección Rutas (fase 3.1, ADR-029)", () => {
  const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);

  it.each([
    ["rutas/hojas", "Hojas de ruta", "hojas_ruta.ver", false],
    ["rutas/hojas/:id", "Hoja de ruta", "hojas_ruta.ver", true],
    ["rutas/vehiculos", "Vehículos", "vehiculos.ver", false],
  ])("%s («%s») pide %s y oculta=%s", (path, texto, permiso, oculta) => {
    const ruta = porPath(path);
    expect(ruta).toBeDefined();
    expect(ruta?.seccion).toBe("Rutas");
    expect(ruta?.texto).toBe(texto);
    expect(ruta?.permiso).toBe(permiso);
    expect(Boolean(ruta?.oculta)).toBe(oculta);
  });

  it("va inmediatamente después de Bodega, en una sola sección", () => {
    const posiciones = rutasConsola.flatMap((r, i) => (r.seccion === "Rutas" ? [i] : []));
    // Contiguas: la última menos la primera es el número de entradas menos uno (crece con cada fase).
    expect(posiciones.length).toBeGreaterThanOrEqual(3);
    expect(posiciones.at(-1)! - posiciones[0]!).toBe(posiciones.length - 1);
    expect(rutasConsola[posiciones[0]! - 1]?.seccion).toBe("Bodega");
    expect(indice("rutas/hojas")).toBeLessThan(indice("rutas/hojas/:id"));
  });

  it("el menú oculta Rutas sin sus permisos", () => {
    const visibles = (permisos: string[]) =>
      rutasConsola
        .filter((r) => !r.oculta && r.seccion === "Rutas" && (!r.permiso || permisos.includes(r.permiso)))
        .map((r) => r.path);
    expect(visibles(["envios.ver", "envios.clasificar"])).toEqual([]);
    expect(visibles(["hojas_ruta.ver"])).toEqual(["rutas/hojas"]);
    expect(visibles(["vehiculos.ver"])).toEqual(["rutas/vehiculos"]);
    expect(visibles(["hojas_ruta.ver", "vehiculos.ver"])).toEqual(["rutas/hojas", "rutas/vehiculos"]);
  });

  it("la bodega con permisos de 3.1 sigue aterrizando en «Buscar envío» (Pitfall 10)", () => {
    const bodega = ["envios.ver", "envios.clasificar", "hojas_ruta.ver", "hojas_ruta.asignar", "vehiculos.ver"];
    const primera = rutasConsola.find((r) => !r.oculta && (!r.permiso || bodega.includes(r.permiso)));
    expect(primera?.path).toBe("envios");
  });
});

describe("rutas de la consola: «Novedades» (fase 3.4, D-15)", () => {
  it("pide novedades.ver, va en Rutas y se ve en el menú", () => {
    const ruta = porPath("rutas/novedades");
    expect(ruta?.seccion).toBe("Rutas");
    expect(ruta?.permiso).toBe("novedades.ver");
    expect(ruta?.texto).toBe("Novedades");
    expect(Boolean(ruta?.oculta)).toBe(false);
  });
});

describe("rutas de la consola: «Conflictos» (fase 3.5, D-04)", () => {
  const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);

  it.each([
    ["rutas/conflictos", "Conflictos", false],
    ["rutas/conflictos/:id", "Detalle del conflicto", true],
  ])("%s («%s») pide conflictos.ver, va en Rutas y oculta=%s", (path, texto, oculta) => {
    const ruta = porPath(path);
    expect(ruta?.seccion).toBe("Rutas");
    expect(ruta?.texto).toBe(texto);
    expect(ruta?.permiso).toBe("conflictos.ver");
    expect(Boolean(ruta?.oculta)).toBe(oculta);
  });

  it("va justo después de «Novedades», como entrada propia, y solo ella lleva el contador", () => {
    expect(indice("rutas/conflictos")).toBe(indice("rutas/novedades") + 1);
    expect(rutasConsola.filter((r) => r.contador === "conflictos").map((r) => r.path)).toEqual(["rutas/conflictos"]);
    expect(porPath("rutas/novedades")?.contador).toBeUndefined();
  });

  it("bodega (sin conflictos.ver) no ve la entrada y sigue aterrizando en «Buscar envío»", () => {
    const bodega = ["envios.ver", "envios.clasificar", "hojas_ruta.ver", "novedades.ver"];
    const visibles = rutasConsola.filter((r) => !r.oculta && (!r.permiso || bodega.includes(r.permiso))).map((r) => r.path);
    expect(visibles).not.toContain("rutas/conflictos");
    expect(visibles[0]).toBe("envios");
  });
});

describe("rutas de la consola: conector IMILE (fase 3.5.1, D-03, D-04)", () => {
  const PATHS_IMILE = [
    "imile",
    "imile/carga",
    "imile/importaciones",
    "imile/importaciones/:id",
    "imile/cruce",
    "imile/cruce/:dia",
    "imile/hallazgos",
    "imile/equivalencias",
    "imile/cierre",
    "imile/cierre/:periodo",
  ];

  it("las diez rutas de la sección IMILE, y ninguna otra, piden el conector", () => {
    expect(rutasConsola.filter((r) => r.conector === "IMILE").map((r) => r.path)).toEqual(PATHS_IMILE);
    expect(rutasConsola.filter((r) => r.seccion === "IMILE").map((r) => r.path)).toEqual(PATHS_IMILE);
    expect(rutasConsola.filter((r) => r.seccion === "Liquidación").every((r) => r.conector === undefined)).toBe(true);
  });
});

describe("rutas de la consola: sección Reportes (4.2, D-05)", () => {
  const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);

  it.each([
    ["reportes/diario", "Reporte diario", false],
    ["reportes/diario/:id", "Detalle del reporte diario", true],
  ])("%s («%s») pide reportes.ver y oculta=%s", (path, texto, oculta) => {
    const ruta = porPath(path);
    expect(ruta?.seccion).toBe("Reportes");
    expect(ruta?.texto).toBe(texto);
    expect(ruta?.permiso).toBe("reportes.ver");
    expect(Boolean(ruta?.oculta)).toBe(oculta);
    // Vale para cualquier cuenta.
    expect(ruta?.conector).toBeUndefined();
  });

  it("va entre «Rutas» y «Administración»", () => {
    expect(indice("rutas/vehiculos")).toBeLessThan(indice("reportes/diario"));
    expect(indice("reportes/diario/:id")).toBeLessThan(indice("cuentas"));
  });

  it("reportes/facturables pide facturables.ver y va después del reporte diario", () => {
    const ruta = porPath("reportes/facturables");
    expect(ruta).toMatchObject({ seccion: "Reportes", texto: "Facturables", permiso: "facturables.ver", Icono: ReceiptText });
    expect(ruta?.oculta).toBeFalsy();
    expect(ruta?.conector).toBeUndefined();
    expect(indice("reportes/facturables")).toBe(indice("reportes/precios") + 1);
  });

  it("«Precios por resolver» pide tarifas.ver y va en el menú, antes de «Facturables» (5.1, D-12, D-16)", () => {
    const ruta = porPath("reportes/precios");
    expect(ruta).toMatchObject({
      seccion: "Reportes",
      texto: "Precios por resolver",
      permiso: "tarifas.ver",
      Icono: CircleDollarSign,
    });
    expect(ruta?.oculta).toBeFalsy();
    expect(ruta?.conector).toBeUndefined();
    expect(indice("reportes/precios")).toBe(indice("reportes/diario/:id") + 1);
  });

  // Enlaces que escriben las tarifas de la cuenta y Facturables.
  it.each([
    "/consola/reportes/precios?cuenta_id=c1",
    "/consola/reportes/precios?cuenta=c9&cuenta_id=c1&aviso=SIN_TARIFA",
    "/consola/reportes/precios?cuenta=c9&cuenta_id=c1&aviso=SIN_PESO",
  ])("el enlace %s abre «Precios por resolver»", (enlace) => {
    const registradas = rutasConsola.map((r) => ({ path: `/consola/${r.path}` }));
    expect(matchRoutes(registradas, enlace.split("?")[0]!)?.at(-1)?.route.path).toBe("/consola/reportes/precios");
  });

  it("no cambia el índice de quien además ve reportes", () => {
    const coordinador = ["envios.ver", "reportes.ver"];
    const primera = rutasConsola.find((r) => !r.oculta && (!r.permiso || coordinador.includes(r.permiso)));
    expect(primera?.path).toBe("envios");
  });
});

describe("rutas de la consola: sección Inicio (fase 4.3, D-06, D-09, D-15)", () => {
  const INICIO = [
    ["operacion", "Operación", Gauge, "operacion.ver", false],
    ["operacion/pendientes", "Pendientes", CalendarClock, "operacion.ver", false],
    ["operacion/indicadores", "Indicadores", ChartColumn, "indicadores.ver", false],
    ["pqr", "PQR", MessageSquareWarning, "pqr.ver", false],
    ["pqr/nueva", "Registrar PQR", MessageSquareWarning, "pqr.gestionar", true],
    ["pqr/:id", "Detalle de la PQR", MessageSquareWarning, "pqr.ver", true],
  ] as const;

  it.each(INICIO)("%s («%s») va en Inicio con su ícono y permiso", (path, texto, Icono, permiso, oculta) => {
    const ruta = porPath(path);
    expect(ruta).toMatchObject({ seccion: "Inicio", texto, Icono, permiso });
    expect(Boolean(ruta?.oculta)).toBe(oculta);
    expect(ruta?.conector).toBeUndefined();
  });

  it("es la primera sección y en ese orden (pqr/nueva antes de pqr/:id)", () => {
    expect(rutasConsola.slice(0, INICIO.length).map((r) => r.path)).toEqual(INICIO.map(([path]) => path));
    expect(rutasConsola.filter((r) => r.seccion === "Inicio")).toHaveLength(INICIO.length);
  });

  it("solo «Pendientes» lleva el contador de plazos", () => {
    expect(rutasConsola.filter((r) => r.contador === "plazos").map((r) => r.path)).toEqual(["operacion/pendientes"]);
  });

  it("«Tablero IMILE» conserva su texto, permiso y conector", () => {
    expect(porPath("imile")).toMatchObject({ texto: "Tablero IMILE", permiso: "seguimiento.ver", conector: "IMILE" });
  });

  // Enlaces que emiten Operación, Pendientes, las pantallas de PQR, Envio.tsx y Novedades.tsx.
  it.each([
    ["/consola/operacion?cuenta_id=c1", "operacion"],
    ["/consola/operacion/pendientes?plazo=vencidos", "operacion/pendientes"],
    ["/consola/rutas/novedades?agotados=si", "rutas/novedades"],
    ["/consola/pqr?envio=e1", "pqr"],
    ["/consola/pqr/nueva?envio=e1", "pqr/nueva"],
    ["/consola/pqr/p1", "pqr/:id"],
    ["/consola/envios", "envios"],
    ["/consola/envios/e1", "envios/:id"],
    ["/consola/rutas/conflictos?envio=e1", "rutas/conflictos"],
    ["/consola/rutas/hojas/h1", "rutas/hojas/:id"],
    ["/consola/bodega/devoluciones/lotes/l1", "bodega/devoluciones/lotes/:id"],
  ])("el enlace %s abre la ruta %s", (enlace, path) => {
    const registradas = rutasConsola.map((r) => ({ path: `/consola/${r.path}` }));
    expect(matchRoutes(registradas, enlace.split("?")[0]!)?.at(-1)?.route.path).toBe(`/consola/${path}`);
  });
});

describe("rutas de la consola: cruce de un día (fase 4.4, D-09)", () => {
  it("pide cruce.ver, no sale en el menú y su enlace abre la ruta", () => {
    expect(porPath("imile/cruce/:dia")).toMatchObject({
      texto: "Cruce del día",
      seccion: "IMILE",
      conector: "IMILE",
      permiso: "cruce.ver",
      oculta: true,
    });
    const registradas = rutasConsola.map((r) => ({ path: `/consola/${r.path}` }));
    expect(matchRoutes(registradas, "/consola/imile/cruce/2026-12-24")?.at(-1)?.route.path).toBe(
      "/consola/imile/cruce/:dia",
    );
  });
});

describe("rutas de la consola: tarifas (fase 5.1, D-05, D-16)", () => {
  const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);

  it("«Tarifa general» va en el menú de Administración, después de «Cuentas», con tarifas.ver", () => {
    const ruta = porPath("tarifas/general");
    expect(ruta).toMatchObject({ texto: "Tarifa general", seccion: "Administración", permiso: "tarifas.ver" });
    expect(Boolean(ruta?.oculta)).toBe(false);
    expect(indice("cuentas")).toBeLessThan(indice("tarifas/general"));
    expect(indice("tarifas/general")).toBeLessThan(indice("usuarios"));
  });
});

describe("rutas de la consola: detalle de la tarifa (fase 5.1)", () => {
  it("va oculto, con tarifas.ver, y «tarifas/general» no cae en él", () => {
    const ruta = porPath("tarifas/:id");
    expect(ruta).toMatchObject({ texto: "Detalle de la tarifa", permiso: "tarifas.ver", oculta: true });
    const rutas = rutasConsola.map((r) => ({ path: `/consola/${r.path}` }));
    expect(matchRoutes(rutas, "/consola/tarifas/general")?.[0]?.route.path).toBe("/consola/tarifas/general");
    expect(matchRoutes(rutas, "/consola/tarifas/abc")?.[0]?.route.path).toBe("/consola/tarifas/:id");
  });
});

describe("rutas de la consola: formulario de tarifa (fase 5.1)", () => {
  const registradas = rutasConsola.map((r) => ({ path: `/consola/${r.path}` }));

  it.each([
    ["cuentas/:id/tarifas/nueva", "Nueva tarifa", "/consola/cuentas/c1/tarifas/nueva"],
    ["tarifas/general/nueva", "Nueva tarifa general", "/consola/tarifas/general/nueva"],
    ["tarifas/:id/editar", "Editar tarifa programada", "/consola/tarifas/t1/editar"],
    ["tarifas/:id/corregir", "Corregir tarifa", "/consola/tarifas/t1/corregir"],
  ])("«%s» va oculta y exige tarifas.editar", (path, texto, url) => {
    expect(porPath(path)).toMatchObject({ texto, permiso: "tarifas.editar", oculta: true, seccion: "Administración" });
    expect(matchRoutes(registradas, url)?.at(-1)?.route.path).toBe(`/consola/${path}`);
  });

  it("«tarifas/general/nueva» va antes que «tarifas/:id»", () => {
    const indice = (path: string) => rutasConsola.findIndex((r) => r.path === path);
    expect(indice("tarifas/general/nueva")).toBeGreaterThan(-1);
    expect(indice("tarifas/general/nueva")).toBeLessThan(indice("tarifas/:id"));
  });
});
