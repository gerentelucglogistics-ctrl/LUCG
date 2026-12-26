// Pantalla de la parada (D-01, R42; 3.4 D-03), recuperada del prototipo de 0.3, sin GPS caliente: la posición se toma
// una sola vez al entregar o al reportar la novedad (DP-13). Lee la ruta guardada en Dexie, nunca la API, así que
// funciona sin señal. «Entregar» y «Reportar novedad» se ofrecen mientras el repartidor tenga bultos en ruta o con
// novedad y la hoja no esté CERRADA; intentos y fecha acordada llegan de la API (regla 5), que sigue decidiendo.
import { Aviso, BarraAccion, Boton, Esqueleto, Tarjeta, cn } from "@lucg/ui";
import { CalendarClock, ChevronLeft, CircleAlert, CircleCheck, Info } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import type { BultoRuta } from "../db";
import { AccionesParada, FilaBulto, type Parada as ParadaRuta } from "../hoja/Paradas";
import { PlazoParada } from "../hoja/PlazoParada";
import { TEXTOS_PARADA, textoCobrar, textoIntento, textoPendienteReintento } from "../hoja/textos";
import { useHoraPlazo } from "../hoja/useHoraPlazo";
import { useRutaLocal } from "../hoja/useRutaLocal";

const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";

const EN_RUTA = new Set<BultoRuta["estado_local"]>(["en_ruta", "en_ruta_pendiente"]);
const ENTREGADO = new Set<BultoRuta["estado_local"]>(["entregado", "entregado_pendiente"]);
/** Con una novedad registrada el bulto sigue con el repartidor: puede entregarlo o reportar otra (D-03). */
const CON_NOVEDAD = new Set<BultoRuta["estado_local"]>(["con_novedad", "novedad_pendiente", "reprogramado"]);


function Pantalla({ children, accion, secundaria }: { children: ReactNode; accion?: ReactNode; secundaria?: ReactNode }) {
  return (
    <div className="min-h-dvh bg-white text-ink">
      <header
        className={cn("box-content flex h-14 items-center gap-2 border-b border-line bg-white pt-[env(safe-area-inset-top)]", LADOS)}
      >
        <Boton asChild variante="fantasma" tamano="pwa" className="-ml-3 px-3">
          <Link to="/">
            <ChevronLeft className="size-6" aria-hidden="true" />
            <span className="sr-only">{TEXTOS_PARADA.volver}</span>
          </Link>
        </Boton>
        <h1 className="font-display text-2xl font-bold text-navy-900">{TEXTOS_PARADA.titulo}</h1>
      </header>
      <main className={cn("flex flex-col gap-4 pt-4", accion ? "pb-40" : "pb-[max(2rem,env(safe-area-inset-bottom))]", LADOS)}>
        {children}
      </main>
      {accion ? <BarraAccion secundaria={secundaria}>{accion}</BarraAccion> : null}
    </div>
  );
}

function IrAMiHoja() {
  return (
    <Boton asChild variante="secundario" tamano="pwa">
      <Link to="/">{TEXTOS_PARADA.irAMiHoja}</Link>
    </Boton>
  );
}

/** Intentos usados, intentos agotados y fecha acordada, tal como los calculó la API (regla 5; D-05..D-08). */
function Intentos({ parada }: { parada: ParadaRuta }) {
  if (!parada.intentos_agotados && parada.intentos_usados < 1 && !parada.fecha_acordada) return null;
  return (
    <div className="flex flex-col gap-1">
      {parada.intentos_agotados ? (
        <p className="flex items-center gap-2 text-base font-bold text-ink">
          <CircleAlert className="size-5 shrink-0 text-estado-error" aria-hidden="true" />
          {TEXTOS_PARADA.intentosAgotados}
        </p>
      ) : parada.intentos_usados > 0 ? (
        <p className="text-base text-ink">{textoIntento(parada.intentos_usados, parada.intentos_maximo)}</p>
      ) : null}
      {parada.fecha_acordada ? (
        <p className="flex items-center gap-2 text-base text-ink">
          <CalendarClock className="size-5 shrink-0 text-estado-alerta" aria-hidden="true" />
          {textoPendienteReintento(parada.fecha_acordada)}
        </p>
      ) : null}
    </div>
  );
}

