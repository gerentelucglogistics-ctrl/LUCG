import "fake-indexeddb/auto";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";
import { CompuertaInstalacion } from "./CompuertaInstalacion";
import { capturarAvisoInstalacion, esIOS, estaInstalada, registrarPersistencia } from "./useInstalacion";

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1";
const MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15";
const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36";

/** Sombrea una propiedad de `navigator` (se quita en afterEach). */
function fijar(nombre: string, valor: unknown) {
  Object.defineProperty(window.navigator, nombre, { value: valor, configurable: true });
}

function avisoAndroid() {
  const evento = new Event("beforeinstallprompt", { cancelable: true });
  const prompt = vi.fn(async () => {});
  Object.assign(evento, { prompt, userChoice: Promise.resolve({ outcome: "accepted" }) });
  return { evento, prompt };
}

function montar() {
  return render(
    <CompuertaInstalacion>
      <p>Pantalla de ingreso</p>
    </CompuertaInstalacion>,
  );
}

let soltar: () => void = () => {};

beforeEach(() => {
  soltar = capturarAvisoInstalacion();
});

afterEach(() => {
  soltar();
  for (const nombre of ["userAgent", "platform", "maxTouchPoints", "standalone", "storage"]) {
    delete (window.navigator as unknown as Record<string, unknown>)[nombre];
  }
});

describe("detección de la plataforma (D-18)", () => {
  it("iPhone por userAgent; iPad con MacIntel y pantalla táctil también; un Mac no", () => {
    fijar("userAgent", IPHONE);
    expect(esIOS()).toBe(true);
    fijar("userAgent", MAC);
    fijar("platform", "MacIntel");
    fijar("maxTouchPoints", 5);
    expect(esIOS()).toBe(true);
    fijar("maxTouchPoints", 0);
    expect(esIOS()).toBe(false);
  });

  it("instalada con navigator.standalone", () => {
    expect(estaInstalada()).toBe(false);
    fijar("standalone", true);
    expect(estaInstalada()).toBe(true);
  });
});

describe("CompuertaInstalacion (D-18)", () => {
  it("iPhone sin instalar: «Instala la app para trabajar» con tres pasos y sin forma de seguir", () => {
    fijar("userAgent", IPHONE);
    montar();
    expect(screen.getByRole("heading", { name: "Instala la app para trabajar" })).toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
    expect(screen.getByText(/Agregar a inicio/)).toBeInTheDocument();
    expect(screen.getByText(/Abrir como app web/)).toBeInTheDocument();
    expect(screen.queryByText("Pantalla de ingreso")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("iPad (MacIntel con pantalla táctil) sin instalar se bloquea igual que el iPhone", () => {
    fijar("userAgent", MAC);
    fijar("platform", "MacIntel");
    fijar("maxTouchPoints", 5);
    montar();
    expect(screen.getByRole("heading", { name: "Instala la app para trabajar" })).toBeInTheDocument();
  });

  it("iPhone con la app instalada muestra la pantalla", () => {
    fijar("userAgent", IPHONE);
    fijar("standalone", true);
    montar();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
    expect(screen.queryByText("Instala la app para trabajar")).not.toBeInTheDocument();
  });

  it("Android: con beforeinstallprompt ofrece «Instalar» encima de la pantalla y prompt() se llama una vez", async () => {
    fijar("userAgent", ANDROID);
    montar();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
    const { evento, prompt } = avisoAndroid();
    act(() => {
      window.dispatchEvent(evento);
    });
    expect(evento.defaultPrevented).toBe(true);
    expect(screen.getByText("Instala la app en tu teléfono")).toBeInTheDocument();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Instalar" }));
    expect(prompt).toHaveBeenCalledTimes(1);
    // El evento ya se usó: no se ofrece otra vez «Instalar» con él.
    expect(screen.queryByRole("button", { name: "Instalar" })).not.toBeInTheDocument();
  });

  it("Android: appinstalled oculta la tarjeta", () => {
    fijar("userAgent", ANDROID);
    montar();
    act(() => {
      window.dispatchEvent(avisoAndroid().evento);
    });
    expect(screen.getByText("Instala la app en tu teléfono")).toBeInTheDocument();
    act(() => {
      window.dispatchEvent(new Event("appinstalled"));
    });
    expect(screen.queryByText("Instala la app en tu teléfono")).not.toBeInTheDocument();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
  });

  it("Android: «Ahora no» oculta la tarjeta sin bloquear", async () => {
    fijar("userAgent", ANDROID);
    montar();
    act(() => {
      window.dispatchEvent(avisoAndroid().evento);
    });
    await userEvent.click(screen.getByRole("button", { name: "Ahora no" }));
    expect(screen.queryByText("Instala la app en tu teléfono")).not.toBeInTheDocument();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
  });

  it("Android sin el aviso del navegador: instrucciones de menú, sin bloquear", () => {
    fijar("userAgent", ANDROID);
    montar();
    expect(screen.getByText("Instala la app en tu teléfono")).toBeInTheDocument();
    expect(screen.getByText(/menú del navegador/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Instalar" })).not.toBeInTheDocument();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
  });

  it("computador sin aviso del navegador: solo la pantalla", () => {
    montar();
    expect(screen.getByText("Pantalla de ingreso")).toBeInTheDocument();
    expect(screen.queryByText("Instala la app en tu teléfono")).not.toBeInTheDocument();
  });
});

describe("registrarPersistencia", () => {
  beforeEach(async () => {
    if (!db.isOpen()) await db.open();
    await db.meta.clear();
  });

  it.each([true, false])("guarda el resultado de persist() (%s) en meta.persistente", async (valor) => {
    fijar("storage", { persist: vi.fn(async () => valor) });
    expect(await registrarPersistencia()).toBe(valor);
    expect((await db.meta.get("persistente"))?.valor).toBe(valor);
  });

  it("sin persist() queda null", async () => {
    await db.meta.put({ clave: "persistente", valor: true });
    fijar("storage", {});
    expect(await registrarPersistencia()).toBeNull();
    expect((await db.meta.get("persistente"))?.valor ?? null).toBeNull();
  });
});
