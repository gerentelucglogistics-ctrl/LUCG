import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "./lib/prueba";
import Marco, { IndiceConsola } from "./Marco";

const CUENTAS = [
  { id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true, usa_conector: true },
  { id: "c2", nombre: "IMILE Norte", tipo: "ALIADO", contrato_vigente: true, usa_conector: true },
];
const ALIADA = { id: "c3", nombre: "Aliada Uno", tipo: "ALIADO", contrato_vigente: true, usa_conector: false };
const lista = (...cuentas: object[]) => () => ({ data: cuentas as unknown });
const SIN_PERMISO_403 = () => ({ error: { title: "NO_AUTORIZADO" }, response: { status: 403 } });
const PENDIENTE = () => new Promise<never>(() => {});
let respuestaCuentas: () => unknown = lista(...CUENTAS);
const signOut = vi.fn();
let yoPrueba: Record<string, unknown> = { usuario: "id-1", nombre: "Ana Prueba", rol_db: "lucg_api", org_tipo: "lucg" };
let abiertos = 0;
let porAtender = 0;
const pedidas: string[] = [];
vi.mock("../lib", () => ({
  api: {
    GET: async (ruta: string) => {
      pedidas.push(ruta);
      if (ruta === "/api/v1/cuentas") return respuestaCuentas();
      if (ruta === "/api/v1/conflictos/resumen") return { data: { abiertos } };
      if (ruta === "/api/v1/operacion/contador") return { data: { por_atender: porAtender } };
      return { data: yoPrueba };
    },
  },
  supabase: { auth: { signOut: (...a: unknown[]) => signOut(...a) } },
}));

function Contenido() {
  const { pathname, search } = useLocation();
  return <p>{`contenido ${pathname}${search}`}</p>;
}

const ui = (
  <Routes>
    <Route element={<Marco />}>
      <Route path="/consola/imile" element={<Contenido />} />
      <Route path="/consola/imile/importaciones/:id" element={<Contenido />} />
      <Route path="/consola/operacion/pendientes" element={<Contenido />} />
      <Route path="/consola/pqr/:id" element={<Contenido />} />
    </Route>
  </Routes>
);

// Índice real de la consola: rutas relativas a /consola como en Consola.tsx.
const conIndice = (
  <Routes>
    <Route path="/consola" element={<Marco />}>
      <Route index element={<IndiceConsola />} />
      <Route path="imile" element={<Contenido />} />
      <Route path="envios" element={<Contenido />} />
      <Route path="repartidores" element={<Contenido />} />
      <Route path="operacion" element={<Contenido />} />
    </Route>
  </Routes>
);

afterEach(() => {
  yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", rol_db: "lucg_api", org_tipo: "lucg" };
  abiertos = 0;
  porAtender = 0;
  pedidas.length = 0;
  respuestaCuentas = lista(...CUENTAS);
  act(() => onlineManager.setOnline(true));
});

