import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import fuente from "./DialogosRutas.tsx?raw";
import {
  DialogoCambiarVehiculo,
  DialogoFaltante,
  DialogoMover,
  DialogoNuevaHoja,
  DialogoRegreso,
  DialogoSalida,
  type HojaDialogo,
} from "./DialogosRutas";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    POST: (...a: unknown[]) => POST(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
  },
  supabase: {},
}));

const ok = (data: unknown) => ({ data, response: new Response() });
const problema = (status: number, title: string, extra?: object) => ({
  error: { title, extra },
  response: new Response(null, { status }),
});
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

const REPARTIDORES = [
  { id: "r1", nombre: "Ana Ruiz", activo: true },
  { id: "r2", nombre: "Luis Mora", activo: true },
  { id: "r3", nombre: "Inactivo", activo: false },
];
const VEHICULO = (id: string, placa: string, conductores: object[] = []) => ({ id, placa, tipo: "Moto", conductores });
const VEHICULOS = [
  VEHICULO("v1", "ABC12D", [{ repartidor_id: "r1", nombre: "Ana Ruiz", por_defecto: true }]),
  VEHICULO("v2", "XYZ34E"),
];
const HOJA = {
  id: "h1",
  numero: 7,
  estado: "ABIERTA",
  vehiculo_id: "v1",
  vehiculo_placa: "ABC12D",
  avisos: [],
} satisfies HojaDialogo;

function responder() {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/repartidores") return ok(REPARTIDORES);
    if (ruta === "/api/v1/vehiculos") return ok(VEHICULOS);
    return ok({});
  });
}

const llamadas = (fn: typeof POST, ruta: string) => fn.mock.calls.filter((c) => c[0] === ruta).map((c) => c[1]);
const boton = (nombre: string) => screen.getByRole("button", { name: nombre });

async function elegir(etiqueta: string, opcion: string) {
  const dialogo = screen.getByRole("dialog");
  await waitFor(() => expect(within(dialogo).getByRole("combobox", { name: etiqueta })).toBeEnabled());
  await userEvent.click(within(dialogo).getByRole("combobox", { name: etiqueta }));
  await userEvent.click(await screen.findByRole("option", { name: opcion }));
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
  act(() => onlineManager.setOnline(true));
});

afterEach(() => {
  act(() => onlineManager.setOnline(true));
});

const CREAR = "/api/v1/hojas-ruta";

