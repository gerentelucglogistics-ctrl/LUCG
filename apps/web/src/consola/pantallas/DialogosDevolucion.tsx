import { AreaTexto, Aviso, Boton, Campo, Dialogo, DialogoConfirmacion, Esqueleto, GrupoOpciones, Selector } from "@lucg/ui";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useIntencion } from "../lib/clave";
import {
  useAbrirLote,
  useCancelarDevolucion,
  useCuentasPorDevolver,
  useDevolverEnvio,
  usePropuestaDevolucion,
  useSalidaLote,
  type AccionDevolucion,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaHora, horaBogotaAIso } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  MAX_MOTIVO,
  MODALIDAD_SALIDA,
  TEXTOS_ABRIR_LOTE,
  TEXTOS_CANCELAR,
  TEXTOS_DEVOLVER,
  TEXTOS_LOTE,
  TEXTOS_SALIDA,
  loteAbiertoDelRechazo,
  rutaLoteDevolucion,
  textoErrorDevolucion,
  type EstadoLote,
  type ModalidadSalida,
} from "../lib/textosDevolucion";
import { useParamsUrl } from "../lib/useParamsUrl";

// Devoluciones (4.1; UI-SPEC, superficies 1 y 4). Solo recogen datos y muestran lo que responde la API: qué bultos
// entran, el motivo derivado, si exige observación y si la hora vale lo decide ella (regla 5); aquí solo se mira que
// lo obligatorio no vaya vacío. El contenido se monta al abrir; la `Idempotency-Key` sale del cuerpo (`useIntencion`):
// fija al reintentar los mismos datos y nueva si cambian (regla 4).

export type EnvioDevolucion = { envio_id: string; guia: string };
export type DecisionDevolucion = { accion: AccionDevolucion; envio: EnvioDevolucion };

const alCerrarRadix = (alCerrar: () => void) => (abierto: boolean) => (abierto ? undefined : alCerrar());
/** El texto del campo sin espacios; vacío no se manda. */
const opcional = (texto: string) => texto.trim() || undefined;

// --- devolver ---

type PropsDevolver = {
  /** null: cerrado. */
  envio: EnvioDevolucion | null;
  alCerrar: () => void;
  /** Con el texto de éxito para la pantalla. */
  alDevuelto: (texto: string) => void;
};

export function DialogoDevolver({ envio, ...props }: PropsDevolver) {
  return envio ? <ContenidoDevolver key={envio.envio_id} envio={envio} {...props} /> : null;
}

function ContenidoDevolver({ envio, alCerrar, alDevuelto }: PropsDevolver & { envio: EnvioDevolucion }) {
  const T = TEXTOS_DEVOLVER;
  const intencion = useIntencion();
  const propuesta = usePropuestaDevolucion(envio.envio_id);
  const devolver = useDevolverEnvio();
  const [motivo, setMotivo] = useState("");
  const [observacion, setObservacion] = useState("");
  const [falta, setFalta] = useState<{ motivo?: string; observacion?: string }>({});
  const p = propuesta.data;

  function guardar() {
    if (!p) return;
    // Si el motivo pasó a ser derivado con el diálogo abierto, lo elegido antes ya no va.
    const elegido = p.motivo_derivado ? undefined : p.motivos.find((m) => m.codigo === motivo);
    const nota = opcional(observacion);
    const faltan = {
      motivo: !p.motivo_derivado && !elegido ? T.faltaMotivo : undefined,
      observacion: elegido?.exige_observacion && !nota ? T.faltaObservacion : undefined,
    };
    setFalta(faltan);
    if (faltan.motivo || faltan.observacion) return;
    const datos = { envio_id: envio.envio_id, motivo_codigo: elegido?.codigo, observacion: nota };
    devolver.mutate({ ...datos, clave: intencion(datos).clave }, { onSuccess: () => alDevuelto(T.exito(envio.guia)) });
  }

  const api = devolver.error instanceof ErrorApi ? devolver.error : undefined;
  const errorMotivo =
    falta.motivo ??
    (api?.message === "MOTIVO_REQUERIDO" || api?.message === "MOTIVO_INVALIDO"
      ? textoErrorDevolucion(api, T.fallo)
      : api?.campos.motivo_codigo);
  const errorObservacion =
    falta.observacion ?? (api?.message === "OBSERVACION_REQUERIDA" ? T.faltaObservacion : api?.campos.observacion);
  const errorGeneral =
    devolver.isError && !errorMotivo && !errorObservacion ? textoErrorDevolucion(devolver.error, T.fallo) : null;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={alCerrarRadix(alCerrar)}
      titulo={T.titulo}
      descripcion={p ? T.descripcion(p.guia, p.cuenta) : undefined}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={p !== undefined}
          ocupado={devolver.isPending}
          textoGuardar={T.confirmar}
          textoVolver={T.volver}
        />
      }
    >
      {p ? (
        <>
          <Aviso tipo="info">{T.alcance(p.bultos_que_entran.length, p.total_bultos)}</Aviso>
          {p.motivo_derivado ? (
            <Campo
              etiqueta={T.motivo}
              ayuda={T.ayudaMotivoDerivado}
              error={errorMotivo}
              value={p.motivo_derivado.texto}
              readOnly
            />
          ) : (
            <Selector
              etiqueta={T.motivo}
              valor={motivo}
              alCambiar={setMotivo}
              error={errorMotivo}
              opciones={p.motivos.map((m) => ({ valor: m.codigo, texto: m.nombre }))}
            />
          )}
          <AreaTexto
            etiqueta={T.observacion}
            maxLength={500}
            value={observacion}
            error={errorObservacion}
            onChange={(e) => setObservacion(e.target.value)}
          />
        </>
      ) : propuesta.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void propuesta.refetch()}>
              {TEXTOS_LOTE.reintentar}
            </Boton>
          }
        >
          {textoErrorDevolucion(propuesta.error, T.cargaFallida)}
        </Aviso>
      ) : (
        <div role="status" className="flex flex-col gap-2">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-5 w-full" />
          <Esqueleto className="h-5 w-2/3" />
        </div>
      )}
      <LineaSinConexion />
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- cancelar la devolución (D-06) ---

