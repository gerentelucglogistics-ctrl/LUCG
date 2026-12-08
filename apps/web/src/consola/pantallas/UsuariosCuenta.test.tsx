import { onlineManager } from "@tanstack/react-query";
import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import UsuariosCuenta from "./UsuariosCuenta";

const GET = vi.fn();
const POST = vi.fn();
vi.mock("../../lib", () => ({
  api: { GET: (...a: unknown[]) => GET(...a), POST: (...a: unknown[]) => POST(...a) },
}));

const CORREO = "admin.nuevo@cliente.co";
const BEATRIZ = { id: "u1", nombre: "Beatriz Ruiz", org_tipo: "cuenta", cuenta_id: "c1", roles: ["administrador"], estado: "ACTIVO", repartidor_id: null };

function responder(usuarios: unknown[] = [BEATRIZ]) {
  GET.mockImplementation(async (ruta: string) => {
    if (ruta === "/api/v1/cuentas/{cuenta_id}/usuarios") return { data: usuarios };
    if (ruta === "/api/v1/yo") return { data: { permisos: ["usuarios.ver", "usuarios.invitar_superior"] } };
    return { data: {} };
  });
}

beforeEach(() => {
  GET.mockReset();
  POST.mockReset();
  responder();
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("UsuariosCuenta", () => {
  it("lista los usuarios de la cuenta sin correos", async () => {
    renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    expect((await screen.findAllByText("Beatriz Ruiz")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Administrador de cuenta").length).toBeGreaterThan(0);
    expect(document.body.textContent).not.toMatch(/@/);
  });

  it("vacía invita al administrador; error con Reintentar; 403", async () => {
    responder([]);
    const vacio = renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    expect(
      await screen.findByText("Esta cuenta aún no tiene usuarios. Invita a su administrador con “Invitar usuario”."),
    ).toBeInTheDocument();
    vacio.unmount();

    GET.mockResolvedValue({ error: { title: "X" }, response: { status: 500 } });
    const error = renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    expect(await screen.findByRole("button", { name: "Reintentar" })).toBeInTheDocument();
    error.unmount();

    GET.mockResolvedValue({ error: { title: "PERMISO" }, response: { status: 403 } });
    renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("invitar administrador va a la ruta de la cuenta y ofrece solo roles de cuenta", async () => {
    POST.mockResolvedValue({ data: BEATRIZ });
    renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    await screen.findAllByText("Beatriz Ruiz");
    await userEvent.click(screen.getByRole("button", { name: "Invitar usuario" }));
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).queryByRole("checkbox", { name: "Superadministrador" })).toBeNull();
    expect(within(dialogo).queryByRole("checkbox", { name: "Bodega" })).toBeNull();
    expect(within(dialogo).queryByRole("checkbox", { name: "Repartidor" })).toBeNull();
    expect(within(dialogo).getByRole("checkbox", { name: "Operador" })).toBeInTheDocument();
    expect(within(dialogo).getByRole("checkbox", { name: "Consulta" })).toBeInTheDocument();
    await userEvent.type(within(dialogo).getByLabelText("Nombre"), "Carlos Mora");
    await userEvent.type(within(dialogo).getByLabelText("Correo"), CORREO);
    await userEvent.click(within(dialogo).getByRole("checkbox", { name: "Administrador de cuenta" }));
    await userEvent.click(within(dialogo).getByRole("button", { name: "Invitar" }));

    const [ruta, args] = POST.mock.calls[0]!;
    expect(ruta).toBe("/api/v1/cuentas/{cuenta_id}/usuarios");
    expect(args.params.path).toEqual({ cuenta_id: "c1" });
    expect(args.body).toEqual({ nombre: "Carlos Mora", correo: CORREO, roles: ["administrador"] });
    expect(args.params.header["Idempotency-Key"]).toEqual(expect.any(String));
    expect(await screen.findByText("Invitación enviada. La persona fija su clave desde el correo.")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain(CORREO);
  });

  it("cuenta inactiva: aviso y no se puede invitar", async () => {
    renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva={false} />);
    await screen.findAllByText("Beatriz Ruiz");
    expect(screen.getByText("La cuenta está inactiva: sus usuarios no tienen acceso.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Invitar usuario" })).toBeDisabled();
  });

  it("desactivar con motivo usa la ruta de la cuenta", async () => {
    POST.mockResolvedValue({ data: { ...BEATRIZ, estado: "INACTIVO" } });
    renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    await screen.findAllByText("Beatriz Ruiz");
    await userEvent.click(screen.getAllByRole("button", { name: "Desactivar Beatriz Ruiz" })[0]!);
    const dialogo = screen.getByRole("dialog");
    expect(within(dialogo).getByText("La persona perderá el acceso en su próxima acción.")).toBeInTheDocument();
    const confirmar = within(dialogo).getByRole("button", { name: "Desactivar" });
    expect(confirmar).toBeDisabled();
    await userEvent.type(within(dialogo).getByLabelText("Motivo"), "ya no trabaja allí");
    await userEvent.click(confirmar);
    expect(POST).toHaveBeenCalledWith(
      "/api/v1/cuentas/{cuenta_id}/usuarios/{usuario_id}/desactivar",
      expect.objectContaining({ body: { motivo: "ya no trabaja allí" } }),
    );
    expect(await screen.findByText("Usuario desactivado.")).toBeInTheDocument();
  });

  it("sin conexión deshabilita las escrituras", async () => {
    renderConConsulta(<UsuariosCuenta cuentaId="c1" cuentaActiva />);
    await screen.findAllByText("Beatriz Ruiz");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findByText("Las acciones no están disponibles sin conexión.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Invitar usuario" })).toBeDisabled();
  });
});
