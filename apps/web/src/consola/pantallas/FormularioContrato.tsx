import type { components } from "@lucg/api-client";
import { Aviso, Boton, Campo, Casilla, Dialogo, Selector } from "@lucg/ui";
import { useId, useState, type ReactNode } from "react";
import { CamposModalidad, type ValoresModalidad } from "../lib/CamposModalidad";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import type { ContratoCambios, ContratoEntrada } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { TEXTO_CONTROL, textoControl } from "../lib/etiquetas";
import { textoFallo } from "../lib/textos";

type Esquemas = components["schemas"];
type Opciones = Esquemas["OpcionesContratoOut"];
type Contrato = Esquemas["ContratoOut"];
type Dato = Record<string, unknown>;

const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";
/** El Selector no admite valor vacío: esta clave significa «sin multa» y nunca viaja a la API. */
const SIN_MULTA = "SIN_MULTA";
const EVIDENCIAS: { valor: "foto" | "firma"; texto: string }[] = [
  { valor: "foto", texto: "Foto" },
  { valor: "firma", texto: "Firma" },
];
const TEXTO_MULTA: Record<string, string> = {
  FIJO_POR_ENVIO: "Valor fijo por envío",
  FIJO_POR_DIA: "Valor fijo por día",
  PORCENTAJE_FLETE: "Porcentaje del flete",
};
const TEXTO_PLANTILLA: Record<string, string> = { LUCG_ESTANDAR: "Estándar LUCG", IMILE_CIERRE: "Cierre IMILE" };
const TEXTO_CORTE: Record<string, string> = { fin_de_dia: "Al final del día", horas: "Por horas" };
/** Campos extra de cada control de calidad: solo la disposición de la pantalla; los rangos los valida la API. */
const UMBRALES: Record<string, { clave: string; etiqueta: string; numero: boolean }[]> = {
  MISMO_PUNTO: [
    { clave: "max_por_dia", etiqueta: "Máximo de entregas por día", numero: true },
    { clave: "radio_m", etiqueta: "Radio en metros", numero: true },
  ],
  RAFAGA: [{ clave: "min_segundos", etiqueta: "Segundos mínimos entre entregas", numero: true }],
  FUERA_HORARIO: [
    { clave: "desde", etiqueta: "Horario desde (HH:MM)", numero: false },
    { clave: "hasta", etiqueta: "Horario hasta (HH:MM)", numero: false },
  ],
  OFFLINE_TARDIO: [{ clave: "max_horas", etiqueta: "Máximo de horas de retraso", numero: true }],
};

type Controles = Record<string, Record<string, boolean | string>>;

/** Todo lo que el formulario edita: los números viajan como texto hasta armar el cuerpo. */
type Estado = {
  desde: string;
  intentosMax: string;
  intentosVentana: string;
  plazoDias: string;
  plazoHabiles: boolean;
  plazoCorte: string;
  riesgoPerdido: string;
  semaforo: string;
  receptores: string[];
  evidencias: string[];
  firmaDelegada: boolean;
  ventanaDesde: string;
  ventanaHasta: string;
  recaudo: boolean;
  evento: string;
  flete: string;
  multaTipo: string;
  multaValor: string;
  pqrPlazo: string;
  pqrRecurso: string;
  controles: Controles;
  plantilla: string;
  envioDiario: boolean;
  modalidad: ValoresModalidad;
};

const texto = (v: unknown) => (v === null || v === undefined ? "" : String(v));
const dato = (v: unknown): Dato => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Dato) : {});
const lista = (v: unknown): string[] => (Array.isArray(v) ? v.map(String) : []);
const numero = (s: string): number | null => (s.trim() === "" ? null : Number(s));

function controlesDe(v: unknown): Controles {
  const salida: Controles = {};
  for (const [control, valores] of Object.entries(dato(v))) {
    salida[control] = Object.fromEntries(
      Object.entries(dato(valores)).map(([k, x]) => [k, typeof x === "boolean" ? x : texto(x)]),
    );
  }
  return salida;
}

