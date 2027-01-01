import { onlineManager } from "@tanstack/react-query";
import { act, render, screen, within } from "@testing-library/react";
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

  it("la ayuda del flete aclara que no es la tarifa", () => {
    abrir();
    expect(screen.getByLabelText("Flete por envío")).toHaveAccessibleDescription(
      "Base para calcular la multa; no es la tarifa. Vacío si el contrato no define flete.",
    );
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

  it("explica qué es un día hábil junto a «Cuenta solo días hábiles» (D-17)", () => {
    abrir();
    expect(screen.getByRole("checkbox", { name: "Cuenta solo días hábiles" })).toHaveAccessibleDescription(
      "No cuenta sábados, domingos ni festivos de Colombia. Rige para los envíos nuevos.",
    );
  });

  it("explica los días hábiles de la sección «PQR», sin tapar el error del campo (D-17)", () => {
    const AYUDA = "Los días hábiles no cuentan sábados, domingos ni festivos.";
    abrir({ error: new ErrorApi(422, "VALIDACION", undefined, undefined, { "reglas.pqr_plazo_habiles": "Debe ser mayor que cero" }) });
    expect(screen.getByText(AYUDA)).toBeInTheDocument();
    expect(screen.getByLabelText("Plazo de respuesta en días hábiles")).toHaveAccessibleDescription(
      `Debe ser mayor que cero ${AYUDA}`,
    );
    expect(screen.getByLabelText("Plazo del recurso en días hábiles")).toHaveAccessibleDescription(AYUDA);
  });

  describe("reporte diario (D-07)", () => {
    const CASILLA = "Enviar el reporte diario por correo";
    const contrato = (formato_reporte: Record<string, unknown>, reglas = OPCIONES.defecto) => ({
      id: "k1",
      cuenta_id: "c1",
      vigente_desde: "2027-02-01",
      vigente_hasta: null,
      estado: "PROGRAMADO" as const,
      reglas,
      formato_reporte,
      modalidad_legal: "SERVICIO_PROPIO",
      operador_responsable: null,
    });
    const casilla = () => screen.getByRole("checkbox", { name: CASILLA });
    const guardar = () => userEvent.click(screen.getByRole("button", { name: "Guardar contrato" }));
    const fechar = () => userEvent.type(screen.getByLabelText("Vigente desde"), "2027-01-15");
    const enviado = (alEnviar: ReturnType<typeof vi.fn>) =>
      alEnviar.mock.calls[0] as [
        { formato_reporte: unknown; reglas: { evento_facturable: string } },
        Record<string, unknown>,
      ];

    it("en el primer contrato nace desmarcada, explica cuándo sale y envía false", async () => {
      const alEnviar = abrir();
      expect(casilla()).not.toBeChecked();
      expect(
        screen.getByText(
          "Sale cada día hacia las 7:00 y cubre el día anterior. Llega a los correos de notificación de la cuenta o, si no hay, a sus administradores activos.",
        ),
      ).toHaveClass("text-sm", "text-muted");
      await fechar();
      await userEvent.click(screen.getByRole("combobox", { name: "Modalidad legal" }));
      await userEvent.click(await screen.findByRole("option", { name: "Servicio propio" }));
      await guardar();
      expect(enviado(alEnviar)[0].formato_reporte).toEqual({ plantilla: "LUCG_ESTANDAR", envio_diario: false });
    });

    it.each([
      ["encendido", { plantilla: "LUCG_ESTANDAR", envio_diario: true }, true],
      ["viejo, sin la clave", { plantilla: "LUCG_ESTANDAR" }, false],
    ])("un contrato nuevo sobre uno %s hereda el valor sin tocar nada", async (_, formato, valor) => {
      const alEnviar = abrir({ plantilla: contrato(formato) });
      if (valor) expect(casilla()).toBeChecked();
      else expect(casilla()).not.toBeChecked();
      await fechar();
      await guardar();
      expect(enviado(alEnviar)[0].formato_reporte).toEqual({ plantilla: "LUCG_ESTANDAR", envio_diario: valor });
    });

    it("al editar un programado muestra su valor y envía el cambio", async () => {
      const alEnviar = abrir({ inicial: contrato({ plantilla: "IMILE_CIERRE", envio_diario: true }) });
      expect(casilla()).toBeChecked();
      await userEvent.click(casilla());
      await guardar();
      expect(enviado(alEnviar)[1]).toEqual({ formato_reporte: { plantilla: "IMILE_CIERRE", envio_diario: false } });
    });

    it("al editar otra cosa del formato el reporte encendido se conserva", async () => {
      const alEnviar = abrir({ inicial: contrato({ plantilla: "LUCG_ESTANDAR", envio_diario: true }) });
      await userEvent.click(screen.getByRole("combobox", { name: "Plantilla del reporte" }));
      await userEvent.click(await screen.findByRole("option", { name: "Cierre IMILE" }));
      await guardar();
      expect(enviado(alEnviar)[1]).toEqual({ formato_reporte: { plantilla: "IMILE_CIERRE", envio_diario: true } });
    });

    it("un 422 de la clave sale bajo la casilla", () => {
      abrir({ error: new ErrorApi(422, "VALIDACION", undefined, undefined, { "formato_reporte.envio_diario": "Debe ser sí o no" }) });
      const seccion = within(screen.getByRole("group", { name: "Formato de reporte" }));
      const error = seccion.getByText("Debe ser sí o no");
      expect(casilla().compareDocumentPosition(error) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
      // IN-04: la ayuda y el error se oyen al llegar a la casilla.
      expect(casilla()).toHaveAccessibleDescription(/^Debe ser sí o no Sale cada día hacia las 7:00/);
      expect(casilla()).toHaveAttribute("aria-invalid", "true");
    });

    it("un estado heredado que ya no se factura se ve, no se cambia solo y muestra el error de la API", async () => {
      const mensaje = "Las devoluciones se informan y no se facturan. Elige otro estado.";
      const alEnviar = abrir({
        plantilla: contrato({ plantilla: "LUCG_ESTANDAR" }, { ...OPCIONES.defecto, evento_facturable: "DEVUELTO_REMITENTE" }),
        error: new ErrorApi(422, "VALIDACION", undefined, undefined, { "reglas.evento_facturable": mensaje }),
      });
      const selector = screen.getByRole("combobox", { name: "Estado que se factura" });
      expect(selector).toHaveTextContent("DEVUELTO_REMITENTE");
      expect(selector).toHaveAccessibleDescription(mensaje);
      await fechar();
      await guardar();
      expect(enviado(alEnviar)[0].reglas.evento_facturable).toBe("DEVUELTO_REMITENTE");

      await userEvent.click(selector);
      await userEvent.click(await screen.findByRole("option", { name: "ENTREGADO" }));
      await guardar();
      expect((alEnviar.mock.calls[1] as [{ reglas: { evento_facturable: string } }])[0].reglas.evento_facturable).toBe("ENTREGADO");
    });
  });
});
