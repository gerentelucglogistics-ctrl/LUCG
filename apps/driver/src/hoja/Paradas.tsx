// Paradas de la ruta guardada (D-10, D-11, R41). Se agrupan por municipio y zona en orden alfabético, sin imponer orden
// de recorrido ni optimizarlo (PR-11): el repartidor conoce su territorio. Teléfono, WhatsApp y mapa llegan calculados
// por la API (regla 5); aquí solo se ponen como enlaces y se oculta el que no tiene dato.
import { Boton, Tarjeta, cn } from "@lucg/ui";
import { CalendarClock, ChevronRight, Circle, CircleAlert, CircleCheck, Clock, MessageCircle, Navigation, PackageCheck, Phone, Truck } from "lucide-react";
import { Link } from "react-router-dom";
import type { BultoRuta, EstadoLocal, RutaGuardada } from "../db";
import { PlazoParada } from "./PlazoParada";
import { ESTADO_LOCAL, TEXTOS_PARADAS, textoCobrar } from "./textos";
import { useHoraPlazo } from "./useHoraPlazo";

export type Parada = RutaGuardada["paradas"][number];

interface GrupoZona {
  zona: string;
  paradas: Parada[];
}
interface GrupoMunicipio {
  municipio: string;
  zonas: GrupoZona[];
}

const comparar = (a: string, b: string) => a.localeCompare(b, "es", { sensitivity: "base" });

/** Agrupa por clave en orden alfabético; los que no tienen valor van al final con `sinValor`. */
function agrupar<T>(items: T[], clave: (t: T) => string | null, sinValor: string): [string, T[]][] {
  const grupos = new Map<string | null, T[]>();
  for (const t of items) {
    const k = clave(t)?.trim() || null;
    grupos.set(k, [...(grupos.get(k) ?? []), t]);
  }
  const conValor = [...grupos.entries()].filter((e): e is [string, T[]] => e[0] !== null).sort((a, b) => comparar(a[0], b[0]));
  const sin = grupos.get(null);
  return sin ? [...conValor, [sinValor, sin]] : conValor;
}

/** Municipio y, dentro, zona, en orden alfabético; «Sin zona» y «Sin municipio» al final. Dentro de una zona, el de la API. */
function agruparParadas(paradas: Parada[]): GrupoMunicipio[] {
  return agrupar(paradas, (p) => p.municipio, TEXTOS_PARADAS.sinMunicipio).map(([municipio, enMunicipio]) => ({
    municipio,
    zonas: agrupar(enMunicipio, (p) => p.zona, TEXTOS_PARADAS.sinZona).map(([zona, enZona]) => ({ zona, paradas: enZona })),
  }));
}

// Mapa estático para Tailwind: el color de estado va solo en el ícono (lucg-ui).
const ICONO_ESTADO: Record<EstadoLocal, { Icono: typeof Circle; clase: string }> = {
  por_recibir: { Icono: Circle, clase: "text-muted" },
  recibido_pendiente: { Icono: Clock, clase: "text-estado-alerta" },
  recibido: { Icono: CircleCheck, clase: "text-estado-ok" },
  en_ruta_pendiente: { Icono: Clock, clase: "text-estado-alerta" },
  en_ruta: { Icono: Truck, clase: "text-estado-ok" },
  novedad_pendiente: { Icono: Clock, clase: "text-estado-alerta" },
  con_novedad: { Icono: CircleAlert, clase: "text-estado-alerta" },
  reprogramado: { Icono: CalendarClock, clase: "text-estado-alerta" },
  entregado_pendiente: { Icono: Clock, clase: "text-estado-alerta" },
  entregado: { Icono: PackageCheck, clase: "text-estado-ok" },
};

function Enlace({ href, externo, Icono, texto, de }: { href: string; externo?: boolean; Icono: typeof Phone; texto: string; de: string }) {
  return (
    <Boton asChild variante="secundario" tamano="pwa" className="flex-1">
      <a href={href} {...(externo ? { target: "_blank", rel: "noopener noreferrer" } : {})}>
        <Icono className="size-5" aria-hidden="true" />
        {texto}
        <span className="sr-only"> {de}</span>
      </a>
    </Boton>
  );
}

/** Teléfono, WhatsApp y mapa de la parada; se oculta el que no tiene dato. También en la pantalla de la parada. */
export function AccionesParada({ parada, de }: { parada: Parada; de: string }) {
  if (!parada.mapa && !parada.telefono && !parada.whatsapp) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {parada.mapa ? <Enlace href={parada.mapa} externo Icono={Navigation} texto={TEXTOS_PARADAS.comoLlegar} de={de} /> : null}
      {parada.telefono ? <Enlace href={`tel:${parada.telefono}`} Icono={Phone} texto={TEXTOS_PARADAS.llamar} de={de} /> : null}
      {parada.whatsapp ? <Enlace href={`https://wa.me/${parada.whatsapp}`} externo Icono={MessageCircle} texto={TEXTOS_PARADAS.whatsapp} de={de} /> : null}
    </div>
  );
}