function estadoDe(reglas: Dato, formato: Dato, desde: string, modalidad: ValoresModalidad): Estado {
  const multa = dato(reglas.multa);
  const ventana = dato(reglas.ventana_horaria);
  return {
    desde,
    intentosMax: texto(reglas.intentos_max),
    intentosVentana: texto(reglas.intentos_ventana_dias),
    plazoDias: texto(reglas.plazo_dias),
    plazoHabiles: reglas.plazo_habiles === true,
    plazoCorte: texto(reglas.plazo_corte),
    riesgoPerdido: texto(reglas.riesgo_perdido_dias),
    semaforo: texto(reglas.semaforo_amarillo_horas),
    receptores: lista(reglas.receptores_permitidos),
    evidencias: lista(reglas.evidencias_requeridas),
    firmaDelegada: reglas.firma_delegada_permitida === true,
    ventanaDesde: texto(ventana.desde),
    ventanaHasta: texto(ventana.hasta),
    recaudo: reglas.recaudo_permitido === true,
    evento: texto(reglas.evento_facturable),
    flete: texto(reglas.flete_por_envio),
    multaTipo: texto(multa.tipo) || SIN_MULTA,
    multaValor: texto(multa.valor),
    pqrPlazo: texto(reglas.pqr_plazo_habiles),
    pqrRecurso: texto(reglas.pqr_recurso_plazo_habiles),
    controles: controlesDe(reglas.controles_calidad),
    plantilla: texto(formato.plantilla),
    envioDiario: formato.envio_diario === true,
    modalidad,
  };
}

/** Los controles con algún valor propio; sin ninguno viaja null y la API aplica sus valores por defecto. */
function controlesParaEnviar(controles: Controles): Dato | null {
  const salida: Dato = {};
  for (const [control, valores] of Object.entries(controles)) {
    const enviados: Dato = {};
    for (const [clave, valor] of Object.entries(valores)) {
      if (typeof valor === "boolean") enviados[clave] = valor;
      else if (valor.trim() !== "") enviados[clave] = UMBRALES[control]?.find((u) => u.clave === clave)?.numero ? Number(valor) : valor.trim();
    }
    if (Object.keys(enviados).length > 0) salida[control] = enviados;
  }
  return Object.keys(salida).length > 0 ? salida : null;
}

/** Cuerpo de la API a partir del estado: mismas claves que el esquema, vacíos como null. */
function armar(e: Estado): ContratoEntrada {
  const conVentana = e.ventanaDesde.trim() !== "" || e.ventanaHasta.trim() !== "";
  const conMulta = e.multaTipo !== SIN_MULTA;
  const reglas = {
    intentos_max: numero(e.intentosMax),
    intentos_ventana_dias: numero(e.intentosVentana),
    plazo_dias: numero(e.plazoDias),
    plazo_habiles: e.plazoHabiles,
    plazo_corte: e.plazoCorte,
    multa: { tipo: conMulta ? e.multaTipo : null, valor: conMulta ? numero(e.multaValor) : null },
    riesgo_perdido_dias: numero(e.riesgoPerdido),
    semaforo_amarillo_horas: numero(e.semaforo),
    pqr_plazo_habiles: numero(e.pqrPlazo),
    pqr_recurso_plazo_habiles: numero(e.pqrRecurso),
    ventana_horaria: conVentana ? { desde: e.ventanaDesde.trim(), hasta: e.ventanaHasta.trim() } : null,
    evidencias_requeridas: e.evidencias,
    receptores_permitidos: e.receptores,
    firma_delegada_permitida: e.firmaDelegada,
    recaudo_permitido: e.recaudo,
    evento_facturable: e.evento,
    flete_por_envio: numero(e.flete),
    controles_calidad: controlesParaEnviar(e.controles),
  };
  return {
    vigente_desde: e.desde,
    // Los tipos generados son estrictos con campos que la API valida; el cuerpo conserva exactamente sus claves.
    reglas: reglas as unknown as ContratoEntrada["reglas"],
    formato_reporte: { plantilla: e.plantilla, envio_diario: e.envioDiario } as ContratoEntrada["formato_reporte"],
    modalidad_legal: e.modalidad.modalidad as ContratoEntrada["modalidad_legal"],
    operador_responsable:
      e.modalidad.modalidad === "SUBCONTRATISTA"
        ? { razon_social: e.modalidad.razonSocial.trim(), nit: e.modalidad.nit.trim() }
        : null,
  };
}

/** Solo las claves del contrato cuyo valor cambió respecto al estado con que abrió el formulario. */
function cambiosEntre(antes: ContratoEntrada, despues: ContratoEntrada): ContratoCambios {
  const cambios: Record<string, unknown> = {};
  for (const clave of Object.keys(despues) as (keyof ContratoEntrada)[]) {
    if (JSON.stringify(antes[clave]) !== JSON.stringify(despues[clave])) cambios[clave] = despues[clave];
  }
  return cambios as ContratoCambios;
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-3 rounded-control border border-line p-3">
      <legend className="px-1 text-sm font-bold text-ink">{titulo}</legend>
      {children}
    </fieldset>
  );
}

