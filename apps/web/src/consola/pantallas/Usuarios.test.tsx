import { onlineManager } from "@tanstack/react-query";
import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Usuarios from "./Usuarios";

const GET = vi.fn();
const POST = vi.fn();
const PATCH = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a), PATCH: (...a: unknown[]) => PATCH(...a) },
}));

const ANA = { id: "u1", nombre: "Ana Pérez", org_tipo: "lucg", cuenta_id: null, roles: ["coordinador", "bodega"], estado: "ACTIVO", repartidor_id: null };
const LUIS = { id: "u2", nombre: "Luis Gómez", org_tipo: "lucg", cuenta_id: null, roles: ["bodega"], estado: "INACTIVO", repartidor_id: null };
const CORREO = "nueva.persona@ejemplo.co";
const PERMISOS_COORD = ["usuarios.ver", "usuarios.invitar"];

function responder(opciones: { usuarios?: unknown[]; permisos?: string[] } = {}) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/usuarios") return { data: opciones.usuarios ?? [ANA, LUIS] };
    if (ruta === "/api/v1/yo") return { data: { permisos: opciones.permisos ?? PERMISOS_COORD } };
    if (ruta === "/api/v1/repartidores") return { data: [{ id: "r1", nombre: "Ficha Libre" }] };
    return { data: {} };
  });
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  PATCH.mockReset();
  responder();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

async function abrirInvitar() {
  renderConConsulta(<Usuarios />);
  await screen.findAllByText("Ana Pérez");
  await userEvent.click(screen.getByRole("button", { name: "Invitar usuario" }));
  return screen.getByRole("dialog");
}

