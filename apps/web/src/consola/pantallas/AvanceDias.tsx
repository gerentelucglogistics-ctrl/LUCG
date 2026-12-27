import { Aviso, Boton } from "@lucg/ui";
import { CircleCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { LineaSinConexion } from "../lib/componentes";
import type { useAvanceCruce } from "../lib/consultas";
import { fechaCorta } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { avisoAvance, TEXTOS_AVANCE as T, TEXTOS_DIALOGOS_CRUCE as D } from "../lib/textosCruce";
import { useEnLinea } from "../lib/useEnLinea";

// Solo presentación (regla 5): la situación, el número, la fecha de cada casilla, el reinicio, el día que frena y las
// acciones permitidas vienen de la API (D-09, D-10). Aquí no se calculan fechas ni se cuentan días.

export type Avance = NonNullable<ReturnType<typeof useAvanceCruce>["data"]>;
export type AccionAvance = Avance["acciones_permitidas"][number];

const CASILLA =
  "flex min-h-tactil flex-col items-center justify-center gap-1 rounded-control border border-line px-1 py-2 text-sm whitespace-nowrap tabular-nums";

/**
 * Las casillas de la meta, lista «Avance: 6 de 10 días»: las completas enlazan a su día y las pendientes muestran su
 * número. Dos filas de cinco bajo 1024 px y una de diez desde ahí.
 */
export function AvanceDias({
  numero,
  meta,
  casillas,
  conCuenta,
}: Pick<Avance, "numero" | "meta" | "casillas"> & { conCuenta: string }) {
  return (
    <ol aria-label={T.etiqueta(numero, meta)} className="grid grid-cols-5 gap-2 lg:grid-cols-10">
      {Array.from({ length: meta }, (_, i) => {
        const casilla = casillas[i];
        return (
          <li key={i} className="flex flex-col">
            {casilla ? (
              <Link
                to={`/consola/imile/cruce/${casilla.dia}${conCuenta}`}
                aria-label={T.casilla(casilla.numero, casilla.dia)}
                className={`${CASILLA} bg-white text-ink`}
              >
                <CircleCheck className="size-5 text-estado-ok" aria-hidden="true" />
                {/* En la casilla solo cabe día y mes; el año va en el nombre accesible. */}
                {fechaCorta(casilla.dia).replace(/ \d{4}$/, "")}
              </Link>
            ) : (
              <span className={`${CASILLA} bg-paper text-muted`}>
                <span aria-hidden="true">{i + 1}</span>
                <span className="sr-only">{T.pendiente(i + 1)}</span>
              </span>
            )}
          </li>
        );
      })}
    </ol>
  );
}

/** El interior de la caja «Diez días seguidos», según la situación que da la API. */
export function CajaAvance({
  avance,
  conCuenta,
  alPedirInicio,
}: {
  avance: Avance;
  conCuenta: string;
  /** Abre «Registrar inicio» o «Cambiar inicio», según la acción que ofreció la API. */
  alPedirInicio: (accion: AccionAvance) => void;
}) {
  const enLinea = useEnLinea();
  const { situacion, numero, meta, casillas, inicio, reinicio, aviso, completado_el, acciones_permitidas } = avance;
  const ofrece = (accion: AccionAvance) => acciones_permitidas.includes(accion);
  const boton = (accion: AccionAvance, texto: string, variante: "secundario" | "fantasma") =>
    ofrece(accion) ? (
      <Boton variante={variante} disabled={!enLinea} onClick={() => alPedirInicio(accion)}>
        {texto}
      </Boton>
    ) : null;
  const frena = aviso ? avisoAvance(aviso) : null;

  return (
    <div className="flex flex-col gap-3">
      {situacion === "SIN_INICIO" ? (
        <div className="flex flex-col items-start gap-3">
          <p className="text-base text-ink">{T.sinInicio}</p>
          {boton("REGISTRAR_INICIO", D.inicio.registrar, "secundario")}
          {ofrece("REGISTRAR_INICIO") ? <LineaSinConexion /> : null}
        </div>
      ) : null}
      {situacion === "EN_CURSO" ? (
        <>
          <p className="text-2xl font-bold tabular-nums text-navy-900">{T.cifra(numero, meta)}</p>
          <AvanceDias numero={numero} meta={meta} casillas={casillas} conCuenta={conCuenta} />
          <div className="flex flex-wrap items-center gap-3">
            {inicio ? <p className="text-sm text-ink">{T.inicio(inicio)}</p> : null}
            {boton("CAMBIAR_INICIO", D.inicio.cambiar, "fantasma")}
          </div>
          {ofrece("CAMBIAR_INICIO") ? <LineaSinConexion /> : null}
          {reinicio ? <p className="text-sm text-ink">{T.reinicio(reinicio)}</p> : null}
        </>
      ) : null}
      {/* Completos: el logro no se retira y la lista pasa a ser lo principal (D-09). */}
      {situacion === "COMPLETO" && completado_el ? (
        <>
          <Aviso tipo="ok">{T.completos(completado_el)}</Aviso>
          <p className="text-base text-ink">{T.hoy(numero)}</p>
        </>
      ) : null}
      {aviso && frena ? (
        <Aviso
          tipo={frena.tipo}
          accion={
            <Link
              to={`/consola/imile/cruce/${aviso.dia}${conCuenta}`}
              aria-label={T.nombreVerDia(aviso.dia)}
              className={`${ENLACE} inline-flex min-h-tactil items-center`}
            >
              {T.verDia}
            </Link>
          }
        >
          {frena.texto}
        </Aviso>
      ) : null}
    </div>
  );
}
