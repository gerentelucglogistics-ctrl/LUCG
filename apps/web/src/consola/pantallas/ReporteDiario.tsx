import { Aviso, Boton, DialogoConfirmacion, EstadoLista, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useEffect, useRef, useState, type ReactNode, type Ref } from "react";
import { Link, useParams } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { AvisoCerrado, Cifra, EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import { useReenviarReporte, useReporteDiario, useUrlReporteDiario, useYo } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { abrirVentanaPdf } from "../lib/imprimir";
import { ENLACE } from "../lib/textos";
import {
  TEXTOS_DETALLE_REPORTE as T,
  textoCorreo,
  textoErrorReporte,
  textoSituacion,
  textoTotal,
} from "../lib/textosReportes";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { EstadoReporteInsignia } from "./ReportesDiarios";

// Solo presentación (regla 5): cifras, estado, reconteo y si se puede reenviar (y sin confirmar) los da la API.

type Reporte = NonNullable<ReturnType<typeof useReporteDiario>["data"]>;
type Diferencia = Reporte["diferencias"][number];

const CIFRAS = Object.keys(T.cifras) as (keyof typeof T.cifras)[];
const CAJA = "rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta";
const esHuellaMala = (e: unknown) => e instanceof ErrorApi && e.message === "INTEGRIDAD_REPORTE";

function Seccion({ titulo, children, ref }: { titulo: string; children: ReactNode; ref?: Ref<HTMLElement> }) {
  return (
    <section ref={ref} tabIndex={ref ? -1 : undefined} aria-label={titulo} className={`flex flex-col gap-3 ${CAJA}`}>
      <h2 className="font-display text-xl font-bold text-navy-900">{titulo}</h2>
      {children}
    </section>
  );
}

function Reconteo({ reporte }: { reporte: Reporte }) {
  const { conCuenta } = useParamsUrl();
  const columnas: ColumnaTabla<Diferencia>[] = [
    {
      clave: "guia",
      titulo: T.columnas.guia,
      celda: (d) => (
        <Link to={`/consola/envios/${d.envio_id}${conCuenta}`} className={`${ENLACE} tabular-nums`}>
          {d.guia_lucg}
        </Link>
      ),
    },
    { clave: "total", titulo: T.columnas.total, celda: (d) => textoTotal(d.total) },
    { clave: "situacion", titulo: T.columnas.situacion, celda: (d) => textoSituacion(d.situacion) },
  ];
  return (
    <Seccion titulo={T.reconteoTitulo}>
      {reporte.reconteo === "PENDIENTE" ? <p className="text-base text-ink">{T.reconteoPendiente}</p> : null}
      {reporte.reconteo === "COINCIDE" ? <Aviso tipo="ok">{T.coincide}</Aviso> : null}
      {reporte.reconteo === "CON_DIFERENCIAS" ? (
        <>
          <Aviso tipo="error">{T.conDiferencias(reporte.diferencias.length)}</Aviso>
          <Tabla
            etiqueta={T.tablaDiferencias}
            columnas={columnas}
            filas={reporte.diferencias}
            claveFila={(d) => `${d.envio_id}-${d.total}-${d.situacion}`}
          />
        </>
      ) : null}
    </Seccion>
  );
}

/** Una línea por envío del correo, el más reciente arriba (así los manda la API). */
function Correos({ reporte, children, ref }: { reporte: Reporte; children: ReactNode; ref: Ref<HTMLElement> }) {
  const { conCuenta } = useParamsUrl();
  return (
    <Seccion titulo={T.correoTitulo} ref={ref}>
      <ul className="flex flex-col gap-2">
        {reporte.correos.map((c, i) => {
          const { texto, error } = textoCorreo(c, reporte.correos);
          return (
            <li key={`${c.creado_en}-${i}`} className="text-base text-ink">
              {error ? (
                <Aviso tipo="error">
                  {texto}
                  {i === 0 && c.sin_destinatarios && reporte.reenvio_directo ? (
                    <Link to={`/consola/cuentas/${reporte.cuenta.id}${conCuenta}`} className={`${ENLACE} block`}>
                      {T.agregarCorreos}
                    </Link>
                  ) : null}
                </Aviso>
              ) : (
                texto
              )}
            </li>
          );
        })}
      </ul>
      {children}
    </Seccion>
  );
}

function Ficha({ reporte }: { reporte: Reporte }) {
  const enLinea = useEnLinea();
  const puedeReenviar = useYo().data?.permisos.includes("reportes.reenviar") ?? false;
  const excel = useUrlReporteDiario(reporte.id);
  const reenviar = useReenviarReporte(reporte.id);
  const intencion = useIntencion();
  const [confirmando, setConfirmando] = useState(false);
  const huellaMala = esHuellaMala(excel.error) || esHuellaMala(reenviar.error);
  const conAcciones = reporte.con_contenido && !huellaMala;
  const despues = T.registradosDespues(reporte.registrados_despues, reporte.correcciones);
  /** La URL firmada cuando el navegador no abrió la pestaña. */
  const [enlaceExcel, setEnlaceExcel] = useState<string | null>(null);

  const reenvios = reporte.correos.filter((c) => c.es_reenvio).length;
  const [reenviosAlEnviar, setReenviosAlEnviar] = useState(reenvios);
  // Un fallo seguido de un reenvío nuevo es una respuesta perdida: el intento sí llegó.
  const salio = reenviar.isError && reenvios > reenviosAlEnviar;
  const { reset: olvidarFallo, variables } = reenviar;
  useEffect(() => {
    if (!salio || !variables) return;
    intencion.olvidar(variables.clave);
    olvidarFallo();
  }, [salio, variables, intencion, olvidarFallo]);

  // El botón se deshabilita o desaparece al reenviar: el foco pasa a «Correo».
  const seccionCorreo = useRef<HTMLElement>(null);
  const resuelto = reenviar.isSuccess || reenviar.isError;
  useEffect(() => {
    if (resuelto) seccionCorreo.current?.focus();
  }, [resuelto]);

  function enviar() {
    // La misma clave al reintentar; tras un éxito, un reenvío nuevo lleva otra (regla 4).
    const { clave } = intencion(reporte.id);
    setReenviosAlEnviar(reenvios);
    reenviar.mutate({ clave }, { onSuccess: () => intencion.olvidar(clave) });
  }

  function descargarExcel() {
    setEnlaceExcel(null);
    // La pestaña se abre en el clic: después de esperar a la API el navegador la bloquea.
    const ventana = abrirVentanaPdf();
    excel.mutateAsync().then(
      ({ url }) => {
        if (ventana) ventana.location.href = url;
        else setEnlaceExcel(url);
      },
      // El motivo se muestra con `excel.error`.
      () => ventana?.close(),
    );
  }

  // Un rechazo que ya dice una línea del correo no se repite; con un correo en cola ya no viene al caso.
  const rechazo =
    reenviar.isError && !salio && reporte.puede_reenviar ? textoErrorReporte(reenviar.error, T.falloReenvio) : null;
  const repetido = reporte.correos.some((c) => textoCorreo(c, reporte.correos).texto === rechazo);

  return (
    <>
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo(reporte.dia)}</h1>
          <div className="flex flex-wrap items-center gap-3 text-base text-ink">
            <EstadoReporteInsignia estado={reporte.estado} />
            <span>{reporte.cuenta.nombre}</span>
          </div>
        </div>
        {conAcciones ? (
          <div className="flex flex-wrap gap-3 md:justify-end">
            <Boton
              variante="secundario"
              ocupado={excel.isPending}
              disabled={!enLinea || excel.isPending}
              onClick={descargarExcel}
            >
              {T.descargar}
            </Boton>
            {puedeReenviar && reporte.puede_reenviar ? (
              <Boton
                variante="secundario"
                ocupado={reenviar.isPending}
                disabled={!enLinea || reenviar.isPending}
                onClick={() => (reporte.reenvio_directo ? enviar() : setConfirmando(true))}
              >
                {T.reenviar}
              </Boton>
            ) : null}
          </div>
        ) : null}
      </div>
      {conAcciones ? <LineaSinConexion /> : null}
      {huellaMala ? <Aviso tipo="error">{T.huellaNoCoincide}</Aviso> : null}
      {excel.isError && !huellaMala ? (
        <Aviso tipo="error">{textoErrorReporte(excel.error, T.falloDescarga)}</Aviso>
      ) : null}

      {enlaceExcel && !huellaMala ? (
        <Aviso tipo="alerta">
          {T.pestanaBloqueada}{" "}
          <a href={enlaceExcel} target="_blank" rel="noopener noreferrer" className={ENLACE}>
            {T.abrirExcel}
          </a>
        </Aviso>
      ) : null}

      {reporte.con_contenido ? (
        <>
          {reporte.aviso_datos ? <Aviso tipo="alerta">{reporte.aviso_datos}</Aviso> : null}
          <div className={`flex flex-col gap-3 ${CAJA}`}>
            <dl className="grid grid-cols-2 gap-4 md:grid-cols-3 lg:grid-cols-6">
              {CIFRAS.map((c) => (
                <Cifra key={c} clave={c} etiqueta={T.cifras[c]} valor={reporte.totales[c]} />
              ))}
            </dl>
            {despues ? <p className="text-sm text-ink">{despues}</p> : null}
          </div>
        </>
      ) : (
        <Aviso tipo="info">{T.sinContenido}</Aviso>
      )}

      <Reconteo reporte={reporte} />

      {reporte.con_contenido ? (
        <>
          <Correos reporte={reporte} ref={seccionCorreo}>
            {reenviar.isSuccess && !reporte.puede_reenviar ? <Aviso tipo="ok">{T.reenvioEnCurso}</Aviso> : null}
            {rechazo && !repetido && !huellaMala ? <Aviso tipo="error">{rechazo}</Aviso> : null}
          </Correos>
          <AvisoCerrado huella={reporte.huella}>{T.quedoFijo(reporte.emitido_en)}</AvisoCerrado>
        </>
      ) : null}

      <DialogoConfirmacion
        abierto={confirmando}
        alCambiarAbierto={setConfirmando}
        titulo={T.reenviar}
        cuerpo={T.confirmarReenvio(reporte.dia, reporte.cuenta.nombre)}
        textoVolver={T.volverDialogo}
        textoConfirmar={T.reenviar}
        variante="principal"
        alConfirmar={enviar}
      />
    </>
  );
}

/** Detalle de un reporte diario (D-05, D-17): descargar su Excel y reenviar su correo. */
export default function ReporteDiario() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = useReporteDiario(id);
  const error = consulta.error instanceof ErrorApi ? consulta.error : undefined;

  let cuerpo: ReactNode;
  if (error?.message === "REPORTE_NO_ENCONTRADO") {
    cuerpo = <EstadoLista estado="vacio" titulo={T.noEncontrado} />;
  } else if (esHuellaMala(error)) {
    cuerpo = <Aviso tipo="error">{T.huellaNoCoincide}</Aviso>;
  } else if (consulta.data) {
    // Con datos en pantalla, un refresco fallido no desmonta la lectura.
    cuerpo = <Ficha key={consulta.data.id} reporte={consulta.data} />;
  } else {
    cuerpo = (
      <EstadoConsulta consulta={consulta} queCargar={T.queCargar} forma="tarjetas">
        {() => null}
      </EstadoConsulta>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/reportes/diario${conCuenta}`} className={ENLACE}>
        {T.volver}
      </Link>
      {cuerpo}
    </div>
  );
}