describe("Usuarios", () => {
  it("lista nombre, roles y estado, sin correos", async () => {
    renderConConsulta(<Usuarios />);
    expect((await screen.findAllByText("Ana Pérez")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Coordinador, Bodega").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Inactivo").length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/@/);
  });

  it("filtros rol y estado viajan a la API desde la URL", async () => {
    renderConConsulta(<Usuarios />, { ruta: "/?rol=bodega&estado=ACTIVO" });
    await screen.findAllByText("Ana Pérez");
    expect(GET).toHaveBeenCalledWith("/api/v1/usuarios", { params: { query: { rol: "bodega", estado: "ACTIVO" } } });
    expect(screen.getByRole("combobox", { name: "Rol" })).toHaveTextContent("Bodega");
  });

  it("cargando, vacío, error y 403", async () => {
    GET.mockReturnValue(new Promise(() => {}));
    const { unmount } = renderConConsulta(<Usuarios />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    unmount();

    responder({ usuarios: [] });
    const vacio = renderConConsulta(<Usuarios />);
    expect(await screen.findByText("Cambia los filtros o invita a alguien con “Invitar usuario”.")).toBeInTheDocument();
    vacio.unmount();

    GET.mockResolvedValue({ error: { title: "X" }, response: { status: 500 } });
    const error = renderConConsulta(<Usuarios />);
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
    error.unmount();

    GET.mockResolvedValue({ error: { title: "PERMISO" }, response: { status: 403 } });
    renderConConsulta(<Usuarios />);
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión deshabilita las escrituras", async () => {
    renderConConsulta(<Usuarios />);
    await screen.findAllByText("Ana Pérez");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Invitar usuario" })).toBeDisabled();
    for (const b of screen.getAllByRole("button", { name: "Desactivar Ana Pérez" })) expect(b).toBeDisabled();
  });

  it("un coordinador no ve las casillas de superadministrador ni coordinador", async () => {
    const dialogo = await abrirInvitar();
    expect(within(dialogo).getByRole("checkbox", { name: "Bodega" })).toBeInTheDocument();
    expect(within(dialogo).queryByRole("checkbox", { name: "Superadministrador" })).toBeNull();
    expect(within(dialogo).queryByRole("checkbox", { name: "Coordinador" })).toBeNull();
  });

  it("un superadministrador sí las ve", async () => {
    responder({ permisos: [...PERMISOS_COORD, "usuarios.invitar_superior"] });
    renderConConsulta(<Usuarios />);
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getByRole("button", { name: "Invitar usuario" }));
    const dialogo = screen.getByRole("dialog");
    await waitFor(() => expect(within(dialogo).getByRole("checkbox", { name: "Superadministrador" })).toBeInTheDocument());
    expect(within(dialogo).getByRole("checkbox", { name: "Coordinador" })).toBeInTheDocument();
  });

  it("invitar bodega: POST con clave, aviso sin correo y el diálogo se cierra", async () => {
    POST.mockResolvedValue({ data: { ...LUIS, id: "u9" } });
    const dialogo = await abrirInvitar();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Nueva Persona");
    await userEvent.type(within(dialogo).getByLabelText("Correo"), CORREO);
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Bodega" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Invitar" }));

    const [ruta, args] = POST.mock.calls[0]!;
    expect(ruta).toBe("/api/v1/usuarios");
    expect(args.body).toEqual({ nombre: "Nueva Persona", correo: CORREO, roles: ["bodega"], repartidor_id: undefined });
    expect(args.params.header["Idempotency-Key"]).toEqual(expect.any(String));
    expect(await screen.findByText("Invitación enviada. La persona fija su clave desde el correo.")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(document.body.textContent).not.toContain(CORREO);
  });

  it("502 muestra el texto de correo no enviado y el reintento usa otra Idempotency-Key", async () => {
    POST.mockResolvedValueOnce({ error: { title: "CORREO_NO_ENVIADO", detail: "x" }, response: { status: 502 } });
    POST.mockResolvedValueOnce({ data: LUIS });
    const dialogo = await abrirInvitar();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Nueva Persona");
    await userEvent.type(within(dialogo).getByLabelText("Correo"), CORREO);
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Bodega" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Invitar" }));
    expect(
      await within(dialogo).findByText("No se pudo enviar el correo de invitación. Revisa la configuración de correo e inténtalo de nuevo."),
    ).toBeInTheDocument();
    await userEvent.click(within(dialogo).getByRole("button", { name: "Invitar" }));
    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    const claves = POST.mock.calls.map((c) => c[1].params.header["Idempotency-Key"]);
    expect(claves[0]).not.toEqual(claves[1]);
  });

  it("409 USUARIO_NO_INVITABLE muestra «Ese correo no se puede invitar.»", async () => {
    POST.mockResolvedValue({ error: { title: "USUARIO_NO_INVITABLE", detail: "Ese correo no se puede invitar" }, response: { status: 409 } });
    const dialogo = await abrirInvitar();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Nueva Persona");
    await userEvent.type(within(dialogo).getByLabelText("Correo"), CORREO);
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Bodega" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Invitar" }));
    expect(await within(dialogo).findByText("Ese correo no se puede invitar.")).toBeInTheDocument();
  });

  it("repartidor: ofrece fichas libres y «Crear ficha» crea la ficha y la usa al invitar", async () => {
    POST.mockImplementation(async (ruta: string) =>
      ruta === "/api/v1/repartidores" ? { data: { id: "r9", nombre: "Nueva Persona" } } : { data: LUIS },
    );
    const dialogo = await abrirInvitar();
    expect(within(dialogo).queryByRole("combobox", { name: "Ficha de repartidor" })).toBeNull();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Nueva Persona");
    await userEvent.type(within(dialogo).getByLabelText("Correo"), CORREO);
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Repartidor" }));
    const guardar = within(dialogo).getByRole("button", { name: "Invitar" });
    expect(guardar).toBeDisabled();
    await userEvent.click(within(dialogo).getByRole("combobox", { name: "Ficha de repartidor" }));
    expect(await screen.findByRole("option", { name: "Ficha Libre" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("option", { name: "Crear ficha" }));
    await userEvent.click(guardar);

    await waitFor(() => expect(POST).toHaveBeenCalledTimes(2));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/repartidores");
    expect(POST.mock.calls[0]![1].body).toEqual({ nombre: "Nueva Persona", activo: true });
    expect(POST.mock.calls[1]![0]).toBe("/api/v1/usuarios");
    expect(POST.mock.calls[1]![1].body.repartidor_id).toBe("r9");
  });

  it("editar roles con casillas manda PATCH con todos los roles", async () => {
    PATCH.mockResolvedValue({ data: ANA });
    renderConConsulta(<Usuarios />);
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getAllByRole("button", { name: "Roles de Ana Pérez" })[0]!);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByRole("checkbox", { name: "Bodega" })).toBeChecked();
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Bodega" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar roles" }));
    await waitFor(() => expect(PATCH).toHaveBeenCalled());
    const [ruta, args] = PATCH.mock.calls[0]!;
    expect(ruta).toBe("/api/v1/usuarios/{usuario_id}");
    expect(args.body.roles).toEqual(["coordinador"]);
    expect(await screen.findByText("Roles actualizados.")).toBeInTheDocument();
  });

  it("409 ULTIMO_SUPERADMINISTRADOR se explica con claridad", async () => {
    PATCH.mockResolvedValue({ error: { title: "ULTIMO_SUPERADMINISTRADOR", detail: "x" }, response: { status: 409 } });
    renderConConsulta(<Usuarios />);
    await screen.findAllByText("Ana Pérez");
    await userEvent.click(screen.getAllByRole("button", { name: "Roles de Ana Pérez" })[0]!);
    const dialogo = screen.getByRole("dialog");
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Bodega" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Guardar roles" }));
    expect(await within(dialogo).findByText("Debe quedar al menos un superadministrador activo.")).toBeInTheDocument();
  });

  it("desactivar exige motivo, avisa que pierde el acceso y no hay «Borrar»", async () => {
    POST.mockResolvedValue({ data: { ...ANA, estado: "INACTIVO" } });
    renderConConsulta(<Usuarios />);
    await screen.findAllByText("Ana Pérez");
    expect(screen.queryByRole("button", { name: /borrar|eliminar/i })).toBeNull();
    await userEvent.click(screen.getAllByRole("button", { name: "Desactivar Ana Pérez" })[0]!);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByText("La persona perderá el acceso en su próxima acción.")).toBeInTheDocument();
    const confirmar = within(dialogo).getByRole("button", { name: "Desactivar" });
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "corto");
    expect(confirmar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), " motivo largo");
    await userEvent.click(confirmar);
    expect(POST).toHaveBeenCalledWith(
      "/api/v1/usuarios/{usuario_id}/desactivar",
      expect.objectContaining({ body: { motivo: "corto motivo largo" } }),
    );
    expect(await screen.findByText("Usuario desactivado.")).toBeInTheDocument();
  });

  it("reactivar con motivo llama a /reactivar", async () => {
    POST.mockResolvedValue({ data: LUIS });
    renderConConsulta(<Usuarios />);
    await screen.findAllByText("Luis Gómez");
    await userEvent.click(screen.getAllByRole("button", { name: "Reactivar Luis Gómez" })[0]!);
    const dialogo = screen.getByRole("dialog");
    // WR-07: reactivar solo quita el baneo (D-15); la API no manda correo y el texto no lo promete.
    expect(within(dialogo).getByText(/recuperará el acceso con su clave actual/)).toBeInTheDocument();
    expect(within(dialogo).queryByText(/recibirá un correo/)).not.toBeInTheDocument();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "regresó a la operación");
    await userEvent.click(within(dialogo).getByRole("button", { name: "Reactivar" }));
    expect(POST.mock.calls[0]![0]).toBe("/api/v1/usuarios/{usuario_id}/reactivar");
    expect(await screen.findByText("Usuario reactivado.")).toBeInTheDocument();
  });
});
