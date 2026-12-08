import { onlineManager } from "@tanstack/react-query";
import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ErrorApi } from "../lib/errores";
import { FormularioContrato } from "./FormularioContrato";

vi.mock("../../lib", () => ({ api: {} }));

const OPCIONES = {
  defecto: {
    intentos_max: 3,
    intentos_ventana_dias: 3,
    plazo_dias: 3,
    plazo_habiles: false,
    plazo_corte: "fin_de_dia",
    multa: { tipo: null, valor: null },
    riesgo_perdido_dias: null,
    semaforo_amarillo_horas: 24,
    pqr_plazo_habiles: 15,
    pqr_recurso_plazo_habiles: 15,
    ventana_horaria: null,
    evidencias_requeridas: ["foto"],
    receptores_permitidos: ["DESTINATARIO"],
    firma_delegada_permitida: false,
    recaudo_permitido: false,
    evento_facturable: "ENTREGADO",
    flete_por_envio: null,
    controles_calidad: null,
  },
  esquema: {},
  receptores: [
    { codigo: "DESTINATARIO", nombre: "Destinatario" },
    { codigo: "PORTERIA", nombre: "Portería" },
  ],
  estados_facturables: ["ENTREGADO", "DEVUELTO_BODEGA"],
  tipos_multa: ["FIJO_POR_ENVIO", "FIJO_POR_DIA", "PORCENTAJE_FLETE"],
  plantillas_formato: ["LUCG_ESTANDAR", "IMILE_CIERRE"],
  modalidades: ["SERVICIO_PROPIO", "SUBCONTRATISTA"],
  umbrales_calidad: {
    WEB_SIN_APP: { activo: true },
    SIN_COORDENADAS: { activo: false },
    MISMO_PUNTO: { activo: true, max_por_dia: 5, radio_m: 20 },
    RAFAGA: { activo: true, min_segundos: 60 },
    RECEPTOR_OTROS_SIN_NOMBRE: { activo: true },
    FUERA_HORARIO: { activo: true, desde: "06:00", hasta: "21:00" },
    OFFLINE_TARDIO: { activo: true, max_horas: 6 },
    MUNICIPIO_DISTINTO: { activo: true },
  },
};

afterEach(() => act(() => onlineManager.setOnline(true)));

function abrir(props: Partial<Parameters<typeof FormularioContrato>[0]> = {}) {
  const alEnviar = vi.fn();
  render(
    <FormularioContrato
      opciones={OPCIONES}
      titulo="Nuevo contrato"
      textoGuardar="Guardar contrato"
      ocupado={false}
      error={null}
      alCerrar={() => undefined}
      alEnviar={alEnviar}
      {...props}
    />,
  );
  return alEnviar;
}

