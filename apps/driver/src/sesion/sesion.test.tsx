import { AuthError, AuthRetryableFetchError } from "@supabase/supabase-js";
import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Guardia } from "./Guardia";
import { Ingreso } from "./Ingreso";
import { haySesionGuardada, useSesion } from "./useSesion";

const simulado = vi.hoisted(() => ({
  getSession: vi.fn(),
  onAuthStateChange: vi.fn(),
  signInWithPassword: vi.fn(),
  signOut: vi.fn(),
  GET: vi.fn(),
}));

vi.mock("../lib", () => ({
  supabase: {
    auth: {
      getSession: simulado.getSession,
      onAuthStateChange: simulado.onAuthStateChange,
      signInWithPassword: simulado.signInWithPassword,
      signOut: simulado.signOut,
    },
  },
  api: { GET: simulado.GET },
}));

const SESION = { access_token: "t", user: { id: "u1" } };

function enRed(valor: boolean) {
  Object.defineProperty(window.navigator, "onLine", { value: valor, configurable: true });
}

function montar(ruta: string) {
  return render(
    <MemoryRouter initialEntries={[ruta]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <Routes>
        <Route path="/ingreso" element={<Ingreso />} />
        <Route
          path="/"
          element={
            <Guardia>
              <p>Mi hoja</p>
            </Guardia>
          }
        />
      </Routes>
    </MemoryRouter>,
  );
}

async function entrar() {
  const usuario = userEvent.setup();
  await usuario.type(screen.getByLabelText("Correo"), "repartidor@lucg.co");
  await usuario.type(screen.getByLabelText("Contraseña"), "secreta");
  await usuario.click(screen.getByRole("button", { name: "Entrar" }));
}

beforeEach(() => {
  enRed(true);
  simulado.getSession.mockResolvedValue({ data: { session: null } });
  simulado.onAuthStateChange.mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } });
  simulado.signOut.mockResolvedValue({ error: null });
});

afterEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
});

const CLAVE_SESION = "sb-proyecto-auth-token";
const sinRed = () => new AuthRetryableFetchError("Failed to fetch", 0);

/** Devuelve la función que Supabase llamaría en cada cambio de sesión. */
function oyenteDeSesion(): (evento: string, sesion: unknown) => void {
  return simulado.onAuthStateChange.mock.calls[0][0];
}

describe("Sesión sin red (D-03)", () => {
  it("haySesionGuardada solo reconoce la clave sb-<ref>-auth-token", () => {
    expect(haySesionGuardada()).toBe(false);
    localStorage.setItem("lucg.dispositivo_id", "d1");
    expect(haySesionGuardada()).toBe(false);
    localStorage.setItem(CLAVE_SESION, "{}");
    expect(haySesionGuardada()).toBe(true);
  });

  it("sin red y con la sesión guardada queda en sin-red y la guardia deja pasar", async () => {
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: sinRed() });
    montar("/");
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    const { result } = renderHook(() => useSesion());
    await waitFor(() => expect(result.current.estado).toBe("sin-red"));
  });

  it("sin red al abrir y con la sesión guardada pasa a sin-red sin esperar los reintentos de Supabase", async () => {
    // Con el token vencido y sin red, getSession reintenta el refresco ~30 s antes de responder (D-03).
    enRed(false);
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockReturnValue(new Promise(() => {}));
    montar("/");
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    const { result } = renderHook(() => useSesion());
    expect(result.current.estado).toBe("sin-red");
  });

  it("sin red al abrir, si getSession trae la sesión (token vigente) pasa a con-sesion", async () => {
    enRed(false);
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockResolvedValue({ data: { session: SESION } });
    const { result } = renderHook(() => useSesion());
    await waitFor(() => expect(result.current.estado).toBe("con-sesion"));
  });

  it("sin red al abrir y sin sesión guardada espera a getSession y va al ingreso", async () => {
    enRed(false);
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: sinRed() });
    const { result } = renderHook(() => useSesion());
    expect(result.current.estado).toBe("cargando");
    await waitFor(() => expect(result.current.estado).toBe("sin-sesion"));
  });

  it("sin red y sin sesión guardada va al ingreso", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: sinRed() });
    const { result } = renderHook(() => useSesion());
    await waitFor(() => expect(result.current.estado).toBe("sin-sesion"));
  });

  it("un error que no es de red va al ingreso aunque haya sesión guardada", async () => {
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: new AuthError("Invalid Refresh Token", 400) });
    montar("/");
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
  });

  it("en sin-red, un SIGNED_OUT con la sesión aún guardada no cambia el estado", async () => {
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: sinRed() });
    const { result } = renderHook(() => useSesion());
    await waitFor(() => expect(result.current.estado).toBe("sin-red"));
    act(() => oyenteDeSesion()("SIGNED_OUT", null));
    expect(result.current.estado).toBe("sin-red");
  });

  it("en sin-red, un SIGNED_OUT tras borrar la sesión guardada va a sin-sesion", async () => {
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: sinRed() });
    const { result } = renderHook(() => useSesion());
    await waitFor(() => expect(result.current.estado).toBe("sin-red"));
    localStorage.removeItem(CLAVE_SESION);
    act(() => oyenteDeSesion()("SIGNED_OUT", null));
    expect(result.current.estado).toBe("sin-sesion");
  });

  it("un INITIAL_SESSION sin sesión antes de getSession no adelanta el ingreso", async () => {
    localStorage.setItem(CLAVE_SESION, "{}");
    let resolver: (v: unknown) => void = () => {};
    simulado.getSession.mockReturnValue(new Promise((r) => (resolver = r)));
    const { result } = renderHook(() => useSesion());
    act(() => oyenteDeSesion()("INITIAL_SESSION", null));
    expect(result.current.estado).toBe("cargando");
    await act(async () => resolver({ data: { session: null }, error: sinRed() }));
    expect(result.current.estado).toBe("sin-red");
  });

  it("en sin-red, un SIGNED_IN con sesión pasa a con-sesion", async () => {
    localStorage.setItem(CLAVE_SESION, "{}");
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: sinRed() });
    const { result } = renderHook(() => useSesion());
    await waitFor(() => expect(result.current.estado).toBe("sin-red"));
    act(() => oyenteDeSesion()("SIGNED_IN", SESION));
    expect(result.current).toEqual({ estado: "con-sesion", sesion: SESION });
  });
});

