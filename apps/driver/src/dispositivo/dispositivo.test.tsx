import "fake-indexeddb/auto";
import { AuthRetryableFetchError } from "@supabase/supabase-js";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { db } from "../db";
import { CompuertaTelefono } from "./CompuertaTelefono";
import { textoDesactivado } from "./Revocado";

const simulado = vi.hoisted(() => ({
  getSession: vi.fn(),
  signOut: vi.fn(),
  GET: vi.fn(),
  POST: vi.fn(),
  asegurarUsuario: vi.fn(),
  borrarDatosLocales: vi.fn(),
  leerRutaActual: vi.fn(),
  iniciarDisparadores: vi.fn(),
  parar: vi.fn(),
  contadores: { porSincronizar: 0, rechazados: 0, rechazadosNoVistos: 0, deOtroUsuario: 0, fotosDeOtroUsuario: 0, masAntiguo: null, alertaDosHoras: false, fotos: 0, fotosRechazadas: 0 },
}));

vi.mock("../lib", () => ({
  supabase: {
    auth: {
      getSession: simulado.getSession,
      onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
      signOut: simulado.signOut,
    },
  },
  api: { GET: simulado.GET, POST: simulado.POST },
}));
vi.mock("../cola/ruta", () => ({
  asegurarUsuario: simulado.asegurarUsuario,
  borrarDatosLocales: simulado.borrarDatosLocales,
  leerRutaActual: simulado.leerRutaActual,
}));
vi.mock("../cola/sync", () => ({ iniciarDisparadores: simulado.iniciarDisparadores }));
vi.mock("../cola/contadores", () => ({
  useContadoresCola: () => simulado.contadores,
  useEnLinea: () => navigator.onLine,
}));
vi.mock("../cola/dispositivo", () => ({
  datosDispositivo: async () => ({ modelo: "Pixel 7", sistema: "Android 14", navegador: "Chrome 131" }),
}));

type Autorizacion = { estado: "BORRADOR" | "PENDIENTE" | "ACEPTADA"; texto_codigo: string; version: string | null };
const BORRADOR: Autorizacion = { estado: "BORRADOR", texto_codigo: "AUTORIZACION_REPARTIDOR", version: null };
const PENDIENTE: Autorizacion = { estado: "PENDIENTE", texto_codigo: "AUTORIZACION_REPARTIDOR", version: "borrador-0.4" };
const SESION = { access_token: "t", user: { id: "u1" } };

const ok = (data: unknown, status = 200) => ({ data, response: new Response(null, { status }) });
const fallo = (status: number, title: string, extra?: unknown) => ({
  error: { title, detail: "detalle", extra },
  response: new Response(null, { status }),
});

/** GET /dispositivos/mio responde con este estado. */
function mio(estado: "ACTIVO" | "REVOCADO" | "NO_REGISTRADO", autorizacion: Autorizacion = BORRADOR, motivo_revocacion: string | null = null) {
  simulado.GET.mockImplementation(async () => ok({ estado, motivo_revocacion, autorizacion }));
}

function enRed(valor: boolean) {
  Object.defineProperty(window.navigator, "onLine", { value: valor, configurable: true });
}

function montar() {
  const cliente = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(
    <QueryClientProvider client={cliente}>
      <CompuertaTelefono>
        <p>Mi hoja</p>
      </CompuertaTelefono>
    </QueryClientProvider>,
  );
}

const rutas = () => simulado.POST.mock.calls.map((c) => c[0]);

beforeEach(async () => {
  enRed(true);
  if (!db.isOpen()) await db.open();
  await db.meta.clear();
  await db.meta.put({ clave: "persistente", valor: true });
  Object.assign(simulado.contadores, { porSincronizar: 0, rechazadosNoVistos: 0, deOtroUsuario: 0, fotosDeOtroUsuario: 0, fotos: 0, fotosRechazadas: 0 });
  simulado.getSession.mockResolvedValue({ data: { session: SESION } });
  simulado.signOut.mockResolvedValue({ error: null });
  simulado.asegurarUsuario.mockResolvedValue(undefined);
  simulado.borrarDatosLocales.mockResolvedValue(undefined);
  simulado.leerRutaActual.mockResolvedValue(undefined);
  simulado.iniciarDisparadores.mockReturnValue(simulado.parar);
  simulado.POST.mockImplementation(async (ruta: string) =>
    ruta === "/api/v1/dispositivos" ? ok({ id: "d1", estado: "ACTIVO", registrado_en: "2026-12-16T12:00:00Z" }, 201) : ok({ id: "a1" }, 201),
  );
});

afterEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
});

describe("registro del teléfono (D-01, D-05)", () => {
  it("borrador: muestra aviso y autorización marcados, el GPS y los datos del teléfono; registra solo con POST /dispositivos", async () => {
    mio("NO_REGISTRADO");
    montar();
    expect(await screen.findByRole("heading", { name: "Registrar este teléfono" })).toBeInTheDocument();
    expect(screen.getAllByText("Borrador, pendiente de validación")).toHaveLength(2);
    expect(screen.getAllByText(/GPS/).length).toBeGreaterThan(0);
    expect(await screen.findByText("Pixel 7")).toBeInTheDocument();
    expect(screen.getByText("Android 14")).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(simulado.iniciarDisparadores).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: "Registrar este teléfono" }));
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(rutas()).toEqual(["/api/v1/dispositivos"]);
    const [, opciones] = simulado.POST.mock.calls[0];
    expect(opciones.body).toMatchObject({ instalada: false, almacenamiento_persistente: true, modelo: "Pixel 7", sistema: "Android 14" });
    expect(opciones.params.header["Idempotency-Key"]).toEqual(expect.any(String));
    await waitFor(() => expect(simulado.iniciarDisparadores).toHaveBeenCalled());
  });

  it("versión publicada que la app tiene: la casilla es obligatoria y se acepta antes de registrar", async () => {
    mio("NO_REGISTRADO", PENDIENTE);
    montar();
    const registrar = await screen.findByRole("button", { name: "Registrar este teléfono" });
    expect(screen.queryByText("Borrador, pendiente de validación")).not.toBeInTheDocument();
    expect(registrar).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "Autorizo el tratamiento de mis datos" }));
    expect(registrar).toBeEnabled();
    await userEvent.click(registrar);
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(rutas()).toEqual(["/api/v1/aceptaciones-legales", "/api/v1/dispositivos"]);
    expect(simulado.POST.mock.calls[0][1].body).toMatchObject({ texto_codigo: "AUTORIZACION_REPARTIDOR", version: "borrador-0.4" });
  });

  it("versión publicada que la app no tiene: «Actualiza la app para ver el texto nuevo» y no registra", async () => {
    mio("NO_REGISTRADO", { ...PENDIENTE, version: "9.9" });
    montar();
    expect(await screen.findByText("Actualiza la app para ver el texto nuevo")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar este teléfono" })).not.toBeInTheDocument();
  });

  it("409 AUTORIZACION_REQUERIDA vuelve a pedir la casilla", async () => {
    mio("NO_REGISTRADO");
    simulado.POST.mockResolvedValueOnce(fallo(409, "AUTORIZACION_REQUERIDA", { texto_codigo: "AUTORIZACION_REPARTIDOR", version: "borrador-0.4" }));
    montar();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar este teléfono" }));
    expect(await screen.findByRole("checkbox", { name: "Autorizo el tratamiento de mis datos" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Registrar este teléfono" })).toBeDisabled();
  });

  it("409 SESION_REVOCADA: «Este ingreso ya no sirve» y «Ingresar de nuevo» cierra la sesión local", async () => {
    mio("NO_REGISTRADO");
    simulado.POST.mockResolvedValueOnce(fallo(409, "SESION_REVOCADA"));
    montar();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar este teléfono" }));
    expect(await screen.findByText("Este ingreso ya no sirve. Vuelve a ingresar con tu clave.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ingresar de nuevo" }));
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
    expect(simulado.borrarDatosLocales).not.toHaveBeenCalled();
  });

  it("409 SESION_REVOCADA con la cola por subir: dice cuántas quedan y que suben al volver a ingresar (CR-01)", async () => {
    Object.assign(simulado.contadores, { porSincronizar: 2, rechazadosNoVistos: 1 });
    mio("NO_REGISTRADO");
    simulado.POST.mockResolvedValueOnce(fallo(409, "SESION_REVOCADA"));
    montar();
    await userEvent.click(await screen.findByRole("button", { name: "Registrar este teléfono" }));
    expect(
      await screen.findByText("Tienes 3 recepciones sin subir. Se suben cuando vuelvas a ingresar con tu usuario en este teléfono."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ingresar de nuevo" })).toBeInTheDocument();
  });

  it("ningún texto de la pantalla habla de subordinación, jefe ni horario obligatorio (PR-11)", async () => {
    mio("NO_REGISTRADO");
    montar();
    await screen.findByRole("heading", { name: "Registrar este teléfono" });
    expect(document.body.textContent).not.toMatch(/subordinaci|jefe|horario obligatorio/i);
  });
});

describe("teléfono desactivado (D-02)", () => {
  it.each([
    ["COORDINADOR", "Este teléfono fue desactivado por el coordinador."],
    ["REEMPLAZADO", "Ingresaste en otro teléfono. Este quedó desactivado."],
    [null, "Este teléfono quedó desactivado."],
  ] as const)("textoDesactivado(%s)", (motivo, texto) => {
    expect(textoDesactivado(motivo)).toBe(texto);
  });

  it("con pendientes: «Subiendo 2 pendientes…» y nada se borra", async () => {
    simulado.contadores.porSincronizar = 2;
    mio("REVOCADO", BORRADOR, "COORDINADOR");
    montar();
    expect(await screen.findByText("Este teléfono fue desactivado por el coordinador.")).toBeInTheDocument();
    expect(screen.getByText("Subiendo 2 pendientes…")).toBeInTheDocument();
    expect(simulado.borrarDatosLocales).not.toHaveBeenCalled();
    await waitFor(() => expect(simulado.iniciarDisparadores).toHaveBeenCalled());
  });

  it("con fotos de entregas por subir: espera a que suban y nada se borra (WR-05)", async () => {
    simulado.contadores.fotos = 3;
    mio("REVOCADO", BORRADOR, "COORDINADOR");
    montar();
    expect(await screen.findByText("Subiendo 3 pendientes…")).toBeInTheDocument();
    expect(simulado.borrarDatosLocales).not.toHaveBeenCalled();
  });

  it("con la cola vacía: borra los datos locales y ofrece «Ingresar de nuevo»", async () => {
    mio("REVOCADO", BORRADOR, "REEMPLAZADO");
    montar();
    expect(await screen.findByText("Ingresaste en otro teléfono. Este quedó desactivado.")).toBeInTheDocument();
    expect(await screen.findByText("Ya puedes ingresar en otro teléfono")).toBeInTheDocument();
    expect(simulado.borrarDatosLocales).toHaveBeenCalledWith({ conservarTelefono: true });
    await userEvent.click(screen.getByRole("button", { name: "Ingresar de nuevo" }));
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
  });

  it("con rechazos sin ver (WR-03): muestra «No se pudo subir», no borra hasta «Entendido» y después borra", async () => {
    await db.eventos_pendientes.clear();
    await db.meta.put({ clave: "usuario_id", valor: "u1" });
    await db.eventos_pendientes.add({
      id: "r1",
      usuario_id: "u1",
      tipo: "CUSTODIA_REPARTIDOR",
      fecha: "2026-12-16",
      seq: 1,
      hora_dispositivo: "2026-12-16T15:00:00Z",
      payload: { bulto_id: "b1" },
      guia: "LUCG000000120",
      codigo_mostrado: "LUCG000000120-01",
      estado: "rechazado",
      motivo: "TELEFONO_DESACTIVADO",
      visto: false,
      intentos: 1,
    });
    simulado.contadores.rechazadosNoVistos = 1;
    mio("REVOCADO", BORRADOR, "COORDINADOR");
    const vista = montar();
    expect(await screen.findByRole("heading", { name: "No se pudo subir" })).toBeInTheDocument();
    expect(await screen.findByText("LUCG000000120")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ingresar de nuevo" })).not.toBeInTheDocument();
    expect(simulado.borrarDatosLocales).not.toHaveBeenCalled();

    await userEvent.click(screen.getByRole("button", { name: /Entendido/ }));
    await waitFor(async () => expect((await db.eventos_pendientes.get("r1"))?.visto).toBe(true));
    // El contador real cambia con liveQuery; aquí se simula su nuevo valor.
    simulado.contadores = { ...simulado.contadores, rechazadosNoVistos: 0 };
    vista.rerender(
      <QueryClientProvider client={new QueryClient()}>
        <CompuertaTelefono>
          <p>Mi hoja</p>
        </CompuertaTelefono>
      </QueryClientProvider>,
    );
    expect(await screen.findByText("Ya puedes ingresar en otro teléfono")).toBeInTheDocument();
    expect(simulado.borrarDatosLocales).toHaveBeenCalledWith({ conservarTelefono: true });
  });
});

describe("compuerta del teléfono (D-03)", () => {
  it("ACTIVO: la app, con el usuario fijado, los disparadores y el aviso de recepciones de otra persona", async () => {
    simulado.contadores.deOtroUsuario = 2;
    mio("ACTIVO");
    montar();
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(
      screen.getByText("Hay 2 recepciones de otra persona guardadas en este teléfono. Quedan esperando a que esa persona vuelva a ingresar aquí."),
    ).toBeInTheDocument();
    expect(simulado.asegurarUsuario).toHaveBeenCalledWith("u1");
    await waitFor(() => expect(simulado.iniciarDisparadores).toHaveBeenCalled());
  });

  it("ACTIVO: avisa las fotos de entregas de otra persona que esperan a su dueño (WR-05)", async () => {
    simulado.contadores.fotosDeOtroUsuario = 2;
    mio("ACTIVO");
    montar();
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(
      screen.getByText("Hay 2 fotos de entregas de otra persona sin subir. Suben cuando esa persona vuelva a ingresar aquí."),
    ).toBeInTheDocument();
  });

  it("si asegurarUsuario falla (WR-04): no muestra la app ni sincroniza; «Reintentar» vuelve a intentarlo", async () => {
    await db.meta.put({ clave: "telefono", valor: "ACTIVO" });
    simulado.asegurarUsuario.mockRejectedValueOnce(new Error("DatabaseClosedError"));
    mio("ACTIVO");
    montar();
    expect(await screen.findByText("No pudimos preparar el teléfono para tu usuario. Toca «Reintentar».")).toBeInTheDocument();
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
    expect(simulado.iniciarDisparadores).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(simulado.asegurarUsuario).toHaveBeenCalledTimes(2);
  });

  it("mientras asegurarUsuario no termina (WR-04): no muestra la app aunque haya un ACTIVO guardado", async () => {
    await db.meta.put({ clave: "telefono", valor: "ACTIVO" });
    let terminar = () => {};
    simulado.asegurarUsuario.mockImplementationOnce(() => new Promise<void>((r) => (terminar = r)));
    mio("ACTIVO");
    montar();
    expect(await screen.findByRole("status", { name: "Cargando" })).toBeInTheDocument();
    await waitFor(() => expect(simulado.asegurarUsuario).toHaveBeenCalled());
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
    expect(simulado.iniciarDisparadores).not.toHaveBeenCalled();
    terminar();
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
  });

  it("sin red con el token vencido (sin-red): no llama asegurarUsuario y sigue con el estado guardado", async () => {
    enRed(false);
    localStorage.setItem("sb-proyecto-auth-token", "{}");
    simulado.getSession.mockResolvedValue({ data: { session: null }, error: new AuthRetryableFetchError("Failed to fetch", 0) });
    simulado.GET.mockRejectedValue(new TypeError("Failed to fetch"));
    await db.meta.put({ clave: "telefono", valor: "ACTIVO" });
    montar();
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
    expect(simulado.asegurarUsuario).not.toHaveBeenCalled();
  });

  it("sin red, sin estado guardado y sin ruta: «Conéctate para registrar este teléfono»", async () => {
    enRed(false);
    simulado.GET.mockRejectedValue(new TypeError("Failed to fetch"));
    montar();
    expect(await screen.findByText("Conéctate para registrar este teléfono")).toBeInTheDocument();
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
  });

  it("403 (usuario sin acceso a reparto): el texto de 3.1 con «Salir», aunque haya un ACTIVO guardado y una ruta (WR-08)", async () => {
    await db.meta.put({ clave: "telefono", valor: "ACTIVO" });
    simulado.leerRutaActual.mockResolvedValue({ fecha: "2026-12-16" });
    simulado.GET.mockResolvedValue(fallo(403, "SIN_PERMISO"));
    montar();
    expect(
      await screen.findByText("Tu usuario no tiene acceso a la app de reparto. Pregunta al coordinador o entra con otro usuario."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Mi hoja")).not.toBeInTheDocument();
    expect(screen.queryByText(/Reintentar/)).not.toBeInTheDocument();
    expect(simulado.iniciarDisparadores).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Salir" }));
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
    // El 403 no se guarda: sin red, el teléfono sigue con su estado guardado.
    expect((await db.meta.get("telefono"))?.valor).toBe("ACTIVO");
  });

  it("sin red, sin estado guardado pero con una ruta guardada: la app sigue", async () => {
    enRed(false);
    simulado.GET.mockRejectedValue(new TypeError("Failed to fetch"));
    simulado.leerRutaActual.mockResolvedValue({ fecha: "2026-12-16" });
    montar();
    expect(await screen.findByText("Mi hoja")).toBeInTheDocument();
  });
});
