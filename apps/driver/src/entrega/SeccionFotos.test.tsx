import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SeccionFotos } from "./SeccionFotos";

const comprimir = vi.fn();
vi.mock("../cola/fotos", () => ({
  comprimir: (...a: unknown[]) => comprimir(...a),
  textoMarca: (guia: string, fecha: Date) => `${guia} @ ${fecha.toISOString()}`,
}));

const AHORA = new Date("2026-12-17T15:00:00Z");

function Envoltorio({ inicial = [], guardar }: { inicial?: ArrayBuffer[]; guardar: () => Promise<void> }) {
  const [fotos, setFotos] = useState<ArrayBuffer[]>(inicial);
  return <SeccionFotos guia="LUCG-1" fotos={fotos} onCambio={setFotos} guardarBorrador={guardar} />;
}

const entrada = () => screen.getByTestId("entrada-foto") as HTMLInputElement;
const archivo = (lastModified: number) => new File([new Uint8Array([1, 2, 3])], "foto.jpg", { type: "image/jpeg", lastModified });

async function elegir(f: File) {
  await act(async () => {
    fireEvent.change(entrada(), { target: { files: [f] } });
  });
}

describe("SeccionFotos (D-11, R45)", () => {
  let clic: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(AHORA);
    comprimir.mockReset().mockResolvedValue(new ArrayBuffer(10));
    clic = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => {});
    globalThis.URL.createObjectURL = vi.fn(() => "blob:x");
    globalThis.URL.revokeObjectURL = vi.fn();
  });
  afterEach(() => {
    vi.useRealTimers();
    clic.mockRestore();
  });

  it("el primer toque muestra la guía sin abrir la cámara; al confirmar guarda el borrador y abre la cámara", async () => {
    const guardar = vi.fn().mockResolvedValue(undefined);
    render(<Envoltorio guardar={guardar} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    expect(screen.getByText(/Sin rostros ni documentos/)).toBeInTheDocument();
    expect(clic).not.toHaveBeenCalled();
    expect(guardar).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Entendido, tomar foto" }));
    expect(guardar).toHaveBeenCalledTimes(1);
    expect(clic).toHaveBeenCalledTimes(1);
    // La guía se ve una sola vez.
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    expect(clic).toHaveBeenCalledTimes(2);
  });

  it("muestra el texto de guía que le pasa la pantalla (novedad, 3.4 D-02)", async () => {
    render(<SeccionFotos guia="LUCG-1" fotos={[]} onCambio={vi.fn()} guardarBorrador={vi.fn()} textoGuia="Toma la fachada o la puerta, sin rostros ni documentos." />);
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    expect(screen.getByText("Toma la fachada o la puerta, sin rostros ni documentos.")).toBeInTheDocument();
    expect(screen.queryByText(/Fotografía el bulto y la puerta/)).not.toBeInTheDocument();
  });

  it("el input solo abre la cámara trasera", () => {
    render(<Envoltorio guardar={vi.fn().mockResolvedValue(undefined)} />);
    expect(entrada()).toHaveAttribute("accept", "image/*");
    expect(entrada()).toHaveAttribute("capture", "environment");
  });

  it("con 3 fotos el botón queda deshabilitado con «Máximo 3 fotos»", () => {
    render(<Envoltorio inicial={[new ArrayBuffer(1), new ArrayBuffer(2), new ArrayBuffer(3)]} guardar={vi.fn()} />);
    expect(screen.getByRole("button", { name: /Máximo 3 fotos/ })).toBeDisabled();
    expect(screen.queryByRole("button", { name: "Tomar foto" })).not.toBeInTheDocument();
  });

  it("rechaza una foto con lastModified 5 minutos antes del toque", async () => {
    render(<Envoltorio guardar={vi.fn().mockResolvedValue(undefined)} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    await userEvent.click(screen.getByRole("button", { name: "Entendido, tomar foto" }));
    await elegir(archivo(AHORA.getTime() - 5 * 60 * 1000));
    expect(screen.getByText(/Toma la foto con la cámara/)).toBeInTheDocument();
    expect(comprimir).not.toHaveBeenCalled();
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
  });

  it("una foto válida se comprime con la marca (guía + hora del toque) y aparece su miniatura", async () => {
    render(<Envoltorio guardar={vi.fn().mockResolvedValue(undefined)} />);
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    await userEvent.click(screen.getByRole("button", { name: "Entendido, tomar foto" }));
    await elegir(archivo(AHORA.getTime() - 10_000));
    expect(comprimir).toHaveBeenCalledWith(expect.any(File), `LUCG-1 @ ${AHORA.toISOString()}`);
    expect(await screen.findByRole("img", { name: "Foto 1" })).toBeInTheDocument();
    expect(screen.getByText("1 foto")).toBeInTheDocument();
  });

  it("«Quitar foto» la retira y «Deshacer» la devuelve", async () => {
    render(<Envoltorio inicial={[new ArrayBuffer(4)]} guardar={vi.fn()} />);
    await userEvent.click(screen.getByRole("button", { name: "Quitar foto" }));
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByText("Foto quitada")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Deshacer" }));
    expect(await screen.findByRole("img", { name: "Foto 1" })).toBeInTheDocument();
  });

  it("si la compresión falla avisa y no agrega la foto", async () => {
    comprimir.mockRejectedValue(new Error("FOTO_MUY_GRANDE"));
    render(<Envoltorio inicial={[new ArrayBuffer(4)]} guardar={vi.fn().mockResolvedValue(undefined)} />);
    // Con fotos ya tomadas (borrador recuperado) la guía no se repite.
    await userEvent.click(screen.getByRole("button", { name: "Tomar foto" }));
    expect(clic).toHaveBeenCalledTimes(1);
    await elegir(archivo(AHORA.getTime()));
    expect(screen.getByText(/No pudimos procesar la foto/)).toBeInTheDocument();
    expect(screen.getByText("1 foto")).toBeInTheDocument();
  });
});