/** Fila de un bulto con el ícono y el texto de su estado local (el color va solo en el ícono). */
export function FilaBulto({ codigo, posicion, estado }: { codigo: string; posicion: string; estado: EstadoLocal }) {
  const { Icono, clase } = ICONO_ESTADO[estado];
  return (
    <li className="flex min-h-tactil-pwa items-center gap-3 px-3 py-2">
      <Icono className={cn("size-5 shrink-0", clase)} aria-hidden="true" />
      <span className="flex-1 text-base text-ink">
        {codigo} · bulto {posicion}
      </span>
      <span className="text-base text-ink">{ESTADO_LOCAL[estado]}</span>
    </li>
  );
}

const ENTREGADO = new Set<EstadoLocal>(["entregado", "entregado_pendiente"]);

function TarjetaParada({
  parada,
  estados,
  cerrada,
  ahora,
}: {
  parada: Parada;
  estados: Map<string, EstadoLocal>;
  cerrada: boolean;
  ahora: Date;
}) {
  const nombre = parada.destinatario ?? parada.guia_lucg;
  const lugar = [parada.municipio, parada.zona].filter(Boolean).join(" · ");
  // IN-04: «Cobrar» solo con el recaudo pendiente y ningún bulto entregado (el cobro va con la primera entrega).
  const entregados = parada.bultos.filter((b) => ENTREGADO.has(estados.get(b.bulto_id) ?? "por_recibir")).length;
  const entregado = entregados > 0;
  const cobrar = parada.recaudo && parada.estado_recaudo === "PENDIENTE" && !entregado ? parada.recaudo : null;
  return (
    <Tarjeta className="flex flex-col gap-2 !p-4">
      {/* El nombre abre la parada, donde está «Entregar» (D-01). */}
      <Link
        to={`/parada/${parada.envio_id}`}
        className="-m-1 flex min-h-tactil-pwa items-center gap-2 rounded-control p-1 text-lg font-bold text-ink underline-offset-4 hover:underline"
      >
        <span className="flex-1">{nombre}</span>
        <ChevronRight className="size-6 shrink-0 text-muted" aria-hidden="true" />
      </Link>
      <PlazoParada parada={parada} entregada={entregado && entregados === parada.bultos.length} cerrada={cerrada} ahora={ahora} />
      {parada.destinatario ? <p className="text-base text-ink">{parada.guia_lucg}</p> : null}
      {parada.direccion ? <p className="text-base text-ink">{parada.direccion}</p> : null}
      {lugar ? <p className="text-base text-muted">{lugar}</p> : null}
      {parada.indicaciones ? <p className="text-base text-ink">{parada.indicaciones}</p> : null}
      {cobrar ? <p className="text-xl font-bold text-ink">{textoCobrar(cobrar)}</p> : null}
      <ul className="flex flex-col divide-y divide-line rounded-control border border-line">
        {parada.bultos.map((b) => (
          <FilaBulto key={b.bulto_id} codigo={b.codigo_mostrado} posicion={b.posicion} estado={estados.get(b.bulto_id) ?? "por_recibir"} />
        ))}
      </ul>
      <AccionesParada parada={parada} de={nombre} />
    </Tarjeta>
  );
}

/** Paradas de la ruta guardada con el estado local de cada bulto; cada tarjeta abre su parada. */
export function Paradas({ ruta, bultos, horaServidor }: { ruta: RutaGuardada; bultos: BultoRuta[]; horaServidor: string | null }) {
  const ahora = useHoraPlazo(horaServidor);
  if (ruta.paradas.length === 0) {
    return (
      <div role="status" className="px-2 py-10 text-center">
        <p className="font-display text-xl font-bold text-navy-900">{TEXTOS_PARADAS.sinParadas}</p>
        <p className="text-base text-muted">{TEXTOS_PARADAS.sinParadasAyuda}</p>
      </div>
    );
  }
  const estados = new Map(bultos.map((b) => [b.bulto_id, b.estado_local]));
  const cerrada = ruta.hoja?.estado === "CERRADA";
  return (
    <div className="flex flex-col gap-6">
      {agruparParadas(ruta.paradas).map((m) => (
        <section key={m.municipio} aria-label={m.municipio} className="flex flex-col gap-3">
          <h2 className="font-display text-xl font-bold text-navy-900">{m.municipio}</h2>
          {m.zonas.map((z) => (
            <section key={z.zona} aria-label={`${m.municipio}, ${z.zona}`} className="flex flex-col gap-3">
              <h3 className="text-lg font-bold text-ink">{z.zona}</h3>
              <ul className="flex flex-col gap-3">
                {z.paradas.map((p) => (
                  <li key={p.envio_id}>
                    <TarjetaParada parada={p} estados={estados} cerrada={cerrada} ahora={ahora} />
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </section>
      ))}
    </div>
  );
}