type PropsCancelar = {
  /** null: cerrado. El componente sigue montado para mostrar el fallo y reintentar con la misma clave. */
  envio: EnvioDevolucion | null;
  alCerrar: () => void;
  alCancelada: (texto: string) => void;
};

export function DialogoCancelarDevolucion({ envio, alCerrar, alCancelada }: PropsCancelar) {
  const T = TEXTOS_CANCELAR;
  const intencion = useIntencion();
  const cancelar = useCancelarDevolucion();
  const [intento, setIntento] = useState<{ envio: EnvioDevolucion; motivo: string } | null>(null);

  function enviar(nuevo: { envio: EnvioDevolucion; motivo: string }) {
    setIntento(nuevo);
    const datos = { envio_id: nuevo.envio.envio_id, motivo: nuevo.motivo };
    const { clave } = intencion(datos);
    cancelar.mutate(
      { ...datos, clave },
      {
        onSuccess: () => {
          intencion.olvidar(clave);
          alCancelada(T.exito(nuevo.envio.guia));
        },
      },
    );
  }

  return (
    <>
      {envio ? (
        <ConfirmacionCancelar
          envio={envio}
          alCerrar={alCerrar}
          alConfirmar={(motivo) => enviar({ envio, motivo })}
        />
      ) : null}
      {!envio && intento && cancelar.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => enviar(intento)}>
              {TEXTOS_LOTE.reintentar}
            </Boton>
          }
        >
          {textoErrorDevolucion(cancelar.error, T.fallo)}
        </Aviso>
      ) : null}
    </>
  );
}

/** La propuesta es la que sabe de qué lote abierto saldría: las filas de las listas no lo traen. */
function ConfirmacionCancelar({
  envio,
  alCerrar,
  alConfirmar,
}: {
  envio: EnvioDevolucion;
  alCerrar: () => void;
  alConfirmar: (motivo: string) => void;
}) {
  const T = TEXTOS_CANCELAR;
  const lote = usePropuestaDevolucion(envio.envio_id).data?.lote;
  return (
    <DialogoConfirmacion
      abierto
      alCambiarAbierto={alCerrarRadix(alCerrar)}
      titulo={T.titulo}
      cuerpo={T.cuerpo(envio.guia, lote?.numero)}
      textoVolver={T.volver}
      textoConfirmar={T.confirmar}
      variante="peligro"
      pideMotivo
      maxMotivo={MAX_MOTIVO}
      alConfirmar={(motivo) => motivo && alConfirmar(motivo)}
    />
  );
}

// --- las acciones de una fila o de la ficha del envío (D-05) ---

