import { onlineManager } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderConConsulta } from "../lib/prueba";
import Cuenta from "./Cuenta";

const GET = vi.fn();
const PATCH = vi.fn();
const PUT = vi.fn();
vi.mock("../../lib", () => ({
  api: {
    GET: (...a: unknown[]) => GET(...a),
    PATCH: (...a: unknown[]) => PATCH(...a),
    PUT: (...a: unknown[]) => PUT(...a),
  },
}));

const ALIADA = {
  id: "c1",
  nombre: "IMILE",
  tipo: "ALIADO",
  estado: "ACTIVA",
  contrato_vigente: true,
  clausula_transmision: null,
  clausula_pendiente: true,
  usa_conector: true,
  nit: "900111222",
  contacto: { nombre: "Ana", telefono: "300", correo: "ana@imile.test" },
  contrato: null,
  correos_notificacion: ["avisos@imile.test"],
};

let permisos: string[] = ["cuentas.ver", "cuentas.editar"];
/** La ficha responde a todo GET salvo /yo, que da los permisos de la prueba. */
function responder(ficha: unknown) {
  GET.mockImplementation(async (ruta: string) =>
    ruta === "/api/v1/yo" ? { data: { usuario: "ana", permisos } } : ficha,
  );
}

function renderFicha(consulta = "") {
  return renderConConsulta(
    <Routes>
      <Route path="/consola/cuentas/:id" element={<Cuenta />} />
    </Routes>,
    { ruta: "/consola/cuentas/c1" + consulta },
  );
}

beforeEach(() => {
  GET.mockReset();
  PATCH.mockReset();
  PUT.mockReset();
  permisos = ["cuentas.ver", "cuentas.editar"];
  responder({ data: ALIADA });
});
afterEach(() => act(() => onlineManager.setOnline(true)));

