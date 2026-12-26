import { AreaTexto, Aviso, Boton, Campo, Casilla, Dialogo, Selector } from "@lucg/ui";
import { useEffect, useRef, useState } from "react";
import { CampoAdjunto } from "../lib/CampoAdjunto";
import { CamposClase, SeccionEnvio, SelectorCuenta } from "../lib/CamposPqr";
import { useIntencion } from "../lib/clave";
import { ErrorCuentas, LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  useCorregirPqr,
  useCuentasAdmin,
  useReabrirPqr,
  useResponderPqr,
  useResponsablePqr,
  useResponsablesPqr,
  useSiniestroPqr,
  useSubirAdjuntoPqr,
  type CanalPqr,
  type ClasePqr,
  type MotivoReclamo,
  type PqrDetalle,
} from "../lib/consultas";
import { ELIGE, llevaValor, NINGUNA, opciones, rechazoDeCampo, useBuscadorEnvio } from "../lib/datosPqr";
import { ErrorApi } from "../lib/errores";
import { hoyEnBogota, valorParaCampo, valorPesosValido } from "../lib/formato";
import { TEXTOS_SINIESTRO } from "../lib/textosDevolucion";
import {
  CANAL_PQR,
  FALTAS_PQR,
  TEXTO_ERROR,
  TEXTOS_CORRECCION_PQR as C,
  TEXTOS_NUEVA_PQR,
  TEXTOS_REAPERTURA_PQR,
  TEXTOS_RESPONSABLE_PQR as R,
  TEXTOS_RESPUESTA_PQR as P,
  TEXTOS_SINIESTRO_PQR as S,
  textoErrorPqr,
} from "../lib/textosPqr";
import { useAdjunto } from "../lib/useAdjunto";
import { useEnLinea } from "../lib/useEnLinea";

// Cambiar responsable, corregir datos, responder, reabrir y declarar siniestro (D-02 a D-05). Se montan al abrir; cada
// uno trabaja sobre la ficha que había al abrirlo (`useFichaVista`) y solo pasa a la vigente cuando la API rechaza con
// `PQR_CAMBIADA` o `SINIESTRO_NO_ADMITIDO`: entonces lo que no se tocó la sigue y lo escrito se conserva. Las reglas, el plazo y los permisos son
// de la API (regla 5); la clave sale del cuerpo (regla 4).

type PropsDialogoPqr = {
  pqr: PqrDetalle;
  alCerrar: () => void;
  /** Con el texto de éxito para el detalle. */
  alHecho: (texto: string) => void;
};

/**
 * La ficha con la que se armó lo que se va a mandar. La del detalle se recarga sola (al volver a la pestaña y tras cada
 * escritura, también fallida): seguirla cambiaría la `version` sin avisar, pisando lo de otra persona, y daría otra
 * clave a un reintento cuya respuesta se perdió. `PQR_CAMBIADA` y `SINIESTRO_NO_ADMITIDO`, que no escribieron nada, la
 * ponen al día ya con su aviso en pantalla.
 */
function useFichaVista(vigente: PqrDetalle, error: unknown): PqrDetalle {
  const [vista, setVista] = useState<{ pqr: PqrDetalle; rechazo: unknown }>({ pqr: vigente, rechazo: null });
  // Una vez por rechazo y cuando la ficha nueva ya llegó, que puede ser después que el error.
  const codigo = codigoDe(error);
  // Un bulto deja de admitir el siniestro sin que suba la `version`: ahí se compara la ficha.
  const cambio =
    codigo === "SINIESTRO_NO_ADMITIDO"
      ? vigente !== vista.pqr
      : codigo === "PQR_CAMBIADA" && vigente.version !== vista.pqr.version;
  const atrasada = cambio && vista.rechazo !== error;
  if (atrasada) setVista({ pqr: vigente, rechazo: error });
  return vista.pqr;
}

