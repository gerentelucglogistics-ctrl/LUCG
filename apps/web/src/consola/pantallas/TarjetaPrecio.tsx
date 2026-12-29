import { InsigniaMarca, Tarjeta } from "@lucg/ui";
import { pesos } from "../lib/formato";
import {
  MOTIVO_SIN_TARIFA,
  textoAceptado,
  textoLinea,
  textoTarifa,
  TEXTOS_PRECIO as T,
  type PrecioEnvio,
} from "../lib/textosTarifas";

function Renglon({ concepto, valor, className = "" }: { concepto: string; valor: number; className?: string }) {
  return (
    <div className={`flex items-baseline justify-between gap-3 ${className}`}>
      <dt>{concepto}</dt>
      <dd className="shrink-0 text-right">{pesos(valor)}</dd>
    </div>
  );
}

/**
 * Precio guardado del envío (5.1, D-07). Líneas, subtotales y total llegan calculados: aquí no se suma ni se multiplica
 * (regla 5). Un total nulo es «sin precio» y sale «—»; 0 es un precio. Quien la usa la pinta solo si la API mandó `precio`.
 */
export function TarjetaPrecio({ precio: p }: { precio: PrecioEnvio }) {
  const conPrecio = p.total !== null;
  const alLlegar = p.situacion === "PRECIO_AL_LLEGAR";
  return (
    <Tarjeta className="flex flex-col gap-4">
      <h2 className="font-display text-xl font-bold text-navy-900">{T.titulo}</h2>
      <div className="flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-3">
          <p data-testid="valor-precio" className="text-2xl font-bold text-navy-900 tabular-nums">
            {p.total === null ? T.sinValor : pesos(p.total)}
          </p>
          {conPrecio && p.sin_peso ? <InsigniaMarca texto={T.sinPeso} /> : null}
          {!conPrecio && !alLlegar ? <InsigniaMarca texto={T.sinTarifa} /> : null}
        </div>
        {conPrecio ? <p className="text-sm text-muted">{T.antesDeImpuestos}</p> : null}
        {alLlegar ? <p className="text-base text-ink">{T.alLlegar}</p> : null}
        {p.motivo ? <p className="text-sm text-muted">{MOTIVO_SIN_TARIFA[p.motivo]}</p> : null}
      </div>
      {p.total !== null ? (
        <dl data-testid="desglose-precio" className="flex flex-col gap-2 text-base text-ink tabular-nums">
          {p.lineas.map((l) => (
            <Renglon key={l.concepto} concepto={textoLinea(l, p.kilos_incluidos)} valor={l.subtotal} />
          ))}
          <Renglon concepto={T.total} valor={p.total} className="border-t border-line pt-2 font-bold" />
        </dl>
      ) : null}
      {p.tarifa ? (
        <dl>
          <dt className="text-sm text-muted">{T.tarifa}</dt>
          <dd className="text-base text-ink">{textoTarifa(p.tarifa)}</dd>
        </dl>
      ) : null}
      {p.aceptado_el ? <p className="text-sm text-muted">{textoAceptado(p.aceptado_el, p.provisional)}</p> : null}
    </Tarjeta>
  );
}
