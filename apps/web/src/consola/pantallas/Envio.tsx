import { Boton, Campo, EstadoLista, Esqueleto, InsigniaEstado, InsigniaMarca, LineaEventos, Tarjeta } from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useEnvio, useResolver } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { textoEvento, textoMarca } from "../lib/etiquetas";
import { fechaHora } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";

const ENLACE =
  "inline-flex min-h-tactil items-center gap-2 text-sm font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/** Buscador (D-01.9): la referencia va tal cual a GET /envios/resolver; la API la recorta y la mide (T-01.5-22). */
export function BuscarEnvio() {
  const [params, setParams] = useSearchParams();
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { cuentaId } = useCuenta();
  const ref = params.get("ref") ?? "";
  const [texto, setTexto] = useState(ref);
  const resolucion = useResolver(ref, cuentaId);
  const unico = resolucion.data?.resultado === "ENCONTRADO" ? resolucion.data.candidatos[0]?.envio_id : undefined;
  const cuentaUrl = params.get("cuenta");

  useEffect(() => {
    if (unico) navegar(`/consola/envios/${unico}${cuentaUrl ? `?cuenta=${cuentaUrl}` : ""}`);
  }, [unico, navegar, cuentaUrl]);

  function buscar(e: FormEvent) {
    e.preventDefault();
    const siguiente = new URLSearchParams(params);
    if (texto.trim()) siguiente.set("ref", texto.trim());
    else siguiente.delete("ref");
    setParams(siguiente, { replace: true });
  }

  function resultado() {
    if (ref === "") {
      return <EstadoLista estado="vacio" titulo="Busca un envío" instruccion="Escribe una guía LUCG, una guía del aliado, un bulto o un pedido." />;
    }
    if (!enLinea && !resolucion.data) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (resolucion.isError) {
      if (resolucion.error instanceof ErrorApi && resolucion.error.status === 404) {
        return (
          <EstadoLista
            estado="vacio"
            titulo="No encontramos un envío con esa referencia"
            instruccion="Revisa que esté completa y sin espacios, o prueba con otra referencia del envío."
          />
        );
      }
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos buscar el envío. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void resolucion.refetch()}
        />
      );
    }
    if (!resolucion.data) return <EstadoLista estado="cargando" />;
    if (resolucion.data.resultado === "AMBIGUO") {
      return (
        <Tarjeta className="flex flex-col gap-3">
          <h2 className="text-xl font-bold text-navy-900">Varios envíos coinciden</h2>
          {resolucion.data.truncado ? <p className="text-sm text-muted">Hay más coincidencias de las que se muestran. Escribe una referencia más específica.</p> : null}
          <ul className="flex flex-col">
            {resolucion.data.candidatos.map((c) => (
              <li key={c.envio_id}>
                <Link to={`/consola/envios/${c.envio_id}${cuentaUrl ? `?cuenta=${cuentaUrl}` : ""}`} className={ENLACE}>
                  {c.guia_lucg}
                </Link>
              </li>
            ))}
          </ul>
        </Tarjeta>
      );
    }
    return <EstadoLista estado="cargando" />;
  }

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Buscar envío</h1>
      <form onSubmit={buscar} className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-96">
          <Campo etiqueta="Referencia" value={texto} onChange={(e) => setTexto(e.target.value)} autoComplete="off" />
        </div>
        <Boton type="submit">Buscar</Boton>
      </form>
      {resultado()}
    </div>
  );
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

/** Detalle (D-01.9): proyección de la API, referencias, bultos y eventos en el orden recibido, en hora de Bogotá. */
export function DetalleEnvio() {
  const { id = "" } = useParams();
  const enLinea = useEnLinea();
  const envio = useEnvio(id);
  const e = envio.data;

  const volver = (
    <Link to="/consola/envios" className={`${ENLACE} self-start`}>
      <ArrowLeft className="size-4" aria-hidden="true" />
      Buscar otro envío
    </Link>
  );

  if (!enLinea && !e) {
    return (
      <div className="flex flex-col gap-4">
        {volver}
        <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />
      </div>
    );
  }
  if (envio.isError) {
    const noExiste = envio.error instanceof ErrorApi && envio.error.status === 404;
    return (
      <div className="flex flex-col gap-4">
        {volver}
        <EstadoLista
          estado="error"
          mensaje={noExiste ? "No encontramos el envío. Búscalo de nuevo por su referencia." : "No pudimos cargar el envío. Revisa la conexión y toca «Reintentar»."}
          alReintentar={noExiste ? undefined : () => void envio.refetch()}
        />
      </div>
    );
  }
  if (!e) {
    return (
      <div className="flex flex-col gap-4">
        {volver}
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-8 w-1/2" />
          <Esqueleto className="h-64 w-full" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      {volver}
      <div className="flex flex-col gap-3">
        <h1 className="text-2xl font-bold text-navy-900">{e.guia_lucg}</h1>
        <div className="flex flex-wrap items-center gap-3">
          <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} />
          {e.marcas.map((m) => (
            <InsigniaMarca key={m} texto={textoMarca(m)} />
          ))}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Tarjeta className="flex flex-col gap-4">
            <h2 className="text-xl font-bold text-navy-900">Datos del envío</h2>
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Dato etiqueta="Municipio" valor={e.municipio_codigo ?? "—"} />
              <Dato etiqueta="Creado" valor={fechaHora(e.creado_en)} />
              <Dato etiqueta="Fecha límite" valor={e.fecha_limite ? fechaHora(e.fecha_limite) : "Sin plazo"} />
            </dl>
          </Tarjeta>
          <Tarjeta className="flex flex-col gap-2">
            <h2 className="text-xl font-bold text-navy-900">Referencias</h2>
            {e.referencias.length === 0 ? (
              <p className="text-base text-muted">Sin referencias externas</p>
            ) : (
              <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                {e.referencias.map((r) => (
                  <Dato key={`${r.tipo}:${r.valor}`} etiqueta={r.tipo} valor={r.valor} />
                ))}
              </dl>
            )}
          </Tarjeta>
          <Tarjeta className="flex flex-col gap-2">
            <h2 className="text-xl font-bold text-navy-900">Bultos</h2>
            {e.bultos.length === 0 ? (
              <p className="text-base text-muted">Sin bultos registrados</p>
            ) : (
              <ul data-testid="bultos" className="flex flex-col gap-1 text-base text-ink">
                {e.bultos.map((b) => (
                  <li key={b.id}>{b.codigo}</li>
                ))}
              </ul>
            )}
          </Tarjeta>
        </div>
        <Tarjeta className="flex flex-col gap-4">
          <h2 className="text-xl font-bold text-navy-900">Eventos</h2>
          {e.eventos.length === 0 ? (
            <EstadoLista estado="vacio" titulo="Este envío aún no tiene eventos" instruccion="Los eventos aparecen cuando el envío se recibe en bodega." />
          ) : (
            <LineaEventos
              eventos={e.eventos.map((ev) => ({
                id: ev.id,
                nombre: textoEvento(ev.tipo),
                fecha: fechaHora(ev.hora_servidor),
                actor: ev.actor_tipo,
                custodia: ev.tipo === "CORRECCION" && typeof ev.payload.motivo === "string" ? ev.payload.motivo : undefined,
                codigo: ev.tipo,
              }))}
            />
          )}
        </Tarjeta>
      </div>
    </div>
  );
}