/** Lista de casillas sobre un conjunto de códigos de la API. */
function Casillas({
  titulo,
  opciones,
  elegidos,
  alCambiar,
  error,
}: {
  titulo: string;
  opciones: { valor: string; texto: string }[];
  elegidos: string[];
  alCambiar: (elegidos: string[]) => void;
  error?: string;
}) {
  return (
    <div role="group" aria-label={titulo} className="flex flex-col">
      <span className="text-sm font-bold text-ink">{titulo}</span>
      {opciones.map((o) => (
        <Casilla
          key={o.valor}
          etiqueta={o.texto}
          marcada={elegidos.includes(o.valor)}
          alCambiar={(marcada) => alCambiar(marcada ? [...elegidos, o.valor] : elegidos.filter((x) => x !== o.valor))}
        />
      ))}
      {error ? <p className="text-sm text-estado-error">{error}</p> : null}
    </div>
  );
}

function ControlesCalidad({
  controles,
  sistema,
  alCambiar,
  error,
}: {
  controles: Controles;
  /** Umbrales del sistema (`opciones.umbrales_calidad`): lo que rige donde el contrato no fija el suyo. */
  sistema: Dato;
  alCambiar: (controles: Controles) => void;
  error?: string;
}) {
  const delSistema = (control: string, clave: string) => dato(sistema[control])[clave];
  const poner = (control: string, clave: string, valor: boolean | string) => {
    const propios = { ...controles[control], [clave]: valor };
    if (valor === "") delete propios[clave];
    alCambiar({ ...controles, [control]: propios });
  };
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted">Lo que dejes en blanco usa el valor por defecto del sistema.</p>
      {error ? <Aviso tipo="error">{error}</Aviso> : null}
      {Object.keys(TEXTO_CONTROL).map((control) => (
        <div key={control} className="flex flex-col gap-2 border-l-4 border-line pl-3">
          <Casilla
            etiqueta={textoControl(control)}
            marcada={(controles[control]?.activo ?? delSistema(control, "activo")) !== false}
            alCambiar={(activo) => poner(control, "activo", activo)}
          />
          {(UMBRALES[control] ?? []).map((u) => (
            <Campo
              key={u.clave}
              etiqueta={`${textoControl(control)}: ${u.etiqueta}`}
              type={u.numero ? "number" : "text"}
              inputMode={u.numero ? "decimal" : undefined}
              placeholder={"Por defecto: " + texto(delSistema(control, u.clave))}
              value={texto(controles[control]?.[u.clave])}
              onChange={(e) => poner(control, u.clave, e.target.value)}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

/**
 * Reglas de un contrato (D-10, R02). Todo se arma desde las opciones de la API (`useOpcionesContrato`): valores por
 * defecto, receptores, estados facturables, tipos de multa, plantillas y modalidades. Sin rangos ni reglas aquí
 * (regla 5): la API valida y sus errores por campo (`reglas.intentos_max`) se muestran junto al campo.
 * `inicial` es el contrato que se edita. `plantilla` es el contrato abierto de la cuenta: un contrato nuevo parte de sus
 * reglas, formato y modalidad (cambiar una regla = contrato nuevo, D-07) y solo la fecha queda vacía. Sin ninguno de
 * los dos se parte de `opciones.defecto`.
 */
export function FormularioContrato({
  opciones,
  inicial,
  plantilla,
  titulo,
  textoGuardar,
  ocupado,
  error,
  alCerrar,
  alEnviar,
}: {
  opciones: Opciones;
  inicial?: Contrato;
  plantilla?: Contrato;
  titulo: string;
  textoGuardar: string;
  ocupado: boolean;
  error: unknown;
  alCerrar: () => void;
  /** `cambios` trae solo lo que la persona modificó (para el PATCH de un contrato programado). */
  alEnviar: (entrada: ContratoEntrada, cambios: ContratoCambios) => void;
}) {
  const [estadoInicial] = useState<Estado>(() => {
    const origen = inicial ?? plantilla;
    const operador = dato(origen?.operador_responsable);
    return estadoDe(
      origen ? origen.reglas : opciones.defecto,
      origen ? origen.formato_reporte : { plantilla: opciones.plantillas_formato[0] },
      inicial?.vigente_desde ?? "",
      {
        modalidad: origen?.modalidad_legal ?? "",
        razonSocial: texto(operador.razon_social),
        nit: texto(operador.nit),
      },
    );
  });
  const [e, setE] = useState<Estado>(estadoInicial);
  const [calidadAbierta, setCalidadAbierta] = useState(false);
  const poner = (cambios: Partial<Estado>) => setE((previo) => ({ ...previo, ...cambios }));

  const errorApi = error instanceof ErrorApi ? error : undefined;
  const campos = errorApi?.campos ?? {};
  const err = (campo: string) => campos[`reglas.${campo}`];
  // El error de fecha retroactiva no trae campo: se lleva junto a «Vigente desde».
  const errorDesde = campos.vigente_desde ?? (errorApi?.message === "CONTRATO_RETROACTIVO" ? errorApi.detalle : undefined);
  const errorGeneral = error !== undefined && error !== null && Object.keys(campos).length === 0 && errorDesde === undefined;
  const valido = e.desde !== "" && e.modalidad.modalidad !== "";
  // Un contrato viejo puede traer un estado que ya no se factura: se muestra para que la persona lo cambie.
  const estadosFacturables =
    e.evento === "" || opciones.estados_facturables.includes(e.evento)
      ? opciones.estados_facturables
      : [...opciones.estados_facturables, e.evento];

  const idAyudaPqr = useId();
  // Ayuda de una sección para sus campos: `aria-describedby` propio reemplaza el de `Campo`, así que incluye su error.
  const descrito = (campo: string, idAyuda: string) => ({
    id: `${idAyuda}-${campo}`,
    "aria-describedby": err(campo) ? `${idAyuda}-${campo}-error ${idAyuda}` : idAyuda,
  });

  const numeroCampo = (etiqueta: string, valor: string, clave: keyof Estado, campo: string, ayuda?: string, idAyuda?: string) => (
    <Campo
      {...(idAyuda ? descrito(campo, idAyuda) : {})}
      etiqueta={etiqueta}
      type="number"
      inputMode="decimal"
      ayuda={ayuda}
      value={valor}
      onChange={(ev) => poner({ [clave]: ev.target.value })}
      error={err(campo)}
    />
  );

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo={titulo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() => {
            const entrada = armar(e);
            alEnviar(entrada, cambiosEntre(armar(estadoInicial), entrada));
          }}
          habilitado={valido}
          ocupado={ocupado}
          textoGuardar={textoGuardar}
        />
      }
    >
      <div className="flex max-h-[60vh] flex-col gap-4 overflow-y-auto pr-1">
        <Seccion titulo="Vigencia">
          <Campo etiqueta="Vigente desde" type="date" value={e.desde} onChange={(ev) => poner({ desde: ev.target.value })} error={errorDesde} />
        </Seccion>

        <Seccion titulo="Plazo">
          {numeroCampo("Plazo en días", e.plazoDias, "plazoDias", "plazo_dias", "Vacío significa sin plazo.")}
          <Casilla
            etiqueta="Cuenta solo días hábiles"
            marcada={e.plazoHabiles}
            alCambiar={(plazoHabiles) => poner({ plazoHabiles })}
            ayuda="No cuenta sábados, domingos ni festivos de Colombia. Rige para los envíos nuevos."
          />
          <Selector
            etiqueta="Corte del plazo"
            valor={e.plazoCorte}
            alCambiar={(plazoCorte) => poner({ plazoCorte })}
            opciones={["fin_de_dia", "horas"].map((v) => ({ valor: v, texto: TEXTO_CORTE[v] ?? v }))}
            error={err("plazo_corte") ?? err("plazo_habiles")}
          />
          {numeroCampo("Días para dar el envío por perdido", e.riesgoPerdido, "riesgoPerdido", "riesgo_perdido_dias")}
          {numeroCampo("Horas del semáforo amarillo", e.semaforo, "semaforo", "semaforo_amarillo_horas")}
        </Seccion>

        <Seccion titulo="Intentos">
          {numeroCampo("Intentos máximos", e.intentosMax, "intentosMax", "intentos_max")}
          {numeroCampo("Ventana de intentos en días", e.intentosVentana, "intentosVentana", "intentos_ventana_dias")}
        </Seccion>

        <Seccion titulo="Entrega">
          <Casillas
            titulo="Receptores permitidos"
            opciones={opciones.receptores.map((r) => ({ valor: r.codigo, texto: r.nombre }))}
            elegidos={e.receptores}
            alCambiar={(receptores) => poner({ receptores })}
            error={err("receptores_permitidos")}
          />
          <Casillas
            titulo="Evidencias requeridas"
            opciones={EVIDENCIAS}
            elegidos={e.evidencias}
            alCambiar={(evidencias) => poner({ evidencias })}
            error={err("evidencias_requeridas")}
          />
          <Casilla etiqueta="Permite firma delegada" marcada={e.firmaDelegada} alCambiar={(firmaDelegada) => poner({ firmaDelegada })} />
          <Campo
            etiqueta="Ventana horaria desde (HH:MM)"
            value={e.ventanaDesde}
            onChange={(ev) => poner({ ventanaDesde: ev.target.value })}
            error={err("ventana_horaria") ?? err("ventana_horaria.desde")}
          />
          <Campo
            etiqueta="Ventana horaria hasta (HH:MM)"
            value={e.ventanaHasta}
            onChange={(ev) => poner({ ventanaHasta: ev.target.value })}
            error={err("ventana_horaria.hasta")}
          />
        </Seccion>

        <Seccion titulo="Recaudo y facturación">
          <Casilla etiqueta="Permite recaudo" marcada={e.recaudo} alCambiar={(recaudo) => poner({ recaudo })} />
          <Selector
            etiqueta="Estado que se factura"
            valor={e.evento}
            alCambiar={(evento) => poner({ evento })}
            opciones={estadosFacturables.map((v) => ({ valor: v, texto: v }))}
            error={err("evento_facturable")}
          />
        </Seccion>

        <Seccion titulo="Multa y flete">
          <Selector
            etiqueta="Tipo de multa"
            valor={e.multaTipo}
            alCambiar={(multaTipo) => poner({ multaTipo })}
            opciones={[
              { valor: SIN_MULTA, texto: "Sin multa" },
              ...opciones.tipos_multa.map((v) => ({ valor: v, texto: TEXTO_MULTA[v] ?? v })),
            ]}
            error={err("multa.tipo") ?? err("multa")}
          />
          {e.multaTipo !== SIN_MULTA ? numeroCampo("Valor de la multa", e.multaValor, "multaValor", "multa.valor") : null}
          {numeroCampo("Flete por envío", e.flete, "flete", "flete_por_envio", "Base para calcular la multa; no es la tarifa. Vacío si el contrato no define flete.")}
        </Seccion>

        <Seccion titulo="PQR">
          {numeroCampo("Plazo de respuesta en días hábiles", e.pqrPlazo, "pqrPlazo", "pqr_plazo_habiles", undefined, idAyudaPqr)}
          {numeroCampo("Plazo del recurso en días hábiles", e.pqrRecurso, "pqrRecurso", "pqr_recurso_plazo_habiles", undefined, idAyudaPqr)}
          <p id={idAyudaPqr} className="text-sm text-muted">
            Los días hábiles no cuentan sábados, domingos ni festivos.
          </p>
        </Seccion>

        <Seccion titulo="Calidad">
          <Boton
            type="button"
            variante="secundario"
            aria-expanded={calidadAbierta}
            onClick={() => setCalidadAbierta((a) => !a)}
          >
            {calidadAbierta ? "Ocultar controles de calidad" : "Ver controles de calidad"}
          </Boton>
          {calidadAbierta ? (
            <ControlesCalidad
              controles={e.controles}
              sistema={dato(opciones.umbrales_calidad)}
              alCambiar={(controles) => poner({ controles })}
              error={err("controles_calidad") ?? campos.reglas}
            />
          ) : null}
        </Seccion>

        <Seccion titulo="Formato de reporte">
          <Selector
            etiqueta="Plantilla del reporte"
            valor={e.plantilla}
            alCambiar={(plantilla) => poner({ plantilla })}
            opciones={opciones.plantillas_formato.map((v) => ({ valor: v, texto: TEXTO_PLANTILLA[v] ?? v }))}
            error={campos["formato_reporte.plantilla"]}
          />
          <Casilla
            etiqueta="Enviar el reporte diario por correo"
            marcada={e.envioDiario}
            alCambiar={(envioDiario) => poner({ envioDiario })}
            ayuda="Sale cada día hacia las 7:00 y cubre el día anterior. Llega a los correos de notificación de la cuenta o, si no hay, a sus administradores activos."
            error={campos["formato_reporte.envio_diario"]}
          />
        </Seccion>

        <Seccion titulo="Modalidad legal">
          <CamposModalidad
            valores={e.modalidad}
            modalidades={opciones.modalidades}
            alCambiar={(c) => poner({ modalidad: { ...e.modalidad, ...c } })}
            campos={campos}
          />
        </Seccion>
      </div>
      <LineaSinConexion />
      {errorGeneral ? <Aviso tipo="error">{textoFallo(error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}
