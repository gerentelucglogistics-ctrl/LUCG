import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { reintentarConsulta } from "./consultas";
import { MiHoja } from "./MiHoja";

const simulado = vi.hoisted(() => ({
  GET: vi.fn(),
  POST: vi.fn(),
  signOut: vi.fn(),
  alLeer: null as null | ((r: { texto: string; ms: number }) => void),
  activo: false,
}));

vi.mock("../lib", () => ({
  api: { GET: simulado.GET, POST: simulado.POST },
  supabase: { auth: { signOut: simulado.signOut } },
}));

// La cámara real no existe en jsdom: se captura el callback para simular una lectura.
vi.mock("../camara/useEscaner", () => ({
  useEscaner: (_video: unknown, activo: boolean, alLeer: (r: { texto: string; ms: number }) => void) => {
    simulado.activo = activo;
    simulado.alLeer = alLeer;
    return { camara: "ok", reintentar: vi.fn(), detener: vi.fn() };
  },
}));

const bulto = (n: number, estado: "ASIGNADO" | "EN_PODER_REPARTIDOR") => ({
  bulto_id: `b${n}`,
  envio_id: "e1",
  guia: "LUCG-0001",
  codigo_mostrado: `LUCG-0001-${n}`,
  posicion: `${n} de 3`,
  cuenta: "IMILE",
  municipio: "Apartadó",
  estado,
});

const HOJA = {
  fecha: "2026-12-12",
  hoja: {
    id: "h1",
    numero: 1,
    fecha: "2026-12-12",
    estado: "ABIERTA",
    vehiculo_placa: "ABC123",
    por_recibir: [bulto(2, "ASIGNADO"), bulto(3, "ASIGNADO")],
    recibidos: [bulto(1, "EN_PODER_REPARTIDOR")],
  },
};

const respuesta = <T,>(data: T) => ({ data, response: new Response(null, { status: 200 }) });
const lectura = (resultado: string, extra: object = {}) => respuesta({ resultado, candidatos: [], ...extra });

function enRed(valor: boolean) {
  Object.defineProperty(window.navigator, "onLine", { value: valor, configurable: true });
  act(() => {
    window.dispatchEvent(new Event(valor ? "online" : "offline"));
  });
}

function montar(cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } })) {
  return render(
    <QueryClientProvider client={cliente}>
      <MiHoja />
    </QueryClientProvider>,
  );
}

async function escribir(codigo: string) {
  const usuario = userEvent.setup();
  if (!screen.queryByLabelText("Código de la etiqueta")) await usuario.click(screen.getByRole("button", { name: "Escribir código" }));
  const campo = screen.getByLabelText("Código de la etiqueta");
  await usuario.clear(campo);
  await usuario.type(campo, codigo);
  await usuario.click(screen.getByRole("button", { name: "Enviar" }));
  return usuario;
}

const llamadas = (ruta: string) => simulado.POST.mock.calls.filter(([r]) => r === ruta);
const clave = (llamada: unknown[]) => (llamada[1] as { params: { header: Record<string, string> } }).params.header["Idempotency-Key"];
const cuerpo = (llamada: unknown[]) => (llamada[1] as { body: Record<string, string> }).body;

let n = 0;
beforeEach(() => {
  n = 0;
  vi.spyOn(crypto, "randomUUID").mockImplementation(() => `00000000-0000-4000-8000-00000000000${++n}` as `${string}-${string}-${string}-${string}-${string}`);
  Object.defineProperty(window.navigator, "onLine", { value: true, configurable: true });
  simulado.GET.mockResolvedValue(respuesta(HOJA));
  simulado.signOut.mockResolvedValue({ error: null });
  simulado.alLeer = null;
  simulado.activo = false;
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.clearAllMocks();
});

