import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { PropsTabla } from "./index";
import { CargaArchivo, HojaLateral, LineaEventos, ListaVerificacion, Paginador, Pestanas, SelectorCuenta, Tabla, TarjetaIndicador } from "./index";

type Fila = { guia: string; bultos: number };
const filas: Fila[] = [
  { guia: "G-1", bultos: 2 },
  { guia: "G-2", bultos: 5 },
];
const columnas = [
  { clave: "guia", titulo: "Guía", celda: (f: Fila) => f.guia },
  { clave: "bultos", titulo: "Bultos", numerica: true, celda: (f: Fila) => String(f.bultos) },
];

describe("Tabla", () => {
  it("renderiza tabla accesible y lista de tarjetas responsive", () => {
    const { container } = render(
      <Tabla columnas={columnas} filas={filas} claveFila={(f) => f.guia} etiqueta="Envíos pendientes" />,
    );
    const tabla = screen.getByRole("table");
    expect(tabla.className).toContain("hidden");
    expect(tabla.className).toContain("md:table");
    expect(within(tabla).getByText("Envíos pendientes").className).toContain("sr-only");
    const encabezado = within(tabla).getByRole("columnheader", { name: "Bultos" });
    expect(encabezado.className).toContain("bg-paper");
    expect(encabezado.className).toContain("text-muted");
    expect(encabezado.className).toContain("font-bold");
    expect(within(tabla).getByRole("cell", { name: "5" }).className).toContain("tabular-nums");
    expect(container.querySelector("ul.md\\:hidden")).not.toBeNull();
  });

  it("filas activables con clic y Enter", async () => {
    const alActivar = vi.fn();
    render(
      <Tabla columnas={columnas} filas={filas} claveFila={(f) => f.guia} etiqueta="Envíos" alActivarFila={alActivar} />,
    );
    const fila = within(screen.getByRole("table")).getAllByRole("row")[1] as HTMLElement;
    expect(fila).toHaveAttribute("tabindex", "0");
    expect(fila.className).toContain("min-h-tactil");
    await userEvent.click(fila);
    expect(alActivar).toHaveBeenLastCalledWith(filas[0]);
    fila.focus();
    await userEvent.keyboard("{Enter}");
    expect(alActivar).toHaveBeenCalledTimes(2);
  });
});

describe("Tabla con subtítulo y desplazable", () => {
  const conSubtitulo = [columnas[0]!, { ...columnas[1]!, subtitulo: "por envío" }];
  const pintar = (props: Partial<PropsTabla<Fila>> = {}) =>
    render(<Tabla columnas={columnas} filas={filas} claveFila={(f) => f.guia} etiqueta="Envíos" {...props} />);

  it("el subtítulo sale bajo el título en la tabla y en las tarjetas de móvil", () => {
    pintar({ columnas: conSubtitulo });
    const enTabla = within(screen.getByRole("table")).getByText("por envío");
    expect(enTabla.closest("th")).toHaveTextContent("Bultos");
    for (const clase of ["block", "text-sm", "font-normal", "text-muted"]) expect(enTabla.className).toContain(clase);
    expect(within(screen.getByRole("list")).getAllByText("por envío")).toHaveLength(filas.length);
  });

  it("desplazable: región con nombre y foco, y primera columna fija con fondo opaco", () => {
    pintar({ desplazable: true, anchoMinimo: "min-w-[76rem]", alActivarFila: () => {} });
    const region = screen.getByRole("region", { name: "Envíos" });
    expect(region).toHaveAttribute("tabindex", "0");
    for (const clase of ["hidden", "md:block", "overflow-x-auto", "focus-visible:outline-foco"]) {
      expect(region.className).toContain(clase);
    }
    const tabla = within(region).getByRole("table");
    expect(tabla.className).toContain("min-w-[76rem]");
    const [titulo, otroTitulo] = within(tabla).getAllByRole("columnheader");
    expect(titulo!.className).toContain("sticky left-0");
    expect(titulo!.className).toContain("bg-paper");
    expect(otroTitulo!.className).not.toContain("sticky");
    const [celda, otraCelda] = within(tabla).getAllByRole("cell");
    expect(celda!.className).toContain("sticky left-0");
    // La tabla va sobre el fondo de la página (paper): la celda fija no puede pintarse de otro color.
    expect(celda!.className).toContain("bg-paper");
    expect(celda!.className).not.toContain("bg-white");
    expect(otraCelda!.className).not.toContain("sticky");
  });

  it("sin la prop, el marcado no cambia", () => {
    const { container } = pintar();
    expect(screen.queryByRole("region")).not.toBeInTheDocument();
    expect(container.firstElementChild?.tagName).toBe("TABLE");
    expect(container.innerHTML).not.toContain("sticky");
  });
});

/** Clic que dice si el componente canceló la navegación; después la cancela, porque jsdom no navega. */
function pulsar(elemento: Element, evento?: object) {
  let cancelado = false;
  const alFinal = (e: Event) => {
    cancelado = e.defaultPrevented;
    e.preventDefault();
  };
  window.addEventListener("click", alFinal);
  fireEvent.click(elemento, evento);
  window.removeEventListener("click", alFinal);
  return cancelado;
}

