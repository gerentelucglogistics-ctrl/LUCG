import { render, renderHook, screen, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Aviso, AvisoSinConexion, BandaPrototipo, EstadoLista, InsigniaEstado, Tarjeta, useEstadoDemo } from "./index";

describe("Aviso", () => {
  it("error usa role=alert y borde izquierdo", () => {
    render(<Aviso tipo="error">Algo falló</Aviso>);
    const a = screen.getByRole("alert");
    expect(a).toHaveTextContent("Algo falló");
    expect(a.className).toContain("border-l-4");
    expect(a.className).toContain("border-estado-error");
  });
  it.each(["info", "ok", "alerta"] as const)("%s usa role=status", (tipo) => {
    render(<Aviso tipo={tipo}>Texto</Aviso>);
    expect(screen.getByRole("status")).toHaveTextContent("Texto");
  });
  it("muestra la acción", () => {
    render(
      <Aviso tipo="info" accion={<button type="button">Deshacer</button>}>
        Quitado
      </Aviso>,
    );
    expect(screen.getByRole("button", { name: "Deshacer" })).toBeInTheDocument();
  });
  it("AvisoSinConexion es un status", () => {
    render(<AvisoSinConexion>Sin conexión</AvisoSinConexion>);
    expect(screen.getByRole("status")).toHaveTextContent("Sin conexión");
  });
});

describe("EstadoLista", () => {
  it("cargando pinta esqueletos y texto para lector", () => {
    const { container } = render(<EstadoLista estado="cargando" forma="tarjetas" />);
    expect(screen.getByText("Cargando…")).toHaveClass("sr-only");
    expect(container.querySelectorAll("[data-esqueleto]").length).toBeGreaterThan(0);
  });
  it("vacio pinta título e instrucción", () => {
    render(<EstadoLista estado="vacio" titulo="Sin envíos" instruccion="Importa un archivo para empezar." />);
    expect(screen.getByText("Sin envíos")).toBeInTheDocument();
    expect(screen.getByText("Importa un archivo para empezar.")).toBeInTheDocument();
  });
  it("error pinta mensaje y Reintentar llama alReintentar", async () => {
    const alReintentar = vi.fn();
    render(<EstadoLista estado="error" mensaje="No pudimos cargar." alReintentar={alReintentar} />);
    expect(screen.getByRole("alert")).toHaveTextContent("No pudimos cargar.");
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(alReintentar).toHaveBeenCalledTimes(1);
  });
  it("sin-conexion pinta el mensaje", () => {
    render(<EstadoLista estado="sin-conexion" mensaje="Sin conexión por ahora." />);
    expect(screen.getByText("Sin conexión por ahora.")).toBeInTheDocument();
  });
});

describe("Tarjeta", () => {
  it("usa tokens de tarjeta", () => {
    render(<Tarjeta>Contenido</Tarjeta>);
    expect(screen.getByText("Contenido").className).toContain("rounded-tarjeta");
  });
});

describe("InsigniaEstado", () => {
  it("aplica los colores del grupo y muestra el nombre recibido", () => {
    render(<InsigniaEstado nombre="Entregado" grupo="entregados" />);
    const i = screen.getByText("Entregado");
    expect(i.className).toContain("bg-grupo-entregados-fondo");
    expect(i.className).toContain("text-grupo-entregados");
  });
});

describe("BandaPrototipo y useEstadoDemo", () => {
  afterEach(() => {
    window.history.replaceState(null, "", "/");
  });
  it("tiene marca, texto y selector con 5 opciones", () => {
    const { container } = render(<BandaPrototipo />);
    expect(container.querySelector('[data-prototipo="lucg"]')).not.toBeNull();
    expect(screen.getByText("Prototipo · datos de prueba")).toBeInTheDocument();
    expect(screen.getByLabelText("Ver estado").querySelectorAll("option")).toHaveLength(5);
  });
  it("elegir Error deja ?demo=error y el hook lo devuelve", async () => {
    const { result } = renderHook(() => useEstadoDemo());
    expect(result.current).toBe("normal");
    render(<BandaPrototipo />);
    await userEvent.selectOptions(screen.getByLabelText("Ver estado"), "Error");
    expect(window.location.search).toContain("demo=error");
    expect(result.current).toBe("error");
  });
  it("un valor desconocido en la URL cae a normal", () => {
    window.history.replaceState(null, "", "/?demo=<script>");
    const { result } = renderHook(() => useEstadoDemo());
    expect(result.current).toBe("normal");
    act(() => {
      window.history.replaceState(null, "", "/?demo=vacio");
      window.dispatchEvent(new PopStateEvent("popstate"));
    });
    expect(result.current).toBe("vacio");
  });
});