export function DialogoResponsable({ pqr: vigente, alCerrar, alHecho }: PropsDialogoPqr) {
  const responsables = useResponsablesPqr();
  const cambiar = useResponsablePqr(vigente.id);
  const pqr = useFichaVista(vigente, cambiar.error);
  const intencion = useIntencion();
  const [elegido, setElegido] = useState<string | null>(null);
  const responsable = elegido ?? pqr.responsable?.id ?? "";

  function guardar() {
    const cuerpo = { responsable_id: responsable, version: pqr.version };
    cambiar.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      { onSuccess: (p) => alHecho(R.exito(p.responsable?.nombre ?? "")) },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={R.titulo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={responsable !== ""}
          ocupado={cambiar.isPending}
          textoGuardar={R.confirmar}
          textoVolver={TEXTOS_NUEVA_PQR.volver}
        />
      }
    >
      <Selector
        etiqueta={R.responsable}
        opciones={(responsables.data ?? []).map((r) => ({ valor: r.id, texto: r.nombre }))}
        valor={responsable}
        alCambiar={setElegido}
        disabled={cambiar.isPending}
      />
      {responsables.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void responsables.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar los responsables.
        </Aviso>
      ) : null}
      {cambiar.isError ? <Aviso tipo="error">{textoErrorPqr(cambiar.error, R.fallo)}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}

const codigoDe = (e: unknown) => (e instanceof ErrorApi ? e.message : "");

type Campos = "clase" | "quePaso" | "valor" | "envio" | "cuenta" | "fecha" | "motivo";
type Errores = Partial<Record<Campos, string>>;

/** En qué campo cae un rechazo de la API, por el nombre que ella da o por el código. */
const CAMPO_DE_API: Record<string, Campos> = {
  clase: "clase",
  motivo_reclamo: "quePaso",
  valor_declarado: "valor",
  envio_id: "envio",
  cuenta_id: "cuenta",
  fecha: "fecha",
  motivo: "motivo",
  RECLAMO_SIN_ENVIO: "envio",
  ENVIO_INVALIDO: "envio",
  CUENTA_INVALIDA: "cuenta",
  FECHA_FUTURA: "fecha",
  FECHA_ANTERIOR: "fecha",
};

export function DialogoCorregir({ pqr: vigente, alCerrar, alHecho }: PropsDialogoPqr) {
  const corregir = useCorregirPqr(vigente.id);
  const pqr = useFichaVista(vigente, corregir.error);
  const cuentas = useCuentasAdmin(undefined, undefined);
  const intencion = useIntencion();
  const reabierta = pqr.estado === "REABIERTA";
  const actual = {
    clase: pqr.clase as string,
    quePaso: pqr.motivo_reclamo ?? ELIGE,
    valor: valorParaCampo(pqr.valor_declarado),
    cuenta: pqr.cuenta_id ?? NINGUNA,
    // En una reabierta la fecha que manda el plazo, y la que se corrige, es la del recurso.
    fecha: reabierta ? pqr.inicio_plazo : pqr.recibida_en,
  };
  // Solo lo que la persona tocó; el resto se lee de la ficha, también cuando se recarga.
  const [editado, setEditado] = useState<Partial<typeof actual>>({});
  const datos = { ...actual, ...editado };
  const [motivo, setMotivo] = useState("");
  const [faltas, setFaltas] = useState<Errores>({});
  const buscador = useBuscadorEnvio(pqr.envio?.id ?? null, () => setFaltas((f) => ({ ...f, envio: undefined })));
  const { envioId } = buscador;
  const reclamo = datos.clase === "RECLAMO";
  const conValor = llevaValor(datos.clase, datos.quePaso);
  // Lo que no es de ningún campo va sobre los botones.
  const rechazado = corregir.isError ? rechazoDeCampo(corregir.error, CAMPO_DE_API) : null;
  const deApi: Errores | null = rechazado && { [rechazado.campo]: rechazado.texto };
  const errores: Errores = { ...faltas, ...deApi };

  function poner(campo: keyof typeof actual, texto: string) {
    setEditado((antes) => ({ ...antes, [campo]: texto }));
    setFaltas((antes) => ({ ...antes, [campo]: undefined }));
    // Un rechazo de la API deja de decirse al corregir su campo.
    if (deApi && campo in deApi) corregir.reset();
  }

  function guardar() {
    const falta = (si: boolean, texto: string) => (si ? texto : undefined);
    const nuevas: Errores = {
      quePaso: falta(reclamo && datos.quePaso === ELIGE, FALTAS_PQR.quePaso),
      valor: falta(conValor && !valorPesosValido(datos.valor, actual.valor), FALTAS_PQR.valor),
      envio: falta(reclamo && envioId === null, FALTAS_PQR.envio),
      fecha: !datos.fecha ? FALTAS_PQR.fecha : falta(datos.fecha > hoyEnBogota(), FALTAS_PQR.fechaFutura),
      motivo: falta(motivo.trim().length < 10, FALTAS_PQR.motivoCorto),
    };
    setFaltas(nuevas);
    corregir.reset();
    if (Object.values(nuevas).some(Boolean)) return;
    const cuerpo = {
      version: pqr.version,
      motivo: motivo.trim(),
      clase: datos.clase as ClasePqr,
      motivo_reclamo: reclamo ? (datos.quePaso as MotivoReclamo) : null,
      valor_declarado: conValor && datos.valor !== "" ? datos.valor : null,
      envio_id: envioId,
      cuenta_id: envioId !== null || datos.cuenta === NINGUNA ? null : datos.cuenta,
      fecha: datos.fecha,
    };
    corregir.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      { onSuccess: (p) => alHecho(C.exito(p.plazo.vence_en)) },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={C.titulo}
      descripcion={C.cuerpo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado
          ocupado={corregir.isPending}
          textoGuardar={C.confirmar}
          textoVolver={TEXTOS_NUEVA_PQR.volver}
        />
      }
    >
      <fieldset disabled={corregir.isPending} className="flex min-w-0 flex-col gap-4">
        <CamposClase
          clase={datos.clase}
          quePaso={datos.quePaso}
          valor={datos.valor}
          errores={errores}
          alClase={(v) => poner("clase", v)}
          alQuePaso={(v) => poner("quePaso", v)}
          alValor={(v) => poner("valor", v)}
        />
        <div className="flex flex-col gap-2">
          <p className="text-sm font-bold text-ink">
            {reclamo ? TEXTOS_NUEVA_PQR.seccionEnvio : TEXTOS_NUEVA_PQR.envioOpcional}
          </p>
          <SeccionEnvio buscador={buscador} error={errores.envio} excepto={pqr.id} />
        </div>
        {envioId === null && !reclamo ? (
          <SelectorCuenta
            cuentas={cuentas.data}
            valor={datos.cuenta}
            alCambiar={(v) => poner("cuenta", v)}
            error={errores.cuenta}
            conElige={false}
          />
        ) : null}
        {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
        <Campo
          etiqueta={reabierta ? TEXTOS_REAPERTURA_PQR.fecha : C.fecha}
          type="date"
          max={hoyEnBogota()}
          value={datos.fecha}
          error={errores.fecha}
          onChange={(e) => poner("fecha", e.target.value)}
        />
        <AreaTexto
          etiqueta={C.motivo}
          maxLength={1000}
          value={motivo}
          error={errores.motivo}
          onChange={(e) => {
            setMotivo(e.target.value);
            setFaltas((antes) => ({ ...antes, motivo: undefined }));
          }}
        />
      </fieldset>
      {corregir.isError && !deApi ? <Aviso tipo="error">{textoErrorPqr(corregir.error, C.fallo)}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}

const TEXTOS_CARGA = {
  textoCarga: "Arrastra aquí la foto o el PDF de la respuesta, o selecciónalo",
  cambiarArchivo: "Cambiar archivo",
};

/** Los rechazos del archivo se señalan en su campo, no sobre los botones. */
const DEL_ADJUNTO = ["ARCHIVO_INVALIDO", "ARCHIVO_DEMASIADO_GRANDE", "ARCHIVO_NO_ENCONTRADO"];

/** El rechazo de la API que cae en el campo de fecha. */
function errorDeFecha(e: unknown, antes: string): string | undefined {
  if (codigoDe(e) === "FECHA_ANTERIOR") return antes;
  return codigoDe(e) === "FECHA_FUTURA" ? FALTAS_PQR.fechaFutura : undefined;
}

/** Qué le falta a la fecha: vacía, posterior a hoy o anterior a `minima` (las mismas reglas que valida la API). */
function faltaDeFecha(fecha: string, minima: string, vacia: string, antes: string): string | undefined {
  if (!fecha) return vacia;
  if (fecha > hoyEnBogota()) return FALTAS_PQR.fechaFutura;
  return fecha < minima ? antes : undefined;
}

export function DialogoResponder({ pqr: vigente, alCerrar, alHecho }: PropsDialogoPqr) {
  const responder = useResponderPqr(vigente.id);
  const pqr = useFichaVista(vigente, responder.error);
  const subir = useSubirAdjuntoPqr(vigente.id);
  const adjunto = useAdjunto(TEXTO_ERROR.ARCHIVO_INVALIDO!, "respuesta-pqr.jpg");
  const intencion = useIntencion();
  const [texto, setTexto] = useState("");
  const [fecha, setFecha] = useState("");
  const [canal, setCanal] = useState(ELIGE);
  const [faltas, setFaltas] = useState<{ texto?: string; fecha?: string; canal?: string }>({});
  const [ocupado, setOcupado] = useState(false);
  // Cerrar mientras sube el archivo cancela: la respuesta no se registra a espaldas de quien cerró.
  const abierto = useRef(true);
  useEffect(() => {
    abierto.current = true;
    return () => {
      abierto.current = false;
    };
  }, []);

  // En una reabierta, `inicio_plazo` es la fecha del recurso; si no, la de recepción.
  const antes = (
    pqr.estado === "REABIERTA" ? FALTAS_PQR.respuestaAntesDelRecurso : FALTAS_PQR.respuestaAntesDeRecibida
  )(pqr.inicio_plazo);
  const rechazo = subir.error ?? responder.error;
  const fechaRechazada = errorDeFecha(rechazo, antes);

  async function guardar() {
    const nuevas = {
      texto: texto.trim() ? undefined : FALTAS_PQR.respuesta,
      fecha: faltaDeFecha(fecha, pqr.inicio_plazo, FALTAS_PQR.fechaRespuesta, antes),
      canal: canal === ELIGE ? FALTAS_PQR.canal : undefined,
    };
    setFaltas(nuevas);
    subir.reset();
    responder.reset();
    if (Object.values(nuevas).some(Boolean)) return;
    setOcupado(true);
    try {
      let archivo = {};
      if (adjunto.elegida) {
        adjunto.rechazar(null);
        const subido = await adjunto.subir(subir.mutateAsync);
        // Una foto ilegible ya quedó señalada al elegirla.
        if (!subido || !abierto.current) return;
        archivo = { archivo_sha256: subido.sha256, archivo_mime: subido.mime };
      }
      const cuerpo = { version: pqr.version, texto: texto.trim(), fecha, canal: canal as CanalPqr, ...archivo };
      await responder.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave });
      alHecho(P.exito);
    } catch (e) {
      const codigo = codigoDe(e);
      if (codigo === "ARCHIVO_NO_ENCONTRADO") adjunto.olvidarSubida();
      if (DEL_ADJUNTO.includes(codigo)) adjunto.rechazar(TEXTO_ERROR[codigo]!);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={P.titulo}
      descripcion={pqr.responde_aliado ? `${P.cuerpo} ${P.cuerpoAliado}` : P.cuerpo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() => void guardar()}
          habilitado
          ocupado={ocupado}
          textoGuardar={P.confirmar}
          textoVolver={TEXTOS_NUEVA_PQR.volver}
        />
      }
    >
      <fieldset disabled={ocupado} className="flex min-w-0 flex-col gap-4">
        <AreaTexto
          etiqueta={P.respuesta}
          maxLength={4000}
          value={texto}
          error={faltas.texto}
          onChange={(e) => {
            setTexto(e.target.value);
            setFaltas((f) => ({ ...f, texto: undefined }));
          }}
        />
        <Campo
          etiqueta={P.fecha}
          type="date"
          max={hoyEnBogota()}
          value={fecha}
          error={faltas.fecha ?? fechaRechazada}
          onChange={(e) => {
            setFecha(e.target.value);
            setFaltas((f) => ({ ...f, fecha: undefined }));
            if (fechaRechazada) responder.reset();
          }}
        />
        <Selector
          etiqueta={P.canal}
          opciones={opciones(CANAL_PQR)}
          valor={canal}
          error={faltas.canal}
          alCambiar={(v) => {
            setCanal(v);
            setFaltas((f) => ({ ...f, canal: undefined }));
          }}
        />
        <CampoAdjunto
          adjunto={adjunto}
          textos={{ titulo: P.adjunto, ...TEXTOS_CARGA }}
          textoQuitar={TEXTOS_NUEVA_PQR.quitar}
        />
      </fieldset>
      {rechazo && !fechaRechazada && !DEL_ADJUNTO.includes(codigoDe(rechazo)) ? (
        <Aviso tipo="error">{textoErrorPqr(rechazo, P.fallo)}</Aviso>
      ) : null}
      <LineaSinConexion />
    </Dialogo>
  );
}

export function DialogoReabrir({ pqr: vigente, alCerrar, alHecho }: PropsDialogoPqr) {
  const reabrir = useReabrirPqr(vigente.id);
  const pqr = useFichaVista(vigente, reabrir.error);
  const intencion = useIntencion();
  const [fecha, setFecha] = useState("");
  const [texto, setTexto] = useState("");
  const [faltas, setFaltas] = useState<{ fecha?: string; texto?: string }>({});

  const respondida = pqr.movimientos.filter((m) => m.tipo === "RESPUESTA").pop()?.fecha ?? pqr.inicio_plazo;
  const antes = FALTAS_PQR.recursoAntesDeRespuesta(respondida);
  const fechaRechazada = errorDeFecha(reabrir.error, antes);

  function guardar() {
    const nuevas = {
      fecha: faltaDeFecha(fecha, respondida, FALTAS_PQR.fechaRecurso, antes),
      texto: texto.trim() ? undefined : FALTAS_PQR.quePide,
    };
    setFaltas(nuevas);
    reabrir.reset();
    if (Object.values(nuevas).some(Boolean)) return;
    const cuerpo = { version: pqr.version, fecha, texto: texto.trim() };
    reabrir.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      { onSuccess: (p) => alHecho(TEXTOS_REAPERTURA_PQR.exito(p.plazo.vence_en)) },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={TEXTOS_REAPERTURA_PQR.titulo}
      descripcion={TEXTOS_REAPERTURA_PQR.cuerpo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado
          ocupado={reabrir.isPending}
          textoGuardar={TEXTOS_REAPERTURA_PQR.confirmar}
          textoVolver={TEXTOS_NUEVA_PQR.volver}
        />
      }
    >
      <fieldset disabled={reabrir.isPending} className="flex min-w-0 flex-col gap-4">
        <Campo
          etiqueta={TEXTOS_REAPERTURA_PQR.fecha}
          type="date"
          max={hoyEnBogota()}
          value={fecha}
          error={faltas.fecha ?? fechaRechazada}
          onChange={(e) => {
            setFecha(e.target.value);
            setFaltas((f) => ({ ...f, fecha: undefined }));
            if (fechaRechazada) reabrir.reset();
          }}
        />
        <AreaTexto
          etiqueta={TEXTOS_REAPERTURA_PQR.quePide}
          maxLength={4000}
          value={texto}
          error={faltas.texto}
          onChange={(e) => {
            setTexto(e.target.value);
            setFaltas((f) => ({ ...f, texto: undefined }));
          }}
        />
      </fieldset>
      {reabrir.isError && !fechaRechazada ? (
        <Aviso tipo="error">{textoErrorPqr(reabrir.error, TEXTOS_REAPERTURA_PQR.fallo)}</Aviso>
      ) : null}
      <LineaSinConexion />
    </Dialogo>
  );
}

/** Solo pesos enteros y obligatorio: «1.500» no se adivina y el 0 es un valor. */
const valorCobradoValido = (texto: string) => /^\d{1,10}$/.test(texto);

/**
 * La pérdida o el daño desde la PQR (D-03): un valor cobrado por bulto marcado. Nada viene marcado ni escrito, y el
 * declarado nunca se copia en el cobrado (T-4.3-53).
 */
export function DialogoSiniestro({ pqr: vigente, alCerrar, alHecho }: PropsDialogoPqr) {
  const declarar = useSiniestroPqr(vigente.id);
  const pqr = useFichaVista(vigente, declarar.error);
  const intencion = useIntencion();
  const enLinea = useEnLinea();
  const [marcados, setMarcados] = useState<ReadonlySet<string>>(new Set());
  const [valores, setValores] = useState<Record<string, string>>({});
  const [motivo, setMotivo] = useState("");
  const [revisado, setRevisado] = useState(false);
  const bultos = pqr.envio?.bultos_siniestrables ?? [];
  // Con la ficha puesta al día, un bulto que ya no lo admite deja de contar.
  const elegidos = bultos.filter((b) => marcados.has(b.id));
  const valorDe = (id: string) => valores[id] ?? "";
  const motivoCorto = motivo.trim().length < 10;
  const ayudaValor = pqr.valor_declarado === null ? undefined : S.ayudaValorDeclarado(pqr.valor_declarado);

  function marcar(id: string, marcado: boolean) {
    setMarcados((antes) => {
      const despues = new Set(antes);
      if (marcado) despues.add(id);
      else despues.delete(id);
      return despues;
    });
  }

  function enviar() {
    setRevisado(true);
    declarar.reset();
    if (elegidos.length === 0 || motivoCorto || !elegidos.every((b) => valorCobradoValido(valorDe(b.id)))) return;
    const cuerpo = {
      version: pqr.version,
      motivo: motivo.trim(),
      bultos: elegidos.map((b) => ({
        bulto_id: b.id,
        valor_cobrado: valorDe(b.id),
      })),
    };
    // Con `mutateAsync`, como en el lote de devolución: el aviso no depende de que la ficha siga igual al refrescarse.
    declarar.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave }).then(
      () => alHecho(S.exito),
      () => undefined,
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={S.titulo}
      descripcion={S.cuerpo}
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            {S.volver}
          </Boton>
          <Boton
            variante="peligro"
            ocupado={declarar.isPending}
            disabled={!enLinea || declarar.isPending}
            onClick={enviar}
          >
            {S.confirmar}
          </Boton>
        </>
      }
    >
      <fieldset disabled={declarar.isPending} className="flex min-w-0 flex-col gap-4">
        <div className="flex flex-col gap-2">
          {bultos.map((b) => (
            <div key={b.id} className="flex flex-col gap-2">
              <Casilla etiqueta={b.codigo} marcada={marcados.has(b.id)} alCambiar={(m) => marcar(b.id, m)} />
              {marcados.has(b.id) ? (
                <Campo
                  etiqueta={S.valorCobrado(b.codigo)}
                  ayuda={ayudaValor}
                  inputMode="numeric"
                  autoComplete="off"
                  value={valorDe(b.id)}
                  error={revisado && !valorCobradoValido(valorDe(b.id)) ? TEXTOS_SINIESTRO.valorInvalido : undefined}
                  onChange={(e) =>
                    setValores((antes) => ({
                      ...antes,
                      [b.id]: e.target.value,
                    }))
                  }
                />
              ) : null}
            </div>
          ))}
          {revisado && elegidos.length === 0 ? (
            <p role="alert" className="text-sm text-estado-error">
              {FALTAS_PQR.bultos}
            </p>
          ) : null}
        </div>
        <p className="text-sm text-ink">{S.ayudaSinCobro}</p>
        <AreaTexto
          etiqueta={TEXTOS_SINIESTRO.motivo}
          ayuda={TEXTOS_SINIESTRO.ayudaMotivo(10)}
          maxLength={500}
          value={motivo}
          error={revisado && motivoCorto ? FALTAS_PQR.motivoCorto : undefined}
          onChange={(e) => setMotivo(e.target.value)}
        />
      </fieldset>
      {declarar.isError ? <Aviso tipo="error">{textoErrorPqr(declarar.error, S.fallo)}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}