describe("TarjetaIndicador con href, alActivar y nivel", () => {
  const conLosDos = () => {
    const alActivar = vi.fn();
    render(<TarjetaIndicador etiqueta="Vencidos" cifra="12" href="/vencidos" alActivar={alActivar} />);
    return { alActivar, enlace: screen.getByRole("link", { name: "Vencidos, 12" }) };
  };

  it("es un enlace y el clic normal navega sin recargar", () => {
    const { alActivar, enlace } = conLosDos();
    expect(enlace).toHaveAttribute("href", "/vencidos");
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(pulsar(enlace)).toBe(true);
    expect(alActivar).toHaveBeenCalledTimes(1);
  });

  it.each([{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }])(
    "con %o deja actuar al navegador",
    (evento) => {
      const { alActivar, enlace } = conLosDos();
      expect(pulsar(enlace, evento)).toBe(false);
      expect(alActivar).not.toHaveBeenCalled();
    },
  );

  it("con un solo de los dos, como antes", () => {
    const alActivar = vi.fn();
    render(
      <>
        <TarjetaIndicador etiqueta="Enlace" cifra="1" href="/x" />
        <TarjetaIndicador etiqueta="Botón" cifra="2" alActivar={alActivar} />
      </>,
    );
    expect(pulsar(screen.getByRole("link"))).toBe(false);
    fireEvent.click(screen.getByRole("button"));
    expect(alActivar).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("link")).not.toHaveAttribute("aria-label");
    expect(screen.getByRole("button")).not.toHaveAttribute("aria-label");
  });

  it.each([
    ["alerta", "border-l-estado-alerta"],
    ["error", "border-l-estado-error"],
  ] as const)("nivel %s: borde izquierdo, ícono decorativo y nombre con comas", (nivel, borde) => {
    render(
      <TarjetaIndicador etiqueta="Vencidos" cifra="12" detalle="3 sin asignar" href="/v" nivel={nivel} />,
    );
    const enlace = screen.getByRole("link", { name: "Vencidos, 12, 3 sin asignar" });
    expect(enlace.className).toContain("border-l-4");
    expect(enlace.className).toContain(borde);
    expect(enlace.className).toContain("border-line");
    expect(enlace.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("sin nivel no hay borde de color ni ícono", () => {
    const { container } = render(<TarjetaIndicador etiqueta="En ruta" cifra="0" />);
    expect(container.innerHTML).not.toContain("border-l-4");
    expect(container.querySelector("svg")).toBeNull();
  });
});

describe("Pestanas", () => {
  it("marca la activa y avisa el cambio", async () => {
    const alCambiar = vi.fn();
    render(
      <Pestanas
        valor="a"
        alCambiar={alCambiar}
        pestanas={[
          { valor: "a", titulo: "Pendientes", contenido: <p>uno</p> },
          { valor: "b", titulo: "Confirmadas", contenido: <p>dos</p> },
        ]}
      />,
    );
    const activa = screen.getByRole("tab", { name: "Pendientes" });
    expect(activa).toHaveAttribute("aria-selected", "true");
    expect(activa.className).toContain("border-navy-900");
    await userEvent.click(screen.getByRole("tab", { name: "Confirmadas" }));
    expect(alCambiar).toHaveBeenCalledWith("b");
  });
});

describe("HojaLateral", () => {
  it("abierta es un diálogo con título y botón de cierre", async () => {
    const alCambiar = vi.fn();
    render(
      <HojaLateral abierta alCambiarAbierta={alCambiar} titulo="Menú">
        <nav>contenido</nav>
      </HojaLateral>,
    );
    expect(screen.getByRole("dialog", { name: "Menú" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cerrar menú" }));
    expect(alCambiar).toHaveBeenCalledWith(false);
  });
});

describe("LineaEventos", () => {
  it("muestra los eventos en el orden recibido", () => {
    render(
      <LineaEventos
        eventos={[
          { id: "2", nombre: "Entregado", fecha: "3 dic, 10:00", actor: "Ana", codigo: "ENTREGADO", grupo: "entregados" },
          { id: "1", nombre: "Recibido", fecha: "2 dic, 08:00", actor: "Luis", custodia: "Bodega", codigo: "RECIBIDO", grupo: "en-inventario" },
        ]}
      />,
    );
    const items = screen.getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(within(items[0] as HTMLElement).getByText("Entregado")).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByText("ENTREGADO")).toBeInTheDocument();
    expect(within(items[0] as HTMLElement).getByText("Ana")).toBeInTheDocument();
    expect(within(items[1] as HTMLElement).getByText("Luis · Bodega")).toBeInTheDocument();
  });
});

describe("CargaArchivo", () => {
  it("entrega el archivo elegido y acepta solo .xlsx", async () => {
    const alElegir = vi.fn();
    render(<CargaArchivo alElegir={alElegir} />);
    const entrada = screen.getByLabelText("Archivo de IMILE");
    expect(entrada).toHaveAttribute("accept", ".xlsx");
    const archivo = new File(["x"], "llegada.xlsx");
    await userEvent.upload(entrada, archivo);
    expect(alElegir).toHaveBeenCalledWith(archivo);
  });

  it("deshabilitado muestra el motivo y no entrega nada", () => {
    const alElegir = vi.fn();
    render(<CargaArchivo alElegir={alElegir} deshabilitado motivoDeshabilitado="Sin conexión" />);
    expect(screen.getByText("Sin conexión")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Seleccionar archivo" })).toBeDisabled();
  });
});

describe("SelectorCuenta", () => {
  const cuentas = [
    { id: "c1", nombre: "IMILE", contratoVigente: true },
    { id: "c2", nombre: "Tienda", contratoVigente: false },
  ];

  it("muestra la cuenta elegida y llama alCambiar con otra", async () => {
    const alCambiar = vi.fn();
    render(<SelectorCuenta cuentas={cuentas} valor="c1" alCambiar={alCambiar} />);
    const selector = screen.getByLabelText("Cuenta");
    expect(selector).toHaveTextContent("IMILE");
    await userEvent.click(selector);
    await userEvent.click(await screen.findByRole("option", { name: /Tienda/ }));
    expect(alCambiar).toHaveBeenCalledWith("c2");
  });

  it("marca la cuenta sin contrato vigente", async () => {
    render(<SelectorCuenta cuentas={cuentas} valor="c2" alCambiar={() => {}} />);
    expect(screen.getByLabelText("Cuenta")).toHaveTextContent("Tienda (sin contrato vigente)");
  });
});

describe("Paginador", () => {
  it("muestra el rango y pagina hacia ambos lados con controles de 44 px", async () => {
    const alCambiar = vi.fn();
    render(<Paginador total={120} limite={50} posicion={50} alCambiar={alCambiar} />);
    expect(screen.getByText("51–100 de 120")).toBeInTheDocument();
    const anterior = screen.getByRole("button", { name: "Anterior" });
    const siguiente = screen.getByRole("button", { name: "Siguiente" });
    expect(anterior.className).toContain("min-h-tactil");
    expect(siguiente.className).toContain("min-h-tactil");
    await userEvent.click(siguiente);
    expect(alCambiar).toHaveBeenLastCalledWith(100);
    await userEvent.click(anterior);
    expect(alCambiar).toHaveBeenLastCalledWith(0);
  });

  it("en la última página Siguiente está deshabilitado y en la primera, Anterior", () => {
    const { rerender } = render(<Paginador total={120} limite={50} posicion={100} alCambiar={() => {}} />);
    expect(screen.getByText("101–120 de 120")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Siguiente" })).toBeDisabled();
    rerender(<Paginador total={120} limite={50} posicion={0} alCambiar={() => {}} />);
    expect(screen.getByRole("button", { name: "Anterior" })).toBeDisabled();
  });

  it("sin resultados muestra 0–0 de 0", () => {
    render(<Paginador total={0} limite={50} posicion={0} alCambiar={() => {}} />);
    expect(screen.getByText("0–0 de 0")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Siguiente" })).toBeDisabled();
  });
});

describe("ListaVerificacion", () => {
  it("marca cumplidos y pendientes con icono y texto para lectores de pantalla", () => {
    render(
      <ListaVerificacion
        items={[
          { clave: "a", texto: "Sin importaciones en curso", cumplido: true, bloquea: true },
          { clave: "b", texto: "Mes terminado", cumplido: true, bloquea: true },
          { clave: "c", texto: "Hay 3 DA pendientes", cumplido: false, bloquea: true, detalle: "Cuenta E2E" },
          { clave: "d", texto: "Entregas sin tarifa", cumplido: false, bloquea: false },
        ]}
      />,
    );
    const lista = screen.getByRole("list", { name: "Verificación previa" });
    expect(within(lista).getAllByRole("listitem")).toHaveLength(4);
    expect(within(lista).getAllByText("Cumplido:", { exact: false })).toHaveLength(2);
    expect(within(lista).getAllByText("Pendiente:", { exact: false })).toHaveLength(2);
    expect(within(lista).getAllByText("Cumplido:", { exact: false })[0]!.className).toContain("sr-only");
    expect(within(lista).getByText("Cuenta E2E")).toBeInTheDocument();
    // Solo el pendiente que bloquea lleva la marca visible.
    expect(within(lista).getAllByText("Bloquea el cierre")).toHaveLength(1);
    expect(lista.querySelectorAll("svg[aria-hidden='true']")).toHaveLength(4);
  });

  it("con `textoBloqueo`, el pendiente que bloquea dice ese texto", () => {
    render(
      <ListaVerificacion
        textoBloqueo="Bloquea la confirmación"
        items={[{ clave: "a", texto: "El mes aún no termina", cumplido: false, bloquea: true }]}
      />,
    );
    expect(screen.getByText("Bloquea la confirmación")).toBeInTheDocument();
    expect(screen.queryByText("Bloquea el cierre")).not.toBeInTheDocument();
  });
});