describe("Marco", () => {
  it("muestra la navegación desde rutas.ts y el nombre de /yo, nunca su id", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Tablero IMILE" })).not.toHaveLength(0);
    expect(await screen.findByText("Ana Prueba")).toBeInTheDocument();
    expect(screen.queryByText("id-1")).not.toBeInTheDocument();
    expect(screen.queryByText(/Sin conexión/)).not.toBeInTheDocument();
  });

  it("no lista en la navegación las rutas con parámetros", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Buscar envío" })).not.toHaveLength(0);
    expect(screen.queryByRole("link", { name: "Detalle de envío" })).not.toBeInTheDocument();
  });

  it("sin conexión muestra el aviso de datos desactualizados", async () => {
    act(() => onlineManager.setOnline(false));
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findByText(/Sin conexión\. Los datos pueden estar desactualizados/)).toBeInTheDocument();
  });

  it("cambiar de cuenta actualiza ?cuenta= y conserva la ruta y la página sin recargar", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c1&rango=3-5&posicion=50" });
    const selector = await screen.findByLabelText("Cuenta");
    expect(selector).toHaveTextContent("IMILE");
    await userEvent.click(selector);
    await userEvent.click(await screen.findByRole("option", { name: "IMILE Norte" }));
    expect(await screen.findByText("contenido /consola/imile?cuenta=c2&rango=3-5")).toBeInTheDocument();
  });

  it("los enlaces del menú conservan ?cuenta= para no volver a la cuenta por defecto", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c2" });
    const enlaces = await screen.findAllByRole("link", { name: "Cargar archivo" });
    expect(enlaces[0]).toHaveAttribute("href", "/consola/imile/carga?cuenta=c2");
  });

  it("en una página de detalle queda resaltada su sección y no el tablero", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile/importaciones/abc?cuenta=c1" });
    const [importaciones] = await screen.findAllByRole("link", { name: "Importaciones" });
    const [tablero] = screen.getAllByRole("link", { name: "Tablero IMILE" });
    expect(importaciones).toHaveAttribute("aria-current", "page");
    expect(tablero).not.toHaveAttribute("aria-current");
  });

  it("sin liquidacion.ver no lista las entradas de liquidación; con el permiso aparecen", async () => {
    yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["seguimiento.ver", "envios.ver"] };
    const { unmount } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("Ana Prueba");
    await waitFor(() => expect(screen.queryByRole("link", { name: "Liquidación" })).not.toBeInTheDocument());
    expect(screen.queryByRole("link", { name: "Repartidores" })).not.toBeInTheDocument();
    expect(await screen.findAllByRole("link", { name: "Tablero IMILE" })).not.toHaveLength(0);
    unmount();

    yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["seguimiento.ver", "liquidacion.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Liquidación" })).not.toHaveLength(0);
  });

  it("«Cuentas» de la sección «Administración» aparece solo con cuentas.ver", async () => {
    yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["seguimiento.ver"] };
    const { unmount } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("Ana Prueba");
    await waitFor(() => expect(screen.queryByRole("link", { name: "Cuentas" })).not.toBeInTheDocument());
    unmount();

    yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["seguimiento.ver", "cuentas.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Cuentas" })).not.toHaveLength(0);
  });

  it("«Tarifa general» aparece solo con tarifas.ver: la bodega no la ve (5.1, D-16)", async () => {
    yoPrueba = { usuario: "id-2", nombre: "beto", permisos: ["envios.ver", "envios.recibir"] };
    const { unmount } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("beto");
    await waitFor(() => expect(screen.queryByRole("link", { name: "Tarifa general" })).not.toBeInTheDocument());
    unmount();

    yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["cuentas.ver", "tarifas.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(await screen.findAllByRole("link", { name: "Tarifa general" })).not.toHaveLength(0);
  });

  it("«Precios por resolver» va antes de «Facturables» y la bodega no la ve (5.1, D-12, D-16)", async () => {
    yoPrueba = { usuario: "id-2", nombre: "beto", permisos: ["envios.ver", "envios.recibir", "envios.corregir_peso"] };
    const { unmount } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("beto");
    expect(screen.queryByRole("link", { name: "Precios por resolver" })).not.toBeInTheDocument();
    unmount();

    yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["tarifas.ver", "facturables.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    const [precios] = await screen.findAllByRole("link", { name: "Precios por resolver" });
    const [facturables] = screen.getAllByRole("link", { name: "Facturables" });
    expect(precios!.compareDocumentPosition(facturables!)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });

  it("la bodega ve Relaciones y Actas en «Recepción» y no ve IMILE (D-06)", async () => {
    yoPrueba = { usuario: "id-2", nombre: "beto", permisos: ["envios.ver", "envios.recibir", "relaciones.ver", "actas.ver"] };
    renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("beto");
    expect(await screen.findAllByRole("link", { name: "Relaciones" })).not.toHaveLength(0);
    expect(screen.getAllByRole("link", { name: "Actas" })).not.toHaveLength(0);
    expect(screen.getAllByText("Recepción")).not.toHaveLength(0);
    await waitFor(() => expect(screen.queryByRole("link", { name: "Tablero IMILE" })).not.toBeInTheDocument());
    expect(screen.queryByRole("link", { name: "Cargar archivo" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Detalle de relación" })).not.toBeInTheDocument();
  });

  it("mientras /yo carga no filtra las entradas existentes", async () => {
    renderConConsulta(ui, { ruta: "/consola/imile" });
    expect(screen.getAllByRole("link", { name: "Repartidores" })).not.toHaveLength(0);
    expect(await screen.findByText("Ana Prueba")).toBeInTheDocument();
  });

  it("al salir cierra la sesión y vacía la caché de consultas", async () => {
    const { cliente } = renderConConsulta(ui, { ruta: "/consola/imile" });
    await screen.findByText("Ana Prueba");
    expect(cliente.getQueryCache().getAll().length).toBeGreaterThan(0);
    await userEvent.click(screen.getByRole("button", { name: "Salir" }));
    expect(signOut).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(cliente.getQueryCache().getAll()).toHaveLength(0));
  });

  describe("sección IMILE según la cuenta (fase 3.5.1, D-03, D-04)", () => {
    const IMILE = ["Tablero IMILE", "Cargar archivo", "Importaciones", "Hallazgos de calidad", "Equivalencias", "Cierre de mes"];
    const sinSeccionImile = () => {
      for (const name of IMILE) expect(screen.queryByRole("link", { name })).not.toBeInTheDocument();
      expect(screen.getAllByRole("link", { name: "Liquidación" })).not.toHaveLength(0);
      expect(screen.getAllByRole("link", { name: "Repartidores" })).not.toHaveLength(0);
    };

    it("con una cuenta sin conector no hay enlaces IMILE y siguen Liquidación y Repartidores", async () => {
      respuestaCuentas = lista(ALIADA);
      renderConConsulta(ui, { ruta: "/consola/imile" });
      expect(await screen.findByText("Aliada Uno")).toBeInTheDocument();
      sinSeccionImile();
    });

    it("mientras cargan las cuentas no muestra la sección IMILE", async () => {
      respuestaCuentas = PENDIENTE;
      renderConConsulta(ui, { ruta: "/consola/imile" });
      await screen.findByText("Ana Prueba");
      sinSeccionImile();
    });

    it("si las cuentas fallan no muestra la sección IMILE ni nada en el encabezado", async () => {
      respuestaCuentas = SIN_PERMISO_403;
      const { cliente } = renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c1" });
      await screen.findByText("Ana Prueba");
      await waitFor(() => expect(cliente.getQueryState(["cuentas", "aliados"])?.status).toBe("error"));
      sinSeccionImile();
      expect(screen.queryByLabelText("Cuenta")).not.toBeInTheDocument();
    });

    it("al elegir en el selector una cuenta sin conector la sección desaparece sin recargar", async () => {
      respuestaCuentas = lista(CUENTAS[0]!, ALIADA);
      renderConConsulta(ui, { ruta: "/consola/imile?cuenta=c1" });
      expect(await screen.findAllByRole("link", { name: "Tablero IMILE" })).not.toHaveLength(0);
      await userEvent.click(screen.getByLabelText("Cuenta"));
      await userEvent.click(await screen.findByRole("option", { name: "Aliada Uno" }));
      expect(await screen.findByText("contenido /consola/imile?cuenta=c3")).toBeInTheDocument();
      sinSeccionImile();
    });
  });

  describe("encabezado (fase 3.5.1, D-09)", () => {
    it.each([
      ["con contrato vigente", true, "Aliada Uno"],
      ["sin contrato vigente", false, "Aliada Uno (sin contrato vigente)"],
    ])("una sola cuenta %s es texto fijo", async (_caso, contrato_vigente, texto) => {
      respuestaCuentas = lista({ ...ALIADA, contrato_vigente });
      renderConConsulta(ui, { ruta: "/consola/imile" });
      expect(await screen.findByText(texto)).toBeInTheDocument();
      expect(screen.queryByLabelText("Cuenta")).not.toBeInTheDocument();
    });

    it("sin cuentas no hay texto ni selector", async () => {
      respuestaCuentas = lista();
      const { cliente } = renderConConsulta(ui, { ruta: "/consola/imile" });
      await screen.findByText("Ana Prueba");
      await waitFor(() => expect(cliente.getQueryState(["cuentas", "aliados"])?.status).toBe("success"));
      expect(screen.queryByLabelText("Cuenta")).not.toBeInTheDocument();
    });
  });

  describe("contador de conflictos (fase 3.5, D-04)", () => {
    const resumenPedido = () => pedidas.includes("/api/v1/conflictos/resumen");

    it("con conflictos.ver la entrada «Conflictos» muestra los abiertos que da /conflictos/resumen", async () => {
      yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["seguimiento.ver", "conflictos.ver"] };
      abiertos = 3;
      renderConConsulta(ui, { ruta: "/consola/imile" });
      const [entrada] = await screen.findAllByRole("link", { name: /^Conflictos/ });
      expect(await within(entrada!).findByText("3")).toBeInTheDocument();
      expect(entrada).toHaveAccessibleName("Conflictos 3 conflictos abiertos");
      expect(entrada).toHaveAttribute("href", expect.stringMatching(/^\/consola\/rutas\/conflictos(\?|$)/));
    });

    it("con 0 abiertos no hay insignia", async () => {
      yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos: ["seguimiento.ver", "conflictos.ver"] };
      renderConConsulta(ui, { ruta: "/consola/imile" });
      await waitFor(() => expect(resumenPedido()).toBe(true));
      const [entrada] = await screen.findAllByRole("link", { name: "Conflictos" });
      expect(entrada).toHaveTextContent(/^Conflictos$/);
    });

    it("bodega (sin conflictos.ver) no ve la entrada ni pide el contador", async () => {
      yoPrueba = { usuario: "id-2", nombre: "beto", permisos: ["envios.ver", "hojas_ruta.ver", "novedades.ver"] };
      abiertos = 3;
      renderConConsulta(ui, { ruta: "/consola/imile" });
      await screen.findByText("beto");
      await waitFor(() => expect(screen.queryByRole("link", { name: /^Conflictos/ })).not.toBeInTheDocument());
      expect(screen.getAllByRole("link", { name: "Novedades" })).not.toHaveLength(0);
      expect(resumenPedido()).toBe(false);
    });

    it("mientras /yo carga la entrada se ve, pero el contador no se pide", () => {
      renderConConsulta(ui, { ruta: "/consola/imile" });
      expect(screen.getAllByRole("link", { name: "Conflictos" })).not.toHaveLength(0);
      expect(resumenPedido()).toBe(false);
    });
  });

  describe("sección «Inicio» y contador de plazos (fase 4.3, D-09, D-15)", () => {
    const INICIO = ["Operación", /^Pendientes/, "Indicadores", "PQR"];
    const COORDINADOR = ["seguimiento.ver", "operacion.ver", "indicadores.ver", "pqr.ver", "pqr.gestionar"];
    const contadorPedido = () => pedidas.includes("/api/v1/operacion/contador");
    const sinInicio = () => {
      expect(screen.queryByText("Inicio")).not.toBeInTheDocument();
      for (const name of INICIO) expect(screen.queryByRole("link", { name })).not.toBeInTheDocument();
    };
    const montar = (permisos: string[], ruta = "/consola/imile") => {
      yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos };
      return renderConConsulta(ui, { ruta });
    };

    it("el coordinador ve «Inicio» como primera sección, sin las rutas ocultas", async () => {
      montar(COORDINADOR);
      for (const name of INICIO) expect(await screen.findAllByRole("link", { name })).not.toHaveLength(0);
      expect(screen.getAllByRole("link")[0]).toHaveAccessibleName("Operación");
      expect(screen.queryByRole("link", { name: "Registrar PQR" })).not.toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Detalle de la PQR" })).not.toBeInTheDocument();
    });

    it("mientras /yo carga no muestra «Inicio» ni pide el contador", () => {
      montar(COORDINADOR);
      sinInicio();
      expect(contadorPedido()).toBe(false);
    });

    it("bodega no ve «Inicio» ni pide el contador", async () => {
      porAtender = 4;
      montar(["envios.ver", "envios.recibir", "envios.clasificar", "hojas_ruta.ver"]);
      await screen.findByText("Ana Prueba");
      sinInicio();
      expect(contadorPedido()).toBe(false);
    });

    it.each([
      [3, "3 envíos por atender: los vencidos y los que están por vencer sin asignar"],
      [1, "1 envío por atender: vencido, o por vencer sin asignar"],
    ])("con %i por atender, «Pendientes» lo muestra y lo dice", async (n, texto) => {
      porAtender = n;
      montar(COORDINADOR);
      const [entrada] = await screen.findAllByRole("link", { name: /^Pendientes/ });
      expect(await within(entrada!).findByText(String(n))).toBeInTheDocument();
      expect(entrada).toHaveAccessibleName(`Pendientes ${texto}`);
    });

    it("con 0 por atender no hay insignia", async () => {
      montar(COORDINADOR);
      await waitFor(() => expect(contadorPedido()).toBe(true));
      const [entrada] = await screen.findAllByRole("link", { name: "Pendientes" });
      expect(entrada).toHaveTextContent(/^Pendientes$/);
    });

    it.each([
      ["/consola/operacion/pendientes", /^Pendientes/],
      ["/consola/pqr/p1", "PQR"],
    ])("en %s solo queda activo su ítem", async (ruta, activo) => {
      montar(COORDINADOR, ruta);
      const [entrada] = await screen.findAllByRole("link", { name: activo });
      expect(entrada).toHaveAttribute("aria-current", "page");
      expect(screen.getAllByRole("link").filter((l) => l.hasAttribute("aria-current"))).toEqual([entrada]);
    });
  });

  describe("índice de la consola (Pitfall 10)", () => {
    const SIN_OPERACION = ["seguimiento.ver", "envios.ver", "liquidacion.ver", "cuentas.ver"];
    const COORDINADOR = ["operacion.ver", ...SIN_OPERACION];
    const montar = (permisos: string[], ruta = "/consola") => {
      yoPrueba = { usuario: "id-1", nombre: "Ana Prueba", permisos };
      return renderConConsulta(conIndice, { ruta });
    };

    it.each([
      ["con conector", lista(...CUENTAS), "c2"],
      ["sin conector", lista(ALIADA), "c3"],
    ])("con operacion.ver abre «Operación» %s y conserva ?cuenta=", async (_caso, cuentas, cuenta) => {
      respuestaCuentas = cuentas;
      montar(COORDINADOR, `/consola?cuenta=${cuenta}&posicion=50`);
      expect(await screen.findByText(`contenido /consola/operacion?cuenta=${cuenta}`)).toBeInTheDocument();
    });

    it("sin operacion.ver y con conector abre el tablero con ?cuenta= y sin otros parámetros", async () => {
      montar(SIN_OPERACION, "/consola?cuenta=zzz&posicion=50");
      expect(await screen.findByText("contenido /consola/imile?cuenta=c1")).toBeInTheDocument();
    });

    it("sin conector y con envios.ver abre «Buscar envío» con ?cuenta=", async () => {
      respuestaCuentas = lista(ALIADA);
      montar(SIN_OPERACION);
      expect(await screen.findByText("contenido /consola/envios?cuenta=c3")).toBeInTheDocument();
    });

    it("sin conector y sin envios.ver abre la primera entrada visible", async () => {
      respuestaCuentas = lista(ALIADA);
      montar(["seguimiento.ver", "liquidacion.ver", "cuentas.ver"]);
      expect(await screen.findByText("contenido /consola/repartidores?cuenta=c3")).toBeInTheDocument();
    });

    it("con una cuenta sin el campo usa_conector abre «Buscar envío» y no muestra la sección IMILE", async () => {
      respuestaCuentas = lista({ id: "c1", nombre: "IMILE", tipo: "ALIADO", contrato_vigente: true });
      montar(SIN_OPERACION);
      expect(await screen.findByText("contenido /consola/envios?cuenta=c1")).toBeInTheDocument();
      expect(screen.queryByRole("link", { name: "Tablero IMILE" })).not.toBeInTheDocument();
    });

    it("con cuentas.ver espera la lista antes de decidir", async () => {
      respuestaCuentas = PENDIENTE;
      montar(COORDINADOR);
      expect(await screen.findByRole("status")).toHaveTextContent("Cargando…");
      expect(screen.queryByText(/^contenido/)).not.toBeInTheDocument();
    });

    it("sin conexión y sin lista lo dice en vez de cargar", async () => {
      respuestaCuentas = PENDIENTE;
      const { cliente } = montar(COORDINADOR);
      await screen.findByRole("status");
      expect(cliente.getQueryData(["yo"])).toBeDefined();
      act(() => onlineManager.setOnline(false));
      // El aviso del marco y el estado del índice.
      expect(screen.getAllByText(/Sin conexión/)).toHaveLength(2);
      expect(screen.queryByText("Cargando…")).not.toBeInTheDocument();
    });

    it("la bodega, con 403 en /cuentas, abre «Buscar envío»", async () => {
      respuestaCuentas = SIN_PERMISO_403;
      montar(["envios.ver", "envios.recibir", "relaciones.ver"]);
      expect(await screen.findByText("contenido /consola/envios")).toBeInTheDocument();
    });

    it("sin cuentas.ver no espera la lista", async () => {
      respuestaCuentas = PENDIENTE;
      montar(["envios.ver"]);
      expect(await screen.findByText("contenido /consola/envios")).toBeInTheDocument();
    });

    it("el coordinador con /cuentas en error abre «Operación»", async () => {
      respuestaCuentas = () => ({ error: { title: "ERROR_API" }, response: { status: 500 } });
      montar(COORDINADOR);
      expect(await screen.findByText("contenido /consola/operacion")).toBeInTheDocument();
    });

    it("un usuario de bodega aterriza en la primera pantalla que su rol permite, nunca en imile", async () => {
      yoPrueba = { usuario: "id-2", nombre: "beto", permisos: ["envios.ver", "envios.recibir", "relaciones.ver", "actas.ver"] };
      renderConConsulta(conIndice, { ruta: "/consola" });
      expect(await screen.findByText(/^contenido \/consola\/envios(\?|$)/)).toBeInTheDocument();
      expect(screen.queryByText(/^contenido \/consola\/imile/)).not.toBeInTheDocument();
    });

    it("sin ninguna pantalla permitida muestra «Sin permiso» en vez de navegar", async () => {
      yoPrueba = { usuario: "eva", permisos: [] };
      renderConConsulta(conIndice, { ruta: "/consola" });
      expect(await screen.findByText("No tienes permiso para ver esta pantalla.")).toBeInTheDocument();
      expect(screen.queryByText(/^contenido/)).not.toBeInTheDocument();
    });
  });
});