/** Un botón por acción; `acciones` llega de la API y ya cruzada con los permisos (`useAccionesDevolucion`). */
export function BotonesDevolucion({
  envio,
  acciones,
  disabled,
  alElegir,
}: {
  envio: EnvioDevolucion;
  acciones: AccionDevolucion[];
  disabled: boolean;
  alElegir: (decision: DecisionDevolucion) => void;
}) {
  return acciones.map((accion, i) => {
    const devolver = accion === "DEVOLVER";
    return (
      <Boton
        // Por posición: al terminar, el botón pasa a ser el de la otra acción sin desmontarse y conserva el foco.
        key={i}
        variante="secundario"
        disabled={disabled}
        aria-label={(devolver ? TEXTOS_DEVOLVER : TEXTOS_CANCELAR).nombreBoton(envio.guia)}
        onClick={() => alElegir({ accion, envio })}
      >
        {devolver ? TEXTOS_DEVOLVER.boton : TEXTOS_CANCELAR.titulo}
      </Boton>
    );
  });
}

/** Los dos diálogos de la decisión. Va donde la pantalla muestra sus avisos: ahí sale el fallo de una cancelación. */
export function DialogosDecisionDevolucion({
  decision,
  alCerrar,
  alHecho,
}: {
  decision: DecisionDevolucion | null;
  alCerrar: () => void;
  alHecho: (texto: string) => void;
}) {
  const hecho = (texto: string) => {
    alCerrar();
    alHecho(texto);
  };
  return (
    <>
      <DialogoDevolver
        envio={decision?.accion === "DEVOLVER" ? decision.envio : null}
        alCerrar={alCerrar}
        alDevuelto={hecho}
      />
      <DialogoCancelarDevolucion
        envio={decision?.accion === "CANCELAR" ? decision.envio : null}
        alCerrar={alCerrar}
        // La confirmación ya se cerró: solo queda avisar, sin cerrar lo que se haya abierto después.
        alCancelada={alHecho}
      />
    </>
  );
}

// --- abrir lote ---

type PropsAbrirLote = { abierto: boolean; alCerrar: () => void };

export function DialogoAbrirLote({ abierto, alCerrar }: PropsAbrirLote) {
  return abierto ? <ContenidoAbrirLote alCerrar={alCerrar} /> : null;
}

function ContenidoAbrirLote({ alCerrar }: { alCerrar: () => void }) {
  const T = TEXTOS_ABRIR_LOTE;
  const intencion = useIntencion();
  const { conCuenta } = useParamsUrl();
  const navegar = useNavigate();
  const cuentas = useCuentasPorDevolver();
  const abrir = useAbrirLote();
  const [cuenta, setCuenta] = useState("");
  const [referencia, setReferencia] = useState("");

  function guardar() {
    const datos = { cuenta_id: cuenta, referencia_aliado: opcional(referencia) };
    abrir.mutate(
      { ...datos, clave: intencion(datos).clave },
      {
        onSuccess: (lote) => {
          alCerrar();
          navegar(rutaLoteDevolucion(lote.id, conCuenta));
        },
      },
    );
  }

  const api = abrir.error instanceof ErrorApi ? abrir.error : undefined;
  const errorReferencia = api?.campos.referencia_aliado;
  const abiertoYa = loteAbiertoDelRechazo(abrir.error);

  return (
    <Dialogo
      abierto
      alCambiarAbierto={alCerrarRadix(alCerrar)}
      titulo={T.titulo}
      descripcion={T.descripcion}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={cuenta !== ""}
          ocupado={abrir.isPending}
          textoGuardar={T.confirmar}
          textoVolver={T.volver}
        />
      }
    >
      <Selector
        etiqueta={T.cuenta}
        valor={cuenta}
        alCambiar={setCuenta}
        disabled={cuentas.isPending}
        ayuda={cuentas.isPending ? T.cargandoCuentas : undefined}
        opciones={(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: T.opcionCuenta(c.nombre, c.envios_por_devolver) }))}
      />
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      {cuentas.data?.length === 0 ? <Aviso tipo="info">{T.sinCuentas}</Aviso> : null}
      <Campo
        etiqueta={T.referencia}
        maxLength={100}
        autoComplete="off"
        value={referencia}
        error={errorReferencia}
        onChange={(e) => setReferencia(e.target.value)}
      />
      <LineaSinConexion />
      {abrir.isError && !errorReferencia ? (
        <Aviso tipo="error">
          <span className="block">{textoErrorDevolucion(abrir.error, T.fallo)}</span>
          {abiertoYa ? (
            <Link to={rutaLoteDevolucion(abiertoYa.id, conCuenta)} className={ENLACE} onClick={alCerrar}>
              {T.irAlAbierto}
            </Link>
          ) : null}
        </Aviso>
      ) : null}
    </Dialogo>
  );
}