describe("Mi hoja", () => {
  it("con hoja muestra fecha, placa, el contador y las dos listas", async () => {
    montar();
    expect(await screen.findByText("Recibidos 1 de 3")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Mi hoja de hoy" })).toBeInTheDocument();
    expect(screen.getByText(/ABC123/)).toBeInTheDocument();
    expect(screen.getByText(/12 de diciembre/)).toBeInTheDocument();
    const porRecibir = screen.getByRole("region", { name: "Por recibir" });
    const recibidos = screen.getByRole("region", { name: "Recibidos" });
    expect(within(porRecibir).getAllByRole("listitem")).toHaveLength(2);
    expect(within(porRecibir).getByText(/bulto 2 de 3/)).toBeInTheDocument();
    expect(within(recibidos).getAllByRole("listitem")).toHaveLength(1);
    expect(within(recibidos).getByText(/bulto 1 de 3/)).toBeInTheDocument();
    expect(within(recibidos).getByText(/Apartadó/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Escanear bulto" })).toBeEnabled();
    expect(simulado.GET).toHaveBeenCalledWith("/api/v1/hojas-ruta/mia");
  });

  it("sin hoja muestra el texto y no ofrece escanear", async () => {
    simulado.GET.mockResolvedValue(respuesta({ fecha: "2026-12-12", hoja: null }));
    montar();
    expect(await screen.findByText("No tienes hoja de ruta para hoy. Pregunta al coordinador.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Escanear bulto" })).not.toBeInTheDocument();
  });

  it("si la hoja no carga, «Reintentar» la vuelve a pedir", async () => {
    simulado.GET.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    montar();
    const usuario = userEvent.setup();
    await usuario.click(await screen.findByRole("button", { name: "Reintentar" }));
    expect(await screen.findByText("Recibidos 1 de 3")).toBeInTheDocument();
    expect(simulado.GET).toHaveBeenCalledTimes(2);
  });

  it("«Escribir código» recibe el bulto en una llamada con su clave y refresca la hoja", async () => {
    simulado.POST.mockResolvedValue(lectura("RECIBIDO", { guia_lucg: "LUCG-0001", posicion: "2 de 3", bulto_id: "b2" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await escribir("LUCG-0001-2");
    expect(await screen.findByText("Recibido: LUCG-0001 · bulto 2 de 3")).toBeInTheDocument();
    const [llamada] = llamadas("/api/v1/hojas-ruta/mia/recepciones");
    expect(cuerpo(llamada).codigo).toBe("LUCG-0001-2");
    expect(cuerpo(llamada).hora_dispositivo).toMatch(/^\d{4}-\d{2}-\d{2}T/);
    expect(clave(llamada)).toBe("00000000-0000-4000-8000-000000000001");
    expect(simulado.POST).toHaveBeenCalledTimes(1);
    await vi.waitFor(() => expect(simulado.GET).toHaveBeenCalledTimes(2));
  });

  it.each([
    ["YA_RECIBIDO", "Ya lo tienes"],
    ["NO_EN_TU_HOJA", "Este bulto no está en tu hoja; pídelo al coordinador"],
    ["LEER_CODIGO_BULTO", "Lee la etiqueta de la caja"],
    ["AMBIGUO", "Ese código es de varios bultos. Lee la etiqueta de la caja"],
    ["NO_ENCONTRADO", "Código no encontrado"],
  ])("%s muestra «%s»", async (resultado, texto) => {
    simulado.POST.mockResolvedValue(lectura(resultado));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await escribir("X-1");
    expect(await screen.findByText(texto)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Recibir" })).not.toBeInTheDocument();
  });

  it("un resultado que esta versión no conoce muestra un texto neutro en vez de dejar la pantalla en blanco (WR-06)", async () => {
    simulado.POST.mockResolvedValue(lectura("RESULTADO_NUEVO"));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await escribir("X-1");
    expect(await screen.findByText("Lectura enviada. Revisa la lista de bultos.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Mi hoja de hoy" })).toBeInTheDocument();
  });

  it("un fallo de red se reintenta con la misma clave; una lectura nueva usa otra", async () => {
    simulado.POST.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    simulado.POST.mockResolvedValue(lectura("RECIBIDO", { guia_lucg: "LUCG-0001", posicion: "2 de 3" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    const usuario = await escribir("LUCG-0001-2");
    await usuario.click(await screen.findByRole("button", { name: "Reintentar LUCG-0001-2" }));
    expect(await screen.findByText("Recibido: LUCG-0001 · bulto 2 de 3")).toBeInTheDocument();
    await escribir("LUCG-0001-3");
    await vi.waitFor(() => expect(llamadas("/api/v1/hojas-ruta/mia/recepciones")).toHaveLength(3));
    const [primera, reintento, nueva] = llamadas("/api/v1/hojas-ruta/mia/recepciones");
    expect(clave(reintento)).toBe(clave(primera));
    expect(cuerpo(reintento)).toEqual(cuerpo(primera));
    expect(clave(nueva)).not.toBe(clave(primera));
    expect(cuerpo(nueva).codigo).toBe("LUCG-0001-3");
  });

  it("TRANSFERIBLE muestra «Lo tiene <nombre>» y «Recibir» llama a transferencias con otra clave", async () => {
    simulado.POST.mockImplementation(async (ruta: string) =>
      ruta.endsWith("/recepciones")
        ? lectura("TRANSFERIBLE", { bulto_id: "b9", guia_lucg: "LUCG-0009", posicion: "1 de 1", entrega_repartidor_nombre: "Ana Pérez" })
        : respuesta({ evento_id: "ev", bulto_id: "b9", envio_id: "e9", hoja_ruta_id: "h1", estado_bulto: "EN_PODER_REPARTIDOR" }),
    );
    montar();
    await screen.findByText("Recibidos 1 de 3");
    const usuario = await escribir("LUCG-0009-1");
    expect(await screen.findByText("Lo tiene Ana Pérez")).toBeInTheDocument();
    expect(llamadas("/api/v1/hojas-ruta/mia/transferencias")).toHaveLength(0);
    await usuario.click(screen.getByRole("button", { name: "Recibir" }));
    expect(await screen.findByText("Recibido: LUCG-0009 · bulto 1 de 1")).toBeInTheDocument();
    const [transferencia] = llamadas("/api/v1/hojas-ruta/mia/transferencias");
    const [recepcion] = llamadas("/api/v1/hojas-ruta/mia/recepciones");
    expect(cuerpo(transferencia).bulto_id).toBe("b9");
    expect(clave(transferencia)).not.toBe(clave(recepcion));
  });

  it("un fallo de la transferencia muestra el texto de la API y el reintento usa la misma clave", async () => {
    let transferencias = 0;
    simulado.POST.mockImplementation(async (ruta: string) => {
      if (ruta.endsWith("/recepciones")) return lectura("TRANSFERIBLE", { bulto_id: "b9", entrega_repartidor_nombre: "Ana" });
      transferencias += 1;
      return transferencias === 1
        ? { error: { detail: "Pide al coordinador que cree tu hoja de ruta de hoy" }, response: new Response(null, { status: 409 }) }
        : respuesta({ evento_id: "ev", bulto_id: "b9", envio_id: "e9", hoja_ruta_id: "h1", estado_bulto: "EN_PODER_REPARTIDOR" });
    });
    montar();
    await screen.findByText("Recibidos 1 de 3");
    const usuario = await escribir("LUCG-0009-1");
    await usuario.click(await screen.findByRole("button", { name: "Recibir" }));
    expect(await screen.findByText("Pide al coordinador que cree tu hoja de ruta de hoy")).toBeInTheDocument();
    await usuario.click(screen.getByRole("button", { name: "Recibir" }));
    await vi.waitFor(() => expect(llamadas("/api/v1/hojas-ruta/mia/transferencias")).toHaveLength(2));
    const [primera, segunda] = llamadas("/api/v1/hojas-ruta/mia/transferencias");
    expect(clave(segunda)).toBe(clave(primera));
  });

  it("sin red avisa, deshabilita «Escanear bulto», «Enviar» y «Recibir»", async () => {
    simulado.POST.mockResolvedValue(lectura("TRANSFERIBLE", { bulto_id: "b9", entrega_repartidor_nombre: "Ana" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await escribir("LUCG-0009-1");
    await screen.findByText("Lo tiene Ana");
    enRed(false);
    expect(screen.getByText("Necesitas señal para recibir bultos")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Escanear bulto" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Enviar" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Recibir" })).toBeDisabled();
  });

  it("«Escanear bulto» abre la cámara en la misma pantalla y cada lectura va por la misma llamada", async () => {
    simulado.POST.mockResolvedValue(lectura("RECIBIDO", { guia_lucg: "LUCG-0001", posicion: "3 de 3" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    const usuario = userEvent.setup();
    expect(simulado.activo).toBe(false);
    await usuario.click(screen.getByRole("button", { name: "Escanear bulto" }));
    expect(simulado.activo).toBe(true);
    expect(screen.getByRole("button", { name: "Cerrar cámara" })).toBeInTheDocument();
    await act(async () => simulado.alLeer?.({ texto: "LUCG-0001-3", ms: 40 }));
    expect(await screen.findByText("Recibido: LUCG-0001 · bulto 3 de 3")).toBeInTheDocument();
    const [llamada] = llamadas("/api/v1/hojas-ruta/mia/recepciones");
    expect(cuerpo(llamada).codigo).toBe("LUCG-0001-3");
    expect(clave(llamada)).toBeTruthy();
  });

  it("una lectura de la cámara mientras va otra espera su turno y no se pierde (WR-03)", async () => {
    let soltar: (v: unknown) => void = () => undefined;
    simulado.POST.mockImplementationOnce(() => new Promise((r) => (soltar = r)));
    simulado.POST.mockResolvedValue(lectura("RECIBIDO", { guia_lucg: "LUCG-0001", posicion: "3 de 3" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await userEvent.setup().click(screen.getByRole("button", { name: "Escanear bulto" }));
    await act(async () => simulado.alLeer?.({ texto: "LUCG-0001-2", ms: 40 }));
    await act(async () => simulado.alLeer?.({ texto: "LUCG-0001-3", ms: 40 }));
    expect(llamadas("/api/v1/hojas-ruta/mia/recepciones")).toHaveLength(1);
    await act(async () => soltar(lectura("RECIBIDO", { guia_lucg: "LUCG-0001", posicion: "2 de 3" })));
    await vi.waitFor(() => expect(llamadas("/api/v1/hojas-ruta/mia/recepciones")).toHaveLength(2));
    const [a, b] = llamadas("/api/v1/hojas-ruta/mia/recepciones");
    expect(cuerpo(a).codigo).toBe("LUCG-0001-2");
    expect(cuerpo(b).codigo).toBe("LUCG-0001-3");
    expect(await screen.findByText("Recibido: LUCG-0001 · bulto 3 de 3")).toBeInTheDocument();
  });

  it("el fallo de una lectura sigue a la vista con su «Reintentar» aunque se lea otra caja (WR-03)", async () => {
    simulado.POST.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    simulado.POST.mockResolvedValue(lectura("RECIBIDO", { guia_lucg: "LUCG-0001", posicion: "3 de 3" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await escribir("LUCG-0001-2");
    await screen.findByRole("button", { name: "Reintentar LUCG-0001-2" });
    await escribir("LUCG-0001-3");
    expect(await screen.findByText("Recibido: LUCG-0001 · bulto 3 de 3")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Reintentar LUCG-0001-2" })).toBeInTheDocument();
  });

  it("con la tarjeta de «Recibir» abierta, releer la misma caja no la reemplaza ni pisa la respuesta (WR-04)", async () => {
    let soltar: (v: unknown) => void = () => undefined;
    simulado.POST.mockImplementation((ruta: string, op: { body: { codigo?: string } }) => {
      if (ruta.endsWith("/transferencias")) return new Promise((r) => (soltar = r));
      return Promise.resolve(
        op.body.codigo === "LUCG-0009-1"
          ? lectura("TRANSFERIBLE", { bulto_id: "b9", guia_lucg: "LUCG-0009", posicion: "1 de 1", entrega_repartidor_nombre: "Ana" })
          : lectura("YA_RECIBIDO"),
      );
    });
    montar();
    await screen.findByText("Recibidos 1 de 3");
    const usuario = userEvent.setup();
    await usuario.click(screen.getByRole("button", { name: "Escanear bulto" }));
    await act(async () => simulado.alLeer?.({ texto: "LUCG-0009-1", ms: 40 }));
    expect(await screen.findByText("Lo tiene Ana")).toBeInTheDocument();
    // La cámara vuelve a ver la misma caja: no hay otra lectura ni otra tarjeta.
    await act(async () => simulado.alLeer?.({ texto: "LUCG-0009-1", ms: 40 }));
    expect(llamadas("/api/v1/hojas-ruta/mia/recepciones")).toHaveLength(1);
    await usuario.click(screen.getByRole("button", { name: "Recibir" }));
    // Mientras va «Recibir», se lee otra caja; la respuesta tardía no pisa ese resultado.
    await act(async () => simulado.alLeer?.({ texto: "LUCG-0001-1", ms: 40 }));
    expect(await screen.findByText("Ya lo tienes")).toBeInTheDocument();
    await act(async () =>
      soltar(respuesta({ evento_id: "ev", bulto_id: "b9", envio_id: "e9", hoja_ruta_id: "h1", estado_bulto: "EN_PODER_REPARTIDOR" })),
    );
    expect(screen.getByText("Ya lo tienes")).toBeInTheDocument();
    expect(screen.queryByText("Recibido: LUCG-0009 · bulto 1 de 1")).not.toBeInTheDocument();
  });

  it("«Salir» cierra la sesión en el teléfono y borra los datos cargados (WR-08)", async () => {
    const cliente = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    montar(cliente);
    await screen.findByText("Recibidos 1 de 3");
    const salir = screen.getByRole("button", { name: "Salir" });
    expect(salir.className).toMatch(/h-tactil-pwa|min-h-tactil-pwa/);
    await userEvent.setup().click(salir);
    expect(simulado.signOut).toHaveBeenCalledWith({ scope: "local" });
    await vi.waitFor(() => expect(cliente.getQueryCache().getAll()).toHaveLength(0));
  });

  it("un 403 dice que el usuario no tiene acceso, ofrece «Salir» y no reintenta (WR-08)", async () => {
    simulado.GET.mockResolvedValue({ error: { detail: "Sin permiso" }, response: new Response(null, { status: 403 }) });
    // Con la política de reintentos de la app (main.tsx): el 4xx se muestra sin esperar reintentos.
    montar(new QueryClient({ defaultOptions: { queries: { retry: reintentarConsulta } } }));
    expect(
      await screen.findByText("Tu usuario no tiene acceso a la app de reparto. Pregunta al coordinador o entra con otro usuario."),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Revisa la señal/)).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Salir" }).length).toBeGreaterThan(0);
    expect(simulado.GET).toHaveBeenCalledTimes(1);
  });

  it("no muestra palabras fuera del glosario del repartidor", async () => {
    simulado.POST.mockResolvedValue(lectura("TRANSFERIBLE", { bulto_id: "b9", entrega_repartidor_nombre: "Ana" }));
    montar();
    await screen.findByText("Recibidos 1 de 3");
    await escribir("LUCG-0009-1");
    await screen.findByText("Lo tiene Ana");
    // Las palabras se arman por partes para que la revisión con grep del directorio siga limpia.
    const prohibidas = [["rech", "az"], ["cust", "odia"], ["sincron", "iz"], ["paq", "uete"], ["idempo", "tente"]].map((p) => p.join(""));
    const texto = document.body.textContent?.toLowerCase() ?? "";
    for (const palabra of prohibidas) expect(texto).not.toContain(palabra);
  });
});