describe("FormularioContrato", () => {
  it("abre con los valores por defecto de la API y los receptores como casillas", () => {
    abrir();
    expect(screen.getByLabelText("Intentos máximos")).toHaveValue(3);
    expect(screen.getByLabelText("Ventana de intentos en días")).toHaveValue(3);
    expect(screen.getByLabelText("Plazo en días")).toHaveValue(3);
    expect(screen.getByRole("checkbox", { name: "Destinatario" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Portería" })).not.toBeChecked();
  });

  it("la razón social y el NIT solo aparecen con SUBCONTRATISTA", async () => {
    abrir();
    expect(screen.queryByLabelText("Razón social del operador")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("combobox", { name: "Modalidad legal" }));
    await userEvent.click(await screen.findByRole("option", { name: "Subcontratista" }));
    expect(screen.getByLabelText("Razón social del operador")).toBeInTheDocument();
    expect(screen.getByLabelText("NIT del operador")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("combobox", { name: "Modalidad legal" }));
    await userEvent.click(await screen.findByRole("option", { name: "Servicio propio" }));
    expect(screen.queryByLabelText("Razón social del operador")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("NIT del operador")).not.toBeInTheDocument();
  });

  it("la sección Calidad empieza colapsada y muestra los 8 controles al abrirla", async () => {
    abrir();
    expect(screen.queryByRole("checkbox", { name: "Sin coordenadas" })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ver controles de calidad" }));
    for (const control of [
      "Entrega desde la web, sin la app",
      "Sin coordenadas",
      "Mismo punto de entrega",
      "Entregas en ráfaga",
      "Receptor sin nombre",
      "Fuera de horario",
      "Registro tardío",
      "Municipio distinto",
    ]) {
      expect(screen.getByRole("checkbox", { name: control })).toBeInTheDocument();
    }
  });

  it("muestra los umbrales del sistema como valor por defecto y no los manda si no se tocan", async () => {
    const alEnviar = abrir({ inicial: undefined });
    await userEvent.click(screen.getByRole("button", { name: "Ver controles de calidad" }));
    expect(screen.getByRole("checkbox", { name: "Mismo punto de entrega" })).toBeChecked();
    expect(screen.getByRole("checkbox", { name: "Sin coordenadas" })).not.toBeChecked();
    expect(screen.getByLabelText("Mismo punto de entrega: Máximo de entregas por día")).toHaveAttribute("placeholder", "Por defecto: 5");
    expect(screen.getByLabelText("Fuera de horario: Horario desde (HH:MM)")).toHaveAttribute("placeholder", "Por defecto: 06:00");
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-15");
    await userEvent.click(screen.getByRole("combobox", { name: "Modalidad legal" }));
    await userEvent.click(await screen.findByRole("option", { name: "Servicio propio" }));
    await userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
    expect((alEnviar.mock.calls[0]![0] as { reglas: { controles_calidad: unknown } }).reglas.controles_calidad).toBeNull();
  });

  it("un 422 por campo se muestra junto al campo y HABILITACION_POSTAL_REQUERIDA junto a la modalidad", () => {
    const error = new ErrorApi(422, "VALIDACION", undefined, undefined, {
      "reglas.intentos_max": "Debe estar entre 1 y 10",
      modalidad_legal: "El servicio propio exige la habilitación postal de LUCG",
    });
    abrir({ error });
    expect(screen.getByLabelText("Intentos máximos")).toHaveAccessibleDescription("Debe estar entre 1 y 10");
    expect(screen.getByRole("combobox", { name: "Modalidad legal" })).toHaveAccessibleDescription(
      "El servicio propio exige la habilitación postal de LUCG",
    );
  });

  it("CONTRATO_RETROACTIVO se muestra junto a «Vigente desde» con el texto de la API", () => {
    abrir({ error: new ErrorApi(422, "CONTRATO_RETROACTIVO", "El contrato no puede empezar en el pasado") });
    expect(screen.getByLabelText("Vigente desde")).toHaveAccessibleDescription("El contrato no puede empezar en el pasado");
  });

  it("envía las claves de la API y multa y flete vacíos como null", async () => {
    const alEnviar = abrir();
    await userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-15");
    await userEvent.click(screen.getByRole("combobox", { name: "Modalidad legal" }));
    await userEvent.click(await screen.findByRole("option", { name: "Servicio propio" }));
    await userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
    expect(alEnviar).toHaveBeenCalledTimes(1);
    const [entrada] = alEnviar.mock.calls[0] as [Record<string, unknown>];
    expect(Object.keys(entrada).sort()).toEqual(
      ["formato_reporte", "modalidad_legal", "operador_responsable", "reglas", "vigente_desde"].sort(),
    );
    expect(entrada).toMatchObject({
      vigente_desde: "2027-01-15",
      modalidad_legal: "SERVICIO_PROPIO",
      operador_responsable: null,
      formato_reporte: { plantilla: "LUCG_ESTANDAR" },
    });
    expect(entrada.reglas).toEqual({ ...OPCIONES.defecto, multa: { tipo: null, valor: null } });
  });

  it("al editar, `cambios` trae solo lo que cambió", async () => {
    const alEnviar = abrir({
      inicial: {
        id: "k1",
        cuenta_id: "c1",
        vigente_desde: "2027-02-01",
        vigente_hasta: null,
        estado: "PROGRAMADO",
        reglas: OPCIONES.defecto,
        formato_reporte: { plantilla: "LUCG_ESTANDAR" },
        modalidad_legal: "SERVICIO_PROPIO",
        operador_responsable: null,
      },
    });
    const intentos = screen.getByLabelText("Intentos máximos");
    await userEvent.clear(intentos);
    await userEvent.type(intentos, "5");
    await userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
    const [, cambios] = alEnviar.mock.calls[0] as [unknown, { reglas: { intentos_max: number } }];
    expect(Object.keys(cambios)).toEqual(["reglas"]);
    expect(cambios.reglas.intentos_max).toBe(5);
  });
});
