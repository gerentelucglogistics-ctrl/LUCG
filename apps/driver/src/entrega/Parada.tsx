// Pantalla de la parada (D-01, R42), recuperada del prototipo de 0.3 sin «Reportar novedad» (3.4) ni GPS caliente: la
// posición se toma una sola vez al entregar (DP-13). Lee la ruta guardada en Dexie, nunca la API, así que funciona sin
// señal. «Entregar» se ofrece solo con bultos en ruta; el servidor sigue decidiendo (regla 5).
import { Aviso, BarraAccion, Boton, Esqueleto, Tarjeta, cn } from "@lucg/ui";
import { ChevronLeft, CircleCheck, Info } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import type { BultoRuta } from "../db";
import { AccionesParada, FilaBulto } from "../hoja/Paradas";
import { textoCobrar } from "../hoja/textos";
import { useRutaLocal } from "../hoja/useRutaLocal";

const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";

const EN_RUTA = new Set<BultoRuta["estado_local"]>(["en_ruta", "en_ruta_pendiente"]);
const ENTREGADO = new Set<BultoRuta["estado_local"]>(["entregado", "entregado_pendiente"]);

const TEXTOS_PARADA = {
  titulo: "Parada",
  volver: "Volver a «Mi hoja»",
  entregar: "Entregar",
  entregada: "Entregada",
  entregadaPorSubir: "Entregada · por subir",
  iniciaRuta: "Inicia la ruta para entregar",
  iniciaRutaAyuda: "Toca «Iniciar ruta» en «Mi hoja» cuando bodega registre la salida.",
  sinDatos: "Esta guía no trae nombre ni dirección del destinatario. Entrega con la guía y el municipio.",
  noEsta: "Esta parada no está en tu ruta",
  noEstaAyuda: "Actualiza la ruta en «Mi hoja».",
  irAMiHoja: "Ir a «Mi hoja»",
  falloRuta: "No pudimos leer la ruta guardada en el teléfono. Toca «Reintentar».",
  reintentar: "Reintentar",
} as const;

function Pantalla({ children, accion }: { children: ReactNode; accion?: ReactNode }) {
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
      {accion ? <BarraAccion>{accion}</BarraAccion> : null}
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

export default function Parada() {
  const { envioId = "" } = useParams();
  const [intento, setIntento] = useState(0);
  const local = useRutaLocal(intento);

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
  const todosEntregados = deLaParada.length > 0 && deLaParada.every((e) => ENTREGADO.has(e));
  const porSubir = deLaParada.some((e) => e === "entregado_pendiente");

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
  } else if (!hayEnRuta) {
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
        hayEnRuta ? (
          <Boton asChild tamano="pwa-principal">
            <Link to={`/parada/${parada.envio_id}/entrega`}>{TEXTOS_PARADA.entregar}</Link>
          </Boton>
        ) : undefined
      }
    >
      <Tarjeta className="flex flex-col gap-2 !p-4">
        <h2 className="font-display text-xl font-bold text-navy-900">{nombre}</h2>
        {parada.destinatario ? <p className="text-base text-ink">{parada.guia_lucg}</p> : null}
        {parada.direccion ? <p className="text-base text-ink">{parada.direccion}</p> : null}
        {lugar ? <p className="text-base text-muted">{lugar}</p> : null}
        {parada.indicaciones ? <p className="text-base text-ink">{parada.indicaciones}</p> : null}
        {parada.recaudo ? <p className="text-xl font-bold text-ink">{textoCobrar(parada.recaudo)}</p> : null}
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

      <AccionesParada parada={parada} de={nombre} />
      {pie}
    </Pantalla>
  );
}
