import { Boton, InsigniaMarca, Tarjeta } from "@lucg/ui";
import { Link } from "react-router-dom";
import { fechaHora, pesos } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  CAMPO_TARIFA,
  textoAceptado,
  textoDevolucion,
  textoEntradaPrecio,
  textoLinea,
  textoMotivo,
  textoRedondeo,
  textoTarifa,
  TEXTOS_POR_RESOLVER,
  TEXTOS_PRECIO as T,
  type AntesDespues,
  type PrecioEnvio,
} from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

const ENLACE_TARJETA = `${ENLACE} inline-flex min-h-tactil items-center text-base`;

function Renglon({ concepto, valor, className = "" }: { concepto: string; valor: number; className?: string }) {
  return (
    <div className={`flex items-baseline justify-between gap-3 ${className}`}>
      <dt>{concepto}</dt>
      <dd className="shrink-0 text-right">{pesos(valor)}</dd>
    </div>
  );
}

/** «antes → después»: la flecha no se lee; el lector oye «de … a …». */
function Cambio({ antes, despues }: AntesDespues) {
  return (
    <span className="tabular-nums">
      <span className="sr-only">de </span>
      {antes}
      <span aria-hidden="true"> → </span>
      <span className="sr-only">a </span>
      {despues}
    </span>
  );
}

/** Historial del precio (D-07): las entradas en el orden de la API, la más reciente arriba; el motivo, completo. */
function Historial({ cambios }: { cambios: PrecioEnvio["historial"] }) {
  return (
    <div className="flex flex-col gap-2">
      <h3 id="historial-precio" className="text-base font-bold text-navy-900">
        {T.historial}
      </h3>
      <ol aria-labelledby="historial-precio" className="flex flex-col gap-3">
        {cambios.map((c, i) => {
          const { titulo, cambio, devolucion } = textoEntradaPrecio(c);
          return (
            <li key={`${c.creado_en}-${i}`} className="flex flex-col border-l-4 border-line pl-3 text-base break-words text-ink">
              <span>
                {titulo}
                {cambio ? (
                  <>
                    {": "}
                    <Cambio {...cambio} />
                  </>
                ) : null}
              </span>
              {devolucion ? (
                <span>
                  {`${CAMPO_TARIFA.DEVOLUCION}: `}
                  <Cambio {...devolucion} />
                </span>
              ) : null}
              {c.motivo ? <span className="text-sm break-words whitespace-pre-wrap">{c.motivo}</span> : null}
              <span className="text-sm text-muted">{[c.autor, fechaHora(c.creado_en)].filter(Boolean).join(" · ")}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

/**
 * Precio guardado del envío (5.1, D-07). Líneas, subtotales, redondeo, devolución, historial y lo que se puede hacer
 * llegan calculados: aquí no se suma ni se multiplica (regla 5). Un total nulo es «sin precio» y sale «—»; 0 es un
 * precio. Quien la usa la pinta solo si la API mandó `precio`.
 */
export function TarjetaPrecio({
  precio: p,
  guia,
  alAsignar,
}: {
  precio: PrecioEnvio;
  guia: string;
  alAsignar: () => void;
}) {
  const enLinea = useEnLinea();
  const { conCuenta } = useParamsUrl();
  const { total, situacion } = p;
  const conPrecio = total !== null;
  return (
    <Tarjeta className="flex flex-col gap-4">
      <h2 className="font-display text-xl font-bold text-navy-900">{T.titulo}</h2>
      <div className="flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-3">
          <p data-testid="valor-precio" className="text-2xl font-bold text-navy-900 tabular-nums">
            {conPrecio ? pesos(total) : T.sinValor}
          </p>
          {conPrecio && p.sin_peso ? <InsigniaMarca texto={T.sinPeso} /> : null}
          {situacion === "SIN_TARIFA" ? <InsigniaMarca texto={T.sinTarifa} /> : null}
        </div>
        {conPrecio ? <p className="text-sm text-muted">{T.antesDeImpuestos}</p> : null}
        {situacion === "PRECIO_AL_LLEGAR" ? <p className="text-base text-ink">{T.alLlegar}</p> : null}
        {p.motivo ? <p className="text-sm text-muted">{textoMotivo(p.motivo)}</p> : null}
      </div>
      {p.acciones_permitidas.includes("ASIGNAR") ? (
        <div>
          <Boton
            variante="secundario"
            disabled={!enLinea}
            aria-label={TEXTOS_POR_RESOLVER.asignarGuia(guia)}
            onClick={alAsignar}
          >
            {T.asignar}
          </Boton>
        </div>
      ) : null}
      {conPrecio ? (
        <div className="flex flex-col gap-2">
          <dl data-testid="desglose-precio" className="flex flex-col gap-2 text-base text-ink tabular-nums">
            {p.lineas.map((l) => (
              <Renglon key={l.concepto} concepto={textoLinea(l, p.kilos_incluidos)} valor={l.subtotal} />
            ))}
            <Renglon concepto={T.total} valor={total} className="border-t border-line pt-2 font-bold" />
          </dl>
          {p.redondeo ? <p className="text-sm text-muted">{textoRedondeo(p.redondeo)}</p> : null}
        </div>
      ) : null}
      {p.tarifa ? (
        <dl>
          <dt className="text-sm text-muted">{T.tarifa}</dt>
          <dd>
            <Link to={`/consola/tarifas/${p.tarifa.id}${conCuenta}`} className={ENLACE_TARJETA}>
              {textoTarifa(p.tarifa)}
            </Link>
          </dd>
        </dl>
      ) : null}
      {p.aceptado_el ? <p className="text-sm text-muted">{textoAceptado(p.aceptado_el, p.provisional)}</p> : null}
      {p.devolucion ? (
        <div className="flex flex-col text-base text-ink">
          {textoDevolucion(p.devolucion).map((linea) => (
            <p key={linea}>{linea}</p>
          ))}
        </div>
      ) : null}
      {p.lista ? (
        <Link
          to={`/consola/reportes/facturables?${new URLSearchParams({ cuenta_id: p.lista.cuenta_id, periodo: p.lista.periodo })}`}
          className={`${ENLACE_TARJETA} self-start`}
        >
          {T.enLista(p.lista.periodo)}
        </Link>
      ) : null}
      {p.historial.length > 1 ? <Historial cambios={p.historial} /> : null}
    </Tarjeta>
  );
}