describe("DialogoNuevaHoja", () => {
  const abrir = () => {
    const alCrear = vi.fn();
    renderConConsulta(<DialogoNuevaHoja fecha="2026-12-12" abierto alCerrar={vi.fn()} alCrear={alCrear} />);
    return { alCrear };
  };

  it("preselecciona el vehículo por defecto, no lo manda si no se toca y abre la hoja creada", async () => {
    responder();
    POST.mockResolvedValue(ok({ id: "h9", numero: 9, avisos: [] }));
    const { alCrear } = abrir();
    await elegir("Repartidor", "Ana Ruiz");
    expect(screen.queryByRole("option", { name: "Inactivo" })).not.toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Vehículo" })).toHaveTextContent("ABC12D · Moto");
    expect(screen.getByLabelText("Fecha")).toHaveValue("2026-12-12");
    await userEvent.click(boton("Crear hoja"));

    await waitFor(() => expect(alCrear).toHaveBeenCalledWith("h9"));
    const [opciones] = llamadas(POST, CREAR);
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toEqual({ repartidor_id: "r1", fecha: "2026-12-12", vehiculo_id: null });
  });

  it("VEHICULO_NO_APTO muestra cada motivo como requisito legal y deja cambiar el vehículo con otra clave", async () => {
    responder();
    POST.mockResolvedValueOnce(problema(409, "VEHICULO_NO_APTO", { motivos: ["SOAT_VENCIDO", "LICENCIA_CATEGORIA"] }));
    POST.mockResolvedValueOnce(ok({ id: "h9", numero: 9, avisos: [] }));
    const { alCrear } = abrir();
    await elegir("Repartidor", "Ana Ruiz");
    await userEvent.click(boton("Crear hoja"));

    expect(await screen.findByText("SOAT vencido · Requisito legal")).toBeInTheDocument();
    expect(screen.getByText("La categoría de la licencia no corresponde al vehículo · Requisito legal")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(alCrear).not.toHaveBeenCalled();

    await elegir("Vehículo", "XYZ34E · Moto");
    expect(screen.queryByText("SOAT vencido · Requisito legal")).not.toBeInTheDocument();
    await userEvent.click(boton("Crear hoja"));
    await waitFor(() => expect(alCrear).toHaveBeenCalledWith("h9"));
    const [primera, segunda] = llamadas(POST, CREAR);
    expect(segunda.body.vehiculo_id).toBe("v2");
    // Otro vehículo es otra intención: otra clave (WR-02).
    expect(segunda.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(segunda.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("tras un fallo de red reintenta los mismos datos con la misma clave y datos cambiados con otra (WR-02)", async () => {
    responder();
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockResolvedValueOnce(problema(422, "IDEMPOTENCY_KEY_REUTILIZADA"));
    abrir();
    await elegir("Repartidor", "Ana Ruiz");
    await userEvent.click(boton("Crear hoja"));
    await screen.findByText(/No pudimos crear la hoja/);
    await userEvent.click(boton("Crear hoja"));
    await waitFor(() => expect(llamadas(POST, CREAR)).toHaveLength(2));
    const fecha = screen.getByLabelText("Fecha");
    await userEvent.clear(fecha);
    await userEvent.type(fecha, "2026-12-13");
    await userEvent.click(boton("Crear hoja"));
    await waitFor(() => expect(llamadas(POST, CREAR)).toHaveLength(3));
    const [a, b, c] = llamadas(POST, CREAR).map((o) => o.params.header["Idempotency-Key"]);
    expect(b).toBe(a);
    expect(c).not.toBe(a);
    expect(llamadas(POST, CREAR)[2].body.fecha).toBe("2026-12-13");
    expect(await screen.findByText(/Un intento anterior con otros datos pudo quedar guardado/)).toBeInTheDocument();
  });

  it("con aviso de la API lo muestra antes de abrir la hoja", async () => {
    responder();
    POST.mockResolvedValue(ok({ id: "h9", numero: 9, avisos: [{ codigo: "RTM_POR_VENCER" }] }));
    const { alCrear } = abrir();
    await elegir("Repartidor", "Ana Ruiz");
    await userEvent.click(boton("Crear hoja"));

    expect(await screen.findByText("Revisión técnico-mecánica por vencer")).toBeInTheDocument();
    expect(alCrear).not.toHaveBeenCalled();
    await userEvent.click(boton("Abrir la hoja"));
    expect(alCrear).toHaveBeenCalledWith("h9");
  });

  it("HOJA_YA_EXISTE ofrece abrir la hoja existente", async () => {
    responder();
    POST.mockResolvedValue(problema(409, "HOJA_YA_EXISTE", { hoja_ruta_id: "h-vieja" }));
    const { alCrear } = abrir();
    await elegir("Repartidor", "Luis Mora");
    await userEvent.click(boton("Crear hoja"));

    expect(await screen.findByText("El repartidor ya tiene una hoja de ruta para esa fecha.")).toBeInTheDocument();
    await userEvent.click(boton("Abrir la hoja existente"));
    expect(alCrear).toHaveBeenCalledWith("h-vieja");
  });

  it("una apertura nueva genera otra Idempotency-Key", async () => {
    responder();
    POST.mockResolvedValue(problema(409, "HOJA_YA_EXISTE", { hoja_ruta_id: "h-vieja" }));
    function Reabrir() {
      const [abierto, setAbierto] = useState(true);
      return (
        <>
          <button onClick={() => setAbierto(true)}>Abrir</button>
          <DialogoNuevaHoja fecha="2026-12-12" abierto={abierto} alCerrar={() => setAbierto(false)} alCrear={vi.fn()} />
        </>
      );
    }
    renderConConsulta(<Reabrir />);
    await elegir("Repartidor", "Ana Ruiz");
    await userEvent.click(boton("Crear hoja"));
    await screen.findByText("El repartidor ya tiene una hoja de ruta para esa fecha.");
    await userEvent.click(boton("Cancelar"));
    await userEvent.click(boton("Abrir"));
    await elegir("Repartidor", "Ana Ruiz");
    await userEvent.click(boton("Crear hoja"));
    await waitFor(() => expect(llamadas(POST, CREAR)).toHaveLength(2));
    const [primera, segunda] = llamadas(POST, CREAR);
    expect(segunda.params.header["Idempotency-Key"]).not.toBe(primera.params.header["Idempotency-Key"]);
  });

  it("sin red el botón principal queda deshabilitado", async () => {
    responder();
    abrir();
    await elegir("Repartidor", "Ana Ruiz");
    expect(boton("Crear hoja")).toBeEnabled();
    act(() => onlineManager.setOnline(false));
    expect(boton("Crear hoja")).toBeDisabled();
    expect(screen.getByText(/necesitan conexión/)).toBeInTheDocument();
  });
});

describe("DialogoCambiarVehiculo", () => {
  it("muestra los motivos de VEHICULO_NO_APTO y cambia con la cabecera de idempotencia", async () => {
    responder();
    PATCH.mockResolvedValueOnce(problema(409, "VEHICULO_NO_APTO", { motivos: ["RTM_VENCIDO"] }));
    PATCH.mockResolvedValueOnce(ok({ ...HOJA, vehiculo_id: "v2", vehiculo_placa: "XYZ34E", avisos: [] }));
    const alCerrar = vi.fn();
    renderConConsulta(<DialogoCambiarVehiculo hoja={HOJA} abierto alCerrar={alCerrar} />);
    await elegir("Vehículo nuevo", "XYZ34E · Moto");
    expect(screen.queryByRole("option", { name: "ABC12D · Moto" })).not.toBeInTheDocument();
    await userEvent.click(boton("Cambiar vehículo"));

    expect(await screen.findByText("Revisión técnico-mecánica vencida · Requisito legal")).toBeInTheDocument();
    await userEvent.click(boton("Cambiar vehículo"));
    await waitFor(() => expect(alCerrar).toHaveBeenCalled());
    const [opciones] = llamadas(PATCH, "/api/v1/hojas-ruta/{hoja_id}/vehiculo");
    expect(opciones.params.path.hoja_id).toBe("h1");
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toEqual({ vehiculo_id: "v2" });
  });

  it("una hoja en curso no ofrece cambiar el vehículo", () => {
    responder();
    renderConConsulta(<DialogoCambiarVehiculo hoja={{ ...HOJA, estado: "EN_CURSO" }} abierto alCerrar={vi.fn()} />);
    expect(screen.getByText(/ya no está abierta/)).toBeInTheDocument();
    expect(boton("Cambiar vehículo")).toBeDisabled();
  });
});

const SALIDA = "/api/v1/hojas-ruta/{hoja_id}/salida";

describe("DialogoSalida", () => {
  const abrir = (hoja: HojaDialogo = HOJA) => renderConConsulta(<DialogoSalida hoja={hoja} abierto alCerrar={vi.fn()} />);

  async function confirmar() {
    await userEvent.click(boton("Registrar salida"));
    const alerta = await screen.findByRole("alertdialog");
    await userEvent.click(within(alerta).getByRole("button", { name: "Registrar salida" }));
  }

  it("sin kilometraje no lo manda, pide confirmación y muestra los bultos sin recibir que avisa la API", async () => {
    POST.mockResolvedValue(ok({ ...HOJA, estado: "EN_CURSO", avisos: [{ codigo: "ASIGNADOS_SIN_RECIBIR", cantidad: 2 }] }));
    abrir();
    await userEvent.click(boton("Registrar salida"));
    expect(POST).not.toHaveBeenCalled();
    const alerta = await screen.findByRole("alertdialog");
    await userEvent.click(within(alerta).getByRole("button", { name: "Registrar salida" }));

    expect(await screen.findByText("2 bultos asignados sin recibir")).toBeInTheDocument();
    const [opciones] = llamadas(POST, SALIDA);
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body.km).toBeUndefined();
    expect(opciones.body.hora_dispositivo).toEqual(expect.any(String));
  });

  it("manda el kilometraje entero escrito y rechaza uno que no lo sea", async () => {
    POST.mockResolvedValue(ok({ ...HOJA, estado: "EN_CURSO", avisos: [] }));
    abrir({ ...HOJA, avisos: [{ codigo: "ASIGNADOS_SIN_RECIBIR", cantidad: 3 }] });
    expect(screen.getByText("3 bultos asignados sin recibir")).toBeInTheDocument();
    const campo = screen.getByLabelText("Kilometraje (opcional)");
    await userEvent.type(campo, "12.5");
    expect(campo).toHaveAttribute("aria-invalid", "true");
    expect(boton("Registrar salida")).toBeDisabled();
    await userEvent.clear(campo);
    await userEvent.type(campo, "15230");
    await confirmar();
    await screen.findByText("Salida registrada");
    expect(llamadas(POST, SALIDA)[0].body.km).toBe(15230);
  });

  it("cambiar el kilometraje tras un fallo es otra intención: otra clave y otra hora (WR-02)", async () => {
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockResolvedValueOnce(ok({ ...HOJA, estado: "EN_CURSO", avisos: [] }));
    abrir();
    const campo = screen.getByLabelText("Kilometraje (opcional)");
    await userEvent.type(campo, "100");
    await confirmar();
    await screen.findByText(/No pudimos registrar la salida/);
    await confirmar();
    await waitFor(() => expect(llamadas(POST, SALIDA)).toHaveLength(2));
    await userEvent.clear(campo);
    await userEvent.type(campo, "120");
    await confirmar();
    await screen.findByText("Salida registrada");
    const [a, b, c] = llamadas(POST, SALIDA);
    expect(b.params.header["Idempotency-Key"]).toBe(a.params.header["Idempotency-Key"]);
    expect(b.body.hora_dispositivo).toBe(a.body.hora_dispositivo);
    expect(c.params.header["Idempotency-Key"]).not.toBe(a.params.header["Idempotency-Key"]);
    expect(c.body.km).toBe(120);
  });

  it("SALIDA_SIN_BULTOS se muestra en texto", async () => {
    POST.mockResolvedValue(problema(409, "SALIDA_SIN_BULTOS"));
    abrir();
    await confirmar();
    expect(await screen.findByText("El repartidor no ha recibido ningún bulto de esta hoja.")).toBeInTheDocument();
  });

  it("sin red no deja registrar la salida", () => {
    act(() => onlineManager.setOnline(false));
    abrir();
    expect(boton("Registrar salida")).toBeDisabled();
  });
});

describe("DialogoMover", () => {
  const abrir = () => {
    const alMover = vi.fn();
    const alCerrar = vi.fn();
    renderConConsulta(
      <DialogoMover
        hojaId="h1"
        bultoId="b1"
        otraHoja={{ repartidor_nombre: "Luis Mora", fecha: "2026-12-12" }}
        abierto
        alCerrar={alCerrar}
        alMover={alMover}
      />,
    );
    return { alMover, alCerrar };
  };

  it("muestra la otra hoja y solo mueve al confirmar", async () => {
    POST.mockResolvedValue(ok({ bulto_id: "b1", hoja_origen_id: "h2", hoja_ruta_id: "h1" }));
    const { alMover } = abrir();
    expect(screen.getByText("Está en la hoja de Luis Mora del 12 dic 2026. ¿Moverlo a esta hoja?")).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
    await userEvent.click(boton("Mover a esta hoja"));

    await waitFor(() => expect(alMover).toHaveBeenCalledWith(expect.objectContaining({ hoja_origen_id: "h2" })));
    const [opciones] = llamadas(POST, "/api/v1/hojas-ruta/{hoja_id}/movimientos");
    expect(opciones.params.header["Idempotency-Key"]).toMatch(UUID);
    expect(opciones.body).toMatchObject({ bulto_id: "b1", confirma: true });
  });

  it("cancelar no llama a la API", async () => {
    const { alCerrar } = abrir();
    await userEvent.click(boton("Cancelar"));
    expect(alCerrar).toHaveBeenCalled();
    expect(POST).not.toHaveBeenCalled();
  });

  it("sin red el botón de mover queda deshabilitado", () => {
    act(() => onlineManager.setOnline(false));
    abrir();
    expect(boton("Mover a esta hoja")).toBeDisabled();
  });
});

describe("DialogoFaltante (D-11)", () => {
  const FALTANTE = "/api/v1/hojas-ruta/{hoja_id}/faltantes";
  const abrir = () => {
    const alCerrar = vi.fn();
    renderConConsulta(
      <DialogoFaltante
        hojaId="h1"
        bulto={{ bulto_id: "b2", guia: "LUCG-000123", codigo_mostrado: "LUCG-000123-2" }}
        abierto
        alCerrar={alCerrar}
      />,
    );
    return { alCerrar };
  };

  it("sin observación muestra el error junto al campo y no llama a la API", async () => {
    abrir();
    await userEvent.click(boton("Confirmar faltante"));
    expect(screen.getByLabelText("Observación")).toHaveAttribute("aria-invalid", "true");
    expect(screen.getByText(/Es obligatoria/)).toBeInTheDocument();
    expect(POST).not.toHaveBeenCalled();
  });

  it("reintentar la misma observación reusa la clave; cambiarla es otra intención", async () => {
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockResolvedValueOnce(ok({ bulto_id: "b2", estado_bulto: "FALTANTE", responsable_id: "u1" }));
    abrir();
    const campo = screen.getByLabelText("Observación");
    expect(campo).toHaveAttribute("maxLength", "500");
    await userEvent.type(campo, "No está en el vehículo");
    await userEvent.click(boton("Confirmar faltante"));
    await screen.findByText(/No pudimos confirmar el faltante/);
    await userEvent.click(boton("Confirmar faltante"));
    await waitFor(() => expect(llamadas(POST, FALTANTE)).toHaveLength(2));
    await userEvent.type(campo, " ni en la bodega");
    await userEvent.click(boton("Confirmar faltante"));
    expect(await screen.findByText("Faltante confirmado")).toBeInTheDocument();
    const [a, b, c] = llamadas(POST, FALTANTE);
    expect(a.params.path.hoja_id).toBe("h1");
    expect(b.params.header["Idempotency-Key"]).toBe(a.params.header["Idempotency-Key"]);
    expect(c.params.header["Idempotency-Key"]).not.toBe(a.params.header["Idempotency-Key"]);
    expect(c.body).toEqual({ bulto_id: "b2", observacion: "No está en el vehículo ni en la bodega" });
  });

  it("sin red no deja confirmar", () => {
    act(() => onlineManager.setOnline(false));
    abrir();
    expect(boton("Confirmar faltante")).toBeDisabled();
  });
});

describe("DialogoRegreso (D-12, R34)", () => {
  const REGRESO = "/api/v1/hojas-ruta/{hoja_id}/regreso";
  const abrir = (sinRecoger = 0) =>
    renderConConsulta(
      <DialogoRegreso hoja={{ id: "h1", numero: 7, vehiculo_placa: "ABC12D" }} sinRecoger={sinRecoger} abierto alCerrar={vi.fn()} />,
    );

  it("sin km no lo manda; con texto no numérico pide números enteros", async () => {
    POST.mockResolvedValue(ok({ ...HOJA, estado: "CERRADA" }));
    abrir(2);
    expect(screen.getByText("2 bultos asignados sin recoger se desasignan y quedan disponibles en bodega.")).toBeInTheDocument();
    const km = screen.getByLabelText("Kilometraje (opcional)");
    await userEvent.type(km, "12.5");
    expect(screen.getByText("Escribe el kilometraje en números enteros, sin puntos.")).toBeInTheDocument();
    expect(boton("Registrar regreso")).toBeDisabled();
    await userEvent.clear(km);
    await userEvent.click(boton("Registrar regreso"));
    expect(await screen.findByText("Regreso registrado. La hoja quedó cerrada.")).toBeInTheDocument();
    const [r] = llamadas(POST, REGRESO);
    expect(r.body).not.toHaveProperty("km");
    expect(r.params.path.hoja_id).toBe("h1");
  });

  it("reintentar el mismo km reusa la clave y la hora", async () => {
    POST.mockRejectedValueOnce(new Error("red"));
    POST.mockResolvedValueOnce(ok({ ...HOJA, estado: "CERRADA" }));
    abrir();
    await userEvent.type(screen.getByLabelText("Kilometraje (opcional)"), "1300");
    await userEvent.click(boton("Registrar regreso"));
    await screen.findByText(/No pudimos registrar el regreso/);
    await userEvent.click(boton("Registrar regreso"));
    await screen.findByText("Regreso registrado");
    const [a, b] = llamadas(POST, REGRESO);
    expect(b.params.header["Idempotency-Key"]).toBe(a.params.header["Idempotency-Key"]);
    expect(b.body).toEqual(a.body);
    expect(a.body.km).toBe(1300);
  });

  it("CIERRE_CON_PENDIENTES se muestra en texto", async () => {
    POST.mockResolvedValue(problema(409, "CIERRE_CON_PENDIENTES", { pendientes: 2 }));
    abrir();
    await userEvent.click(boton("Registrar regreso"));
    expect(
      await screen.findByText("La hoja tiene bultos sin resolver: retórnelos o confirme el faltante."),
    ).toBeInTheDocument();
  });
});

describe("reglas en el navegador", () => {
  it("no decide vigencia ni capacidad (T-3.1-55)", () => {
    expect(fuente).not.toMatch(/soat_vence|rtm_vence|capacidad *[<>]/);
  });
});
