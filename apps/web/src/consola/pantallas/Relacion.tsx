import { Aviso, Boton, DialogoConfirmacion, EstadoLista, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { BotonImprimir, Cifra, EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import {
  relacionEnCurso,
  useActas,
  useCerrarRelacion,
  useRelacion,
  useYo,
  type ResultadoFilaRelacion,
} from "../lib/consultas";
import { fechaCorta, fechaHora } from "../lib/formato";
import { ENLACE, textoFallo } from "../lib/textos";
import { TEXTO_RESULTADO_FILA_RELACION, textoEstadoRelacion, textoMotivoFilaRelacion } from "../lib/textosRecepcion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

const TODAS = "todas";
const FILTROS = [
  { valor: TODAS, texto: "Todas" },
  { valor: "error", texto: "Con error" },
  { valor: "repetida", texto: "Repetidas" },
  { valor: "creada", texto: "Creadas" },
];

type Fila = NonNullable<ReturnType<typeof useRelacion>["data"]>["filas"][number];

const COLUMNAS: ColumnaTabla<Fila>[] = [
  { clave: "fila", titulo: "Fila", numerica: true, celda: (f) => String(f.fila) },
  { clave: "referencia", titulo: "Referencia", celda: (f) => f.referencia ?? "—" },
  { clave: "resultado", titulo: "Resultado", celda: (f) => TEXTO_RESULTADO_FILA_RELACION[f.resultado] ?? f.resultado },
  { clave: "motivo", titulo: "Motivo", celda: (f) => textoMotivoFilaRelacion(f.motivo) },
];

const TEXTO_TIPO_ACTA: Record<string, string> = { PRINCIPAL: "Principal", COMPLEMENTARIA: "Complementaria" };
const TEXTO_ESTADO_ACTA: Record<string, string> = {
  EMITIDA: "Emitida",
  ACEPTADA_TACITA: "Aceptada tácitamente",
  OBJETADA: "Objetada",
  RESUELTA: "Resuelta",
};

const FALLO_CERRAR = "No pudimos dar por cerrada la relación. Revisa la conexión e inténtalo de nuevo.";

/**
 * Detalle de una relación de llegada (D-01, D-04): estado, avance y reporte por fila tal como los da la API, y sus actas.
 * Se sondea mientras la API la importa.
 */
export default function Relacion() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const permisos = useYo().data?.permisos ?? [];
  const [filtro, setFiltro] = useState(TODAS);
  const [desde, setDesde] = useState<number | undefined>(undefined);
  const resultado = filtro === TODAS ? undefined : (filtro as ResultadoFilaRelacion);
  const consulta = useRelacion(id, { resultado, desde_fila: desde });
  const cerrar = useCerrarRelacion(id ?? "");
  // Una clave por cierre: reintentar tras un fallo no duplica (regla 4); cambia solo al cerrar con éxito.
  const [claveCierre, setClaveCierre] = useState(() => crypto.randomUUID());
  const [confirmando, setConfirmando] = useState(false);

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/relaciones${conCuenta}`} className={ENLACE}>
        Volver a las relaciones
      </Link>
      <EstadoConsulta consulta={consulta} queCargar="la relación">
        {(r) => {
          const a = r.avance;
          const recibible = !relacionEnCurso(r.estado) && r.estado !== "FALLIDA";
          const captura = r.origen === "CAPTURA";
          // ADR-027 §4: la API no recibe en una relación de captura cerrada (409 RELACION_NO_ABIERTA); no se ofrece.
          const iniciable = recibible && !(captura && r.estado === "CERRADA");
          const filas = r.filas;
          return (
            <div className="flex flex-col gap-4">
              <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                <div className="flex flex-col gap-1">
                  <h1 className="text-2xl font-bold text-navy-900">Relación de {r.cuenta_nombre}</h1>
                  <p className="text-sm text-muted">
                    {captura ? "Captura en consola" : (r.nombre_archivo ?? "Archivo sin nombre")} · Llegada anunciada{" "}
                    {fechaCorta(r.fecha_anunciada)} · {captura ? "Creada" : "Subida"} {fechaHora(r.creado_en)} (hora de Bogotá)
                  </p>
                  <p className="text-base text-ink">
                    Estado: <strong>{textoEstadoRelacion(r.estado)}</strong>
                  </p>
                </div>
                <div className="flex flex-col gap-2 md:flex-row">
                  {permisos.includes("etiquetas.imprimir") ? (
                    <BotonImprimir pedido={{ relacion_id: r.id }}>Imprimir etiquetas</BotonImprimir>
                  ) : null}
                  {iniciable && permisos.includes("envios.recibir") ? (
                    <Boton asChild>
                      <Link to={`/consola/recepcion/${r.id}${conCuenta}`}>Iniciar recepción</Link>
                    </Boton>
                  ) : null}
                  {recibible && r.estado !== "CERRADA" && permisos.includes("relaciones.cerrar") ? (
                    <Boton variante="secundario" disabled={!enLinea || cerrar.isPending} onClick={() => setConfirmando(true)}>
                      Dar por cerrada
                    </Boton>
                  ) : null}
                </div>
              </div>
              <LineaSinConexion />

              {relacionEnCurso(r.estado) ? (
                <Aviso tipo="info">Procesando el archivo… Esta página se actualiza sola.</Aviso>
              ) : null}
              {r.estado === "FALLIDA" ? (
                <Aviso tipo="error">
                  No pudimos procesar el archivo. Revisa que use la plantilla de LUCG y vuelve a subirlo.
                </Aviso>
              ) : null}
              {r.estado !== "FALLIDA" && r.codigo_error ? (
                <Aviso tipo="alerta">
                  El archivo no se procesó completo. Los envíos creados se pueden recibir; revisa el reporte por fila y
                  sube en otro archivo las filas que faltan.
                </Aviso>
              ) : null}
              {r.estado === "CERRADA" ? (
                <Aviso tipo="ok">Relación cerrada. Si llegan bultos pendientes, se reciben y generan un acta complementaria.</Aviso>
              ) : null}
              {cerrar.isError ? <Aviso tipo="error">{textoFallo(cerrar.error, FALLO_CERRAR)}</Aviso> : null}

              <dl className="grid grid-cols-2 gap-3 md:grid-cols-5">
                <Cifra clave="esperados" etiqueta="Esperados" valor={a.esperados} />
                <Cifra clave="recibidos" etiqueta="Recibidos" valor={a.recibidos} />
                <Cifra clave="faltantes" etiqueta="Faltantes" valor={a.faltantes} />
                <Cifra clave="sobrantes" etiqueta="Sobrantes" valor={a.sobrantes} />
                <Cifra clave="danados" etiqueta="Dañados" valor={a.danados} />
              </dl>
              {captura ? (
                <p className="text-sm text-muted">Capturados en consola: {r.envios_creados} envíos.</p>
              ) : (
                <p className="text-sm text-muted">
                  Del archivo: {r.envios_creados} envíos creados, {r.filas_repetidas} filas repetidas y {r.filas_error} con
                  error.
                </p>
              )}

              <h2 className="text-xl font-bold text-navy-900">Reporte por fila</h2>
              <div className="md:w-60">
                <Selector
                  etiqueta="Filas"
                  valor={filtro}
                  alCambiar={(v) => {
                    setFiltro(v);
                    setDesde(undefined);
                  }}
                  opciones={FILTROS}
                />
              </div>
              {filas.length === 0 ? (
                <EstadoLista
                  estado="vacio"
                  titulo={relacionEnCurso(r.estado) ? "Aún no hay filas para mostrar" : "Ninguna fila coincide"}
                  instruccion={
                    relacionEnCurso(r.estado)
                      ? "El reporte se llena mientras se procesa el archivo."
                      : "Cambia el filtro de filas para ver otros resultados."
                  }
                />
              ) : (
                <Tabla etiqueta="Filas de la relación" columnas={COLUMNAS} filas={filas} claveFila={(f) => String(f.fila)} />
              )}
              <div className="flex gap-3">
                {desde !== undefined ? (
                  <Boton variante="secundario" onClick={() => setDesde(undefined)}>
                    Primeras filas
                  </Boton>
                ) : null}
                {r.siguiente_fila !== null ? (
                  <Boton variante="secundario" onClick={() => setDesde(r.siguiente_fila ?? undefined)}>
                    Ver más
                  </Boton>
                ) : null}
              </div>

              {permisos.includes("actas.ver") ? <ActasDeRelacion relacionId={r.id} conCuenta={conCuenta} /> : null}
            </div>
          );
        }}
      </EstadoConsulta>
      <DialogoConfirmacion
        abierto={confirmando}
        alCambiarAbierto={setConfirmando}
        titulo="Dar por cerrada la relación"
        cuerpo="Los bultos que no llegaron siguen por recibir y quedan como faltantes en el acta. Si llegan después, se reciben y generan un acta complementaria."
        textoVolver="Volver"
        textoConfirmar="Dar por cerrada"
        variante="peligro"
        pideMotivo
        alConfirmar={(motivo) =>
          cerrar.mutate({ motivo: motivo ?? "", clave: claveCierre }, { onSuccess: () => setClaveCierre(crypto.randomUUID()) })
        }
      />
    </div>
  );
}

/** Actas emitidas para la relación; el detalle vive en la pantalla de actas. */
function ActasDeRelacion({ relacionId, conCuenta }: { relacionId: string; conCuenta: string }) {
  const actas = useActas({ relacion_id: relacionId, posicion: 0 });
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xl font-bold text-navy-900">Actas</h2>
      <EstadoConsulta consulta={actas} queCargar="las actas" forma="tarjetas">
        {(d) =>
          d.items.length === 0 ? (
            <p className="text-base text-muted">Aún no hay actas. Se emiten al cerrar la recepción.</p>
          ) : (
            <ul className="flex flex-col gap-2">
              {d.items.map((acta) => (
                <li key={acta.id} className="text-base text-ink">
                  <Link to={`/consola/actas/${acta.id}${conCuenta}`} className={ENLACE}>
                    Acta {acta.numero} ({TEXTO_TIPO_ACTA[acta.tipo] ?? acta.tipo})
                  </Link>{" "}
                  · {TEXTO_ESTADO_ACTA[acta.estado] ?? acta.estado} · Cerrada {fechaHora(acta.cerrada_en)}
                </li>
              ))}
            </ul>
          )
        }
      </EstadoConsulta>
    </section>
  );
}