// --- registrar salida (D-09) ---

type PropsSalida = {
  lote: { id: string; estado: EstadoLote };
  abierto: boolean;
  alCerrar: () => void;
  alRegistrada: () => void;
};

export function DialogoSalidaLote({ abierto, ...props }: PropsSalida) {
  return abierto ? <ContenidoSalida {...props} /> : null;
}

/** La hora actual de Bogotá en la forma de un `<input type="datetime-local">`. */
const ahoraEnBogota = () => fechaHora(new Date().toISOString()).replace(" ", "T");

function ContenidoSalida({ lote, alCerrar, alRegistrada }: Omit<PropsSalida, "abierto">) {
  const T = TEXTOS_SALIDA;
  const intencion = useIntencion();
  const salida = useSalidaLote(lote.id);
  // Listo para recoger, la modalidad ya está fijada: solo falta la hora en que la cuenta se lo llevó.
  const listo = lote.estado === "LISTO_PARA_RECOGER";
  const [modalidad, setModalidad] = useState<ModalidadSalida | "">(listo ? "CUENTA_RECOGE" : "");
  const [hora, setHora] = useState(ahoraEnBogota);
  const [datos, setDatos] = useState({ transportador: "", placa: "", guia_transportador: "" });
  const conTransportador = modalidad === "LUCG_ENVIA";
  const pideHora = listo || conTransportador;
  const salidaEn = horaBogotaAIso(hora);

  function guardar() {
    if (modalidad === "") return;
    const cuerpo = {
      modalidad,
      ...(conTransportador
        ? {
            transportador: opcional(datos.transportador),
            placa: opcional(datos.placa),
            guia_transportador: opcional(datos.guia_transportador),
          }
        : {}),
      ...(pideHora ? { salida_en: salidaEn } : {}),
    };
    salida.mutate({ ...cuerpo, clave: intencion(cuerpo).clave }, { onSuccess: alRegistrada });
  }

  const api = salida.error instanceof ErrorApi ? salida.error : undefined;
  const rechazoHora =
    api?.message === "HORA_SALIDA_INVALIDA" ? textoErrorDevolucion(api, T.fallo) : api?.campos.salida_en;
  const errorHora = pideHora ? rechazoHora : undefined;
  const conErrorDeCampo =
    errorHora ?? api?.campos.transportador ?? api?.campos.placa ?? api?.campos.guia_transportador;
  const campo = (nombre: keyof typeof datos, etiqueta: string) => (
    <Campo
      etiqueta={etiqueta}
      autoComplete="off"
      value={datos[nombre]}
      error={api?.campos[nombre]}
      onChange={(e) => setDatos({ ...datos, [nombre]: e.target.value })}
    />
  );

  return (
    <Dialogo
      abierto
      alCambiarAbierto={alCerrarRadix(alCerrar)}
      titulo={T.titulo}
      descripcion={T.custodia}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={modalidad !== "" && (!pideHora || salidaEn !== null)}
          ocupado={salida.isPending}
          textoGuardar={listo || modalidad === "" ? T.titulo : MODALIDAD_SALIDA[modalidad].confirmar}
          textoVolver={T.volver}
        />
      }
    >
      {listo ? null : (
        <GrupoOpciones
          etiqueta={T.modalidad}
          valor={modalidad}
          alCambiar={(v) => {
            setModalidad(v as ModalidadSalida);
            // El rechazo era de la otra modalidad.
            if (salida.isError) salida.reset();
          }}
          opciones={Object.entries(MODALIDAD_SALIDA).map(([valor, m]) => ({ valor, texto: m.texto, detalle: m.detalle }))}
        />
      )}
      {conTransportador ? (
        <>
          {campo("transportador", T.transportador)}
          {campo("placa", T.placa)}
          {campo("guia_transportador", T.guiaTransportador)}
        </>
      ) : null}
      {pideHora ? (
        <Campo
          etiqueta={T.hora}
          type="datetime-local"
          value={hora}
          error={errorHora}
          onChange={(e) => setHora(e.target.value)}
        />
      ) : null}
      <LineaSinConexion />
      {salida.isError && !conErrorDeCampo ? (
        // La API exige la hora y aquí no se pide: el lote ya no está como cuando se abrió el diálogo.
        <Aviso tipo="error">{rechazoHora ? T.loteCambio : textoErrorDevolucion(salida.error, T.fallo)}</Aviso>
      ) : null}
    </Dialogo>
  );
}