describe("Ficha de cuenta", () => {
  it("muestra la pestaña Datos con nombre, NIT y contacto", async () => {
    renderFicha();
    expect(await screen.findByRole("heading", { name: "IMILE" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Datos" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Contratos" })).toBeInTheDocument();
    expect(screen.getByLabelText("Nombre")).toHaveValue("IMILE");
    expect(screen.getByLabelText("NIT")).toHaveValue("900111222");
    expect(screen.getByLabelText("Correo de contacto")).toHaveValue("ana@imile.test");
  });

  it("un nombre largo parte línea en el título", async () => {
    const nombre = "Comercializadora ".repeat(8).trim();
    responder({ data: { ...ALIADA, nombre } });
    renderFicha();
    expect(await screen.findByRole("heading", { level: 1, name: nombre })).toHaveClass("wrap-anywhere");
  });

  it("el PATCH lleva solo lo que cambió", async () => {
    PATCH.mockResolvedValue({ data: ALIADA });
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    const guardar = screen.getByRole("button", { name: "Guardar datos" });
    expect(guardar).toBeDisabled();
    const nit = screen.getByLabelText("NIT");
    await userEvent.clear(nit);
    await userEvent.type(nit, "900333444");
    await userEvent.click(guardar);
    expect(PATCH).toHaveBeenCalledWith(
      "/api/v1/cuentas/{cuenta_id}",
      expect.objectContaining({ body: { nit: "900333444" }, params: expect.objectContaining({ path: { cuenta_id: "c1" } }) }),
    );
    expect(await screen.findByText("Datos guardados.")).toBeInTheDocument();
  });

  it("un aliado sin cláusula muestra el aviso y registra versión y fecha de firma", async () => {
    PUT.mockResolvedValue({ data: ALIADA });
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    expect(screen.getAllByText("Falta cláusula de transmisión").length).toBeGreaterThan(0);
    const registrar = screen.getByRole("button", { name: "Registrar cláusula" });
    expect(registrar).toBeDisabled();
    await userEvent.type(screen.getByLabelText("Versión"), "v1");
    await userEvent.type(screen.getByLabelText("Firmada el"), "2026-11-30");
    await userEvent.click(registrar);
    expect(PUT).toHaveBeenCalledWith(
      "/api/v1/cuentas/{cuenta_id}/clausula-transmision",
      expect.objectContaining({ body: { version: "v1", firmada_el: "2026-11-30" } }),
    );
    expect(await screen.findByText("Cláusula registrada.")).toBeInTheDocument();
  });

  it("un aliado con cláusula muestra su versión y fecha, sin formulario", async () => {
    responder({
      data: { ...ALIADA, clausula_pendiente: false, clausula_transmision: { version: "v2", firmada_el: "2026-10-01" } },
    });
    renderFicha();
    expect(await screen.findByText("Versión v2, firmada el 2026-10-01.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar cláusula" })).toBeNull();
  });

  it("una cuenta que no es aliado no muestra la cláusula", async () => {
    responder({ data: { ...ALIADA, tipo: "DIRECTO", clausula_pendiente: false } });
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    expect(screen.queryByText("Cláusula de transmisión")).toBeNull();
  });

  it.each([
    [true, "ALIADO", "Sí"],
    [false, "DIRECTO", "No"],
  ])("con usa_conector %s (%s) la ficha dice «%s» (D-02)", async (usa_conector, tipo, texto) => {
    responder({ data: { ...ALIADA, tipo, usa_conector } });
    renderFicha();
    expect(await screen.findByText(`Usa conector IMILE: ${texto}`)).toBeInTheDocument();
  });

  it.each([
    ["", "/consola/cuentas"],
    ["?cuenta=c1", "/consola/cuentas?cuenta=c1"],
  ])("con «%s», «Volver a cuentas» apunta a %s (D-16)", async (consulta, href) => {
    renderFicha(consulta);
    await screen.findByRole("heading", { name: "IMILE" });
    expect(screen.getByRole("link", { name: "Volver a cuentas" })).toHaveAttribute("href", href);
  });

  it.each([
    ["", "/consola/cuentas"],
    ["?cuenta=c1", "/consola/cuentas?cuenta=c1"],
  ])("404 con «%s» muestra «No encontramos esa cuenta» con enlace a %s", async (consulta, href) => {
    responder({ error: { title: "CUENTA_NO_ENCONTRADA" }, response: { status: 404 } });
    renderFicha(consulta);
    expect(await screen.findByText("No encontramos esa cuenta")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a cuentas" })).toHaveAttribute("href", href);
  });

  it("403 muestra «Sin permiso»", async () => {
    responder({ error: { title: "PERMISO" }, response: { status: 403 } });
    renderFicha();
    expect(await screen.findByText("Sin permiso")).toBeInTheDocument();
  });

  it("sin conexión deshabilita guardar", async () => {
    renderFicha();
    await screen.findByRole("heading", { name: "IMILE" });
    await userEvent.type(screen.getByLabelText("Nombre"), " SA");
    act(() => onlineManager.setOnline(false));
    expect(await screen.findAllByText("Las acciones no están disponibles sin conexión.")).not.toHaveLength(0);
    expect(screen.getByRole("button", { name: "Guardar datos" })).toBeDisabled();
  });

  describe("correos de notificación (D-13)", () => {
    it("la ayuda dice qué llega a esos correos, incluido el reporte diario", async () => {
      renderFicha();
      expect(
        await screen.findByText(
          "A estos correos llegan el acta de recepción, el aviso de las devoluciones y, si el contrato lo activa, el reporte diario.",
        ),
      ).toBeInTheDocument();
    });

    it("el coordinador agrega dos correos y guarda: el PATCH lleva solo la lista con su Idempotency-Key", async () => {
      PATCH.mockResolvedValue({
        data: { ...ALIADA, correos_notificacion: ["avisos@imile.test", "bodega@imile.test", "gerencia@imile.test"] },
      });
      renderFicha();
      // Editable cuando /yo confirma cuentas.editar.
      expect(await screen.findByLabelText("Correo 1")).toHaveValue("avisos@imile.test");
      const guardar = screen.getByRole("button", { name: "Guardar correos" });
      expect(guardar).toBeDisabled();

      await userEvent.click(screen.getByRole("button", { name: "Agregar correo" }));
      await userEvent.type(screen.getByLabelText("Correo 2"), "bodega@imile.test");
      await userEvent.click(screen.getByRole("button", { name: "Agregar correo" }));
      await userEvent.type(screen.getByLabelText("Correo 3"), "gerencia@imile.test");
      await userEvent.click(guardar);

      expect(PATCH).toHaveBeenCalledTimes(1);
      const [ruta, opciones] = PATCH.mock.calls[0];
      expect(ruta).toBe("/api/v1/cuentas/{cuenta_id}");
      expect(opciones.body).toEqual({
        correos_notificacion: ["avisos@imile.test", "bodega@imile.test", "gerencia@imile.test"],
      });
      expect(opciones.params.header["Idempotency-Key"]).toEqual(expect.any(String));
      expect(await screen.findByText("Correos guardados.")).toBeInTheDocument();
    });

    it("quitar un correo deja la lista sin él; no se pueden agregar más de 10", async () => {
      PATCH.mockResolvedValue({ data: { ...ALIADA, correos_notificacion: [] } });
      renderFicha();
      await userEvent.click(await screen.findByRole("button", { name: "Quitar correo 1" }));
      await userEvent.click(screen.getByRole("button", { name: "Guardar correos" }));
      expect(PATCH.mock.calls[0][1].body).toEqual({ correos_notificacion: [] });

      for (let i = 0; i < 10; i++) await userEvent.click(screen.getByRole("button", { name: "Agregar correo" }));
      expect(screen.getByRole("button", { name: "Agregar correo" })).toBeDisabled();
      expect(screen.getByLabelText("Correo 10")).toBeInTheDocument();
    });

    it("un 422 muestra «Revise los correos» y marca el renglón sin repetir el valor", async () => {
      const malo = "ana@bodega";
      PATCH.mockResolvedValue({
        error: { detail: [{ loc: ["body", "correos_notificacion", 1], msg: "Valor no válido", type: "x" }] },
        response: { status: 422 },
      });
      renderFicha();
      await userEvent.click(await screen.findByRole("button", { name: "Agregar correo" }));
      await userEvent.type(screen.getByLabelText("Correo 2"), malo);
      await userEvent.click(screen.getByRole("button", { name: "Guardar correos" }));

      expect(await screen.findByText(/Revise los correos/)).toBeInTheDocument();
      expect(screen.getByText("Correo no válido.")).toBeInTheDocument();
      expect(screen.getByLabelText("Correo 2")).toHaveAttribute("aria-invalid", "true");
      // El valor solo vive en el campo; ningún mensaje lo repite.
      expect(screen.queryAllByText(new RegExp(malo))).toHaveLength(0);
    });

    it("sin cuentas.editar los correos se ven en solo lectura", async () => {
      permisos = ["cuentas.ver"];
      renderFicha();
      await screen.findByRole("heading", { name: "Correos de notificación" });
      expect(await screen.findByText("avisos@imile.test")).toBeInTheDocument();
      expect(screen.queryByLabelText("Correo 1")).toBeNull();
      expect(screen.queryByRole("button", { name: "Agregar correo" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Guardar correos" })).toBeNull();
    });
  });
});

describe("Ficha de cuenta: pestaña «Tarifas» (5.1, D-16)", () => {
  it("con tarifas.ver sale después de «Contratos» y abre las tarifas de la cuenta", async () => {
    permisos = ["cuentas.ver", "tarifas.ver"];
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
      if (ruta === "/api/v1/cuentas/{cuenta_id}/tarifas") {
        return { data: { situacion: "ALIADO_SIN_TARIFA", envios_sin_tarifa: 0, vigente: null, historial: [] } };
      }
      return { data: ALIADA };
    });
    renderFicha("?pestana=tarifas");
    expect(await screen.findByText("Sin tarifas")).toBeInTheDocument();
    const nombres = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(nombres).toEqual(["Datos", "Contratos", "Tarifas", "Usuarios"]);
    expect(GET).toHaveBeenCalledWith("/api/v1/cuentas/{cuenta_id}/tarifas", { params: { path: { cuenta_id: "c1" } } });
  });

  it("sin tarifas.ver (bodega) no sale, ni escribiendo la pestaña en la URL", async () => {
    renderFicha("?pestana=tarifas");
    expect(await screen.findByRole("tab", { name: "Datos" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("tab", { name: "Tarifas" })).not.toBeInTheDocument();
    expect(GET).not.toHaveBeenCalledWith("/api/v1/cuentas/{cuenta_id}/tarifas", expect.anything());
  });
});

describe("Ficha de cuenta: pestaña «Tarifas» (5.1, D-16)", () => {
  it("con tarifas.ver sale después de «Contratos» y abre las tarifas de la cuenta", async () => {
    permisos = ["cuentas.ver", "tarifas.ver"];
    GET.mockImplementation(async (ruta: string) => {
      if (ruta === "/api/v1/yo") return { data: { usuario: "ana", permisos } };
      if (ruta === "/api/v1/cuentas/{cuenta_id}/tarifas") {
        return { data: { situacion: "ALIADO_SIN_TARIFA", envios_sin_tarifa: 0, vigente: null, historial: [] } };
      }
      return { data: ALIADA };
    });
    renderFicha("?pestana=tarifas");
    expect(await screen.findByText("Sin tarifas")).toBeInTheDocument();
    const nombres = screen.getAllByRole("tab").map((t) => t.textContent);
    expect(nombres).toEqual(["Datos", "Contratos", "Tarifas", "Usuarios"]);
    expect(GET).toHaveBeenCalledWith("/api/v1/cuentas/{cuenta_id}/tarifas", { params: { path: { cuenta_id: "c1" } } });
  });

  it("sin tarifas.ver (bodega) no sale, ni escribiendo la pestaña en la URL", async () => {
    renderFicha("?pestana=tarifas");
    expect(await screen.findByRole("tab", { name: "Datos" })).toHaveAttribute("aria-selected", "true");
    expect(screen.queryByRole("tab", { name: "Tarifas" })).not.toBeInTheDocument();
    expect(GET).not.toHaveBeenCalledWith("/api/v1/cuentas/{cuenta_id}/tarifas", expect.anything());
  });
});