describe("Guardia", () => {
  it("sin sesión redirige a /ingreso", async () => {
    montar("/");
    expect(await screen.findByRole("button", { name: "Entrar" })).toBeInTheDocument();
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
  });

  it("con sesión muestra sus hijos", async () => {
    simulado.getSession.mockResolvedValue({ data: { session: SESION } });
    montar("/");
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
  });
});

describe("Ingreso del repartidor", () => {
  it("con credenciales válidas y rol repartidor entra a /", async () => {
    simulado.signInWithPassword.mockImplementation(async () => {
      simulado.getSession.mockResolvedValue({ data: { session: SESION } });
      return { data: { session: SESION }, error: null };
    });
    simulado.GET.mockResolvedValue({ data: { roles: ["repartidor"] }, error: undefined });
    montar("/ingreso");
    await entrar();
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(simulado.signInWithPassword).toHaveBeenCalledWith({ email: "repartidor@lucg.co", password: "secreta" });
    expect(simulado.GET).toHaveBeenCalledWith("/api/v1/yo");
    expect(simulado.signOut).not.toHaveBeenCalled();
  });

  it("con credenciales inválidas muestra «Correo o contraseña incorrectos»", async () => {
    simulado.signInWithPassword.mockResolvedValue({ data: { session: null }, error: { message: "Invalid login" } });
    montar("/ingreso");
    await entrar();
    expect(await screen.findByText("Correo o contraseña incorrectos")).toBeInTheDocument();
    expect(simulado.GET).not.toHaveBeenCalled();
  });

  it("un usuario sin rol repartidor ve «Esta app es para repartidores» y se cierra su sesión", async () => {
    simulado.signInWithPassword.mockResolvedValue({ data: { session: SESION }, error: null });
    simulado.GET.mockResolvedValue({ data: { roles: ["operador_bodega"] }, error: undefined });
    montar("/ingreso");
    await entrar();
    expect(await screen.findByText("Esta app es para repartidores")).toBeInTheDocument();
    expect(simulado.signOut).toHaveBeenCalledOnce();
    // Local: borra la sesión del teléfono aunque el servidor no responda (WR-07).
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
  });

  it("si /yo falla tras entrar, cierra la sesión y pide intentar de nuevo", async () => {
    simulado.signInWithPassword.mockResolvedValue({ data: { session: SESION }, error: null });
    simulado.GET.mockRejectedValue(new TypeError("Failed to fetch"));
    montar("/ingreso");
    await entrar();
    expect(await screen.findByText("No pudimos iniciar sesión. Intenta de nuevo.")).toBeInTheDocument();
    expect(simulado.signOut).toHaveBeenCalledOnce();
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
  });

  it("sin red, «Entrar» está deshabilitado y pide señal", async () => {
    enRed(false);
    montar("/ingreso");
    expect(screen.getByText("Necesitas señal para iniciar sesión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Entrar" })).toBeDisabled();
  });
});
