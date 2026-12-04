import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { BarraAccion, ContadorPendientes, PanelFirma, VisorEscaneo } from "./index";

describe("ContadorPendientes", () => {
  it("0 y 0 muestra Todo sincronizado", () => {
    render(<ContadorPendientes porSincronizar={0} rechazados={0} alActivar={() => {}} />);
    expect(screen.getByText("Todo sincronizado")).toBeInTheDocument();
  });
  it("3 pendientes sin rechazados", () => {
    render(<ContadorPendientes porSincronizar={3} rechazados={0} alActivar={() => {}} />);
    expect(screen.getByText("3 por sincronizar")).toBeInTheDocument();
    expect(screen.queryByText(/rechazados/)).toBeNull();
  });
  it("3 pendientes y 1 rechazado", () => {
    render(<ContadorPendientes porSincronizar={3} rechazados={1} alActivar={() => {}} />);
    expect(screen.getByText("3 por sincronizar")).toBeInTheDocument();
    expect(screen.getByText("1 rechazados")).toBeInTheDocument();
  });
  it("clic llama alActivar y mide 48 px", async () => {
    const alActivar = vi.fn();
    render(<ContadorPendientes porSincronizar={1} rechazados={0} alActivar={alActivar} />);
    const b = screen.getByTestId("contador-pendientes");
    expect(b.className).toContain("min-h-tactil-pwa");
    await userEvent.click(b);
    expect(alActivar).toHaveBeenCalledTimes(1);
  });
});

describe("BarraAccion", () => {
  it("pinta la secundaria antes que la principal y respeta la zona segura", () => {
    const { container } = render(
      <BarraAccion secundaria={<button type="button">Segundo</button>}>
        <button type="button">Principal</button>
      </BarraAccion>,
    );
    const botones = screen.getAllByRole("button");
    expect(botones[0]).toHaveTextContent("Segundo");
    expect(botones[1]).toHaveTextContent("Principal");
    expect((container.firstChild as HTMLElement).className).toContain("safe-area-inset-bottom");
  });
});

describe("VisorEscaneo", () => {
  it("muestra progreso, video en línea y resultado", () => {
    const { container } = render(
      <VisorEscaneo
        refVideo={() => {}}
        escaneados={8}
        total={10}
        textoProgreso="Escaneando paquetes"
        resultado={<p>Paquete leído</p>}
      />,
    );
    expect(screen.getByText("8 de 10")).toBeInTheDocument();
    const barra = screen.getByRole("progressbar");
    expect(barra).toHaveAttribute("aria-valuenow", "8");
    expect(barra).toHaveAttribute("aria-valuemax", "10");
    expect(screen.getByText("Paquete leído")).toBeInTheDocument();
    const video = container.querySelector("video") as HTMLVideoElement;
    expect(video.muted).toBe(true);
    expect(video.getAttribute("playsinline")).not.toBeNull();
  });
});

describe("PanelFirma", () => {
  it("lienzo de 200 y Borrar firma llama alBorrar", async () => {
    const alBorrar = vi.fn();
    const { container } = render(<PanelFirma refLienzo={() => {}} alBorrar={alBorrar} />);
    expect(container.querySelector("canvas")).toHaveAttribute("height", "200");
    await userEvent.click(screen.getByRole("button", { name: "Borrar firma" }));
    expect(alBorrar).toHaveBeenCalledTimes(1);
  });
  it("con error muestra role=alert", () => {
    render(<PanelFirma refLienzo={() => {}} alBorrar={() => {}} error="Falta la firma" />);
    expect(screen.getByRole("alert")).toHaveTextContent("Falta la firma");
  });
});