export default function Parada() {
  const { envioId = "" } = useParams();
  const [intento, setIntento] = useState(0);
  const local = useRutaLocal(intento);
  const ahora = useHoraPlazo(local.estado === "con-ruta" ? local.horaServidor : null);

  if (local.estado === "cargando") {
    return (
      <Pantalla>
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-7 w-2/3" />
          <Esqueleto className="h-24 w-full" />
          <Esqueleto className="h-tactil-pwa w-full" />
        </div>
      </Pantalla>
    );
  }

  if (local.estado === "error") {
    return (
      <Pantalla>
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={() => setIntento((n) => n + 1)}>
              {TEXTOS_PARADA.reintentar}
            </Boton>
          }
        >
          {TEXTOS_PARADA.falloRuta}
        </Aviso>
      </Pantalla>
    );
  }

  const parada = local.estado === "con-ruta" ? local.ruta.paradas.find((p) => p.envio_id === envioId) : undefined;
  if (!parada) {
    return (
      <Pantalla>
        <div role="status" className="flex flex-col gap-3 px-2 py-10 text-center">
          <p className="font-display text-xl font-bold text-navy-900">{TEXTOS_PARADA.noEsta}</p>
          <p className="text-base text-muted">{TEXTOS_PARADA.noEstaAyuda}</p>
          <IrAMiHoja />
        </div>
      </Pantalla>
    );
  }

  // Estado local de cada bulto de la parada (D-12): lo que el teléfono ya registró, aunque falte subirlo.
  const estados = new Map(local.estado === "con-ruta" ? local.bultos.map((b) => [b.bulto_id, b.estado_local]) : []);
  const estadoDe = (bulto_id: string) => estados.get(bulto_id) ?? "por_recibir";
  const deLaParada = parada.bultos.map((b) => estadoDe(b.bulto_id));
  const hayEnRuta = deLaParada.some((e) => EN_RUTA.has(e));
  const hayConNovedad = deLaParada.some((e) => CON_NOVEDAD.has(e));
  const todosEntregados = deLaParada.length > 0 && deLaParada.every((e) => ENTREGADO.has(e));
  const porSubir = deLaParada.some((e) => e === "entregado_pendiente");
  const cerrada = local.estado === "con-ruta" && local.ruta.hoja?.estado === "CERRADA";
  // D-03, D-12: se atiende mientras haya bultos en ruta o con novedad y la hoja no esté cerrada.
  const atender = (hayEnRuta || hayConNovedad) && !cerrada;
  // IN-04: «Cobrar» solo con el recaudo pendiente y nada entregado (el cobro va con la primera entrega, D-15 de 3.3).
  const cobrar = parada.recaudo && parada.estado_recaudo === "PENDIENTE" && !deLaParada.some((e) => ENTREGADO.has(e)) ? parada.recaudo : null;

  const nombre = parada.destinatario ?? parada.guia_lucg;
  const lugar = [parada.municipio, parada.zona].filter(Boolean).join(" · ");

  let pie: ReactNode = null;
  if (todosEntregados) {
    pie = (
      <p role="status" className="inline-flex min-h-tactil-pwa items-center gap-2 text-xl font-bold text-ink">
        <CircleCheck className="size-6 shrink-0 text-estado-ok" aria-hidden="true" />
        {porSubir ? TEXTOS_PARADA.entregadaPorSubir : TEXTOS_PARADA.entregada}
      </p>
    );
  } else if (cerrada) {
    pie = (
      <Aviso tipo="info" accion={<IrAMiHoja />}>
        {TEXTOS_PARADA.hojaCerrada}
      </Aviso>
    );
  } else if (!atender) {
    pie = (
      <Aviso tipo="info" accion={<IrAMiHoja />}>
        <p className="font-bold">{TEXTOS_PARADA.iniciaRuta}</p>
        <p>{TEXTOS_PARADA.iniciaRutaAyuda}</p>
      </Aviso>
    );
  }

  return (
    <Pantalla
      accion={
        atender ? (
          <Boton asChild tamano="pwa-principal">
            <Link to={`/parada/${parada.envio_id}/entrega`}>{TEXTOS_PARADA.entregar}</Link>
          </Boton>
        ) : undefined
      }
      secundaria={
        atender ? (
          <Boton asChild variante="secundario" tamano="pwa">
            <Link to={`/parada/${parada.envio_id}/novedad`}>{TEXTOS_PARADA.reportarNovedad}</Link>
          </Boton>
        ) : undefined
      }
    >
      <Tarjeta className="flex flex-col gap-2 !p-4">
        <h2 className="font-display text-xl font-bold text-navy-900">{nombre}</h2>
        <PlazoParada parada={parada} entregada={todosEntregados} cerrada={cerrada} ahora={ahora} />
        {parada.destinatario ? <p className="text-base text-ink">{parada.guia_lucg}</p> : null}
        {parada.direccion ? <p className="text-base text-ink">{parada.direccion}</p> : null}
        {lugar ? <p className="text-base text-muted">{lugar}</p> : null}
        {parada.indicaciones ? <p className="text-base text-ink">{parada.indicaciones}</p> : null}
        {cobrar ? <p className="text-xl font-bold text-ink">{textoCobrar(cobrar)}</p> : null}
        {!parada.destinatario ? (
          <div className="flex items-start gap-2 text-base text-ink">
            <Info className="mt-0.5 size-5 shrink-0 text-estado-info" aria-hidden="true" />
            <p>{TEXTOS_PARADA.sinDatos}</p>
          </div>
        ) : null}
      </Tarjeta>

      <section aria-label="Bultos" className="flex flex-col gap-2">
        <h2 className="text-lg font-bold text-ink">Bultos</h2>
        <ul className="flex flex-col divide-y divide-line rounded-control border border-line">
          {parada.bultos.map((b) => (
            <FilaBulto key={b.bulto_id} codigo={b.codigo_mostrado} posicion={b.posicion} estado={estadoDe(b.bulto_id)} />
          ))}
        </ul>
      </section>

      <Intentos parada={parada} />
      <AccionesParada parada={parada} de={nombre} />
      {pie}
    </Pantalla>
  );
}
