import {
  Esqueleto,
  EstadoLista,
  InsigniaEstado,
  InsigniaMarca,
  LineaEventos,
  SemaforoPlazo,
  Tarjeta,
  useEstadoDemo,
} from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ENVIOS_IMILE } from "../datos/envios";
import { quitarDemo, textoMarca } from "../etiquetas";

const VOLVER = "/prototipo/consola/imile";

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

function Volver() {
  return (
    <Link
      to={VOLVER}
      className="inline-flex min-h-tactil items-center gap-2 self-start text-sm font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco"
    >
      <ArrowLeft className="size-4" aria-hidden="true" />
      Volver al tablero
    </Link>
  );
}

export default function DetalleEnvio() {
  const { guia = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const demo = useEstadoDemo();

  // T-00.3-54: la guía de la URL solo se compara con las de los datos y se pinta como texto.
  const envio = ENVIOS_IMILE.find((e) => e.guia_lucg === guia);

  if (demo === "cargando") {
    return (
      <div className="flex flex-col gap-4">
        <Volver />
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-8 w-1/2" />
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Esqueleto className="h-64 w-full" />
            <Esqueleto className="h-64 w-full" />
          </div>
        </div>
      </div>
    );
  }

  if (demo === "error") {
    return (
      <div className="flex flex-col gap-4">
        <Volver />
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el envío. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      </div>
    );
  }

  if (!envio) {
    return (
      <div className="flex flex-col gap-4">
        <Volver />
        <EstadoLista
          estado="error"
          mensaje={`No encontramos el envío ${guia}. Revisa la guía o búscala desde el tablero.`}
        />
      </div>
    );
  }

  const eventos = demo === "vacio" ? [] : envio.eventos;

  return (
    <div className="flex flex-col gap-4">
      <Volver />
      <div className="flex flex-col gap-3">
        <h1 className="text-2xl font-bold text-navy-900">
          {envio.guia_lucg} <span className="text-sm font-normal text-muted">IMILE {envio.guia_imile}</span>
        </h1>
        <div className="flex flex-wrap items-center gap-3">
          <InsigniaEstado nombre={envio.estado_nombre} grupo={envio.grupo} />
          <SemaforoPlazo
            nivel={envio.semaforo.nivel}
            fechaLimite={envio.semaforo.fecha_limite_texto}
            tiempoRestante={envio.semaforo.tiempo_restante_texto}
          />
          {envio.marcas.map((m) => (
            <InsigniaMarca key={m} texto={textoMarca(m)} />
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Tarjeta className="flex flex-col gap-4">
            <h2 className="text-xl font-bold text-navy-900">Datos del envío</h2>
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Dato etiqueta="Cuenta" valor={envio.cuenta} />
              <Dato etiqueta="Destinatario" valor={envio.destinatario} />
              <Dato etiqueta="Municipio" valor={envio.municipio} />
              <Dato etiqueta="Repartidor" valor={envio.repartidor ?? "Sin asignar"} />
            </dl>
          </Tarjeta>
          <Tarjeta className="flex flex-col gap-2">
            <h2 className="text-xl font-bold text-navy-900">Bultos</h2>
            <p data-testid="bultos" className="text-base text-ink">
              {envio.bultos}
            </p>
          </Tarjeta>
          <Tarjeta className="flex flex-col gap-2">
            <h2 className="text-xl font-bold text-navy-900">Custodia actual</h2>
            <p className="text-base text-ink">{envio.custodia_texto}</p>
          </Tarjeta>
        </div>

        <Tarjeta className="flex flex-col gap-4">
          <h2 className="text-xl font-bold text-navy-900">Eventos</h2>
          {eventos.length === 0 ? (
            <EstadoLista
              estado="vacio"
              titulo="Este envío aún no tiene eventos"
              instruccion="Los eventos aparecen cuando el envío se recibe en bodega."
            />
          ) : (
            <LineaEventos
              eventos={eventos.map((e) => ({
                id: e.id,
                nombre: e.nombre,
                fecha: e.fecha_texto,
                actor: e.actor,
                custodia: e.custodia,
                codigo: e.codigo,
                grupo: e.grupo,
              }))}
            />
          )}
        </Tarjeta>
      </div>
    </div>
  );
}
