import { Boton, Campo, EstadoLista, Esqueleto, InsigniaEstado, InsigniaMarca, LineaEventos, Tarjeta } from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { BotonImprimir } from "../lib/componentes";
import { useCustodia, useEnvio, useResolver, useYo } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { textoEvento, textoControl } from "../lib/etiquetas";
import { fechaCorta, fechaHora } from "../lib/formato";
import { ENLACE, SIN_CONEXION } from "../lib/textos";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoCorregirZona, DialogoDesbloquear, DialogoRetener } from "./DialogosBodega";

const ENLACE_VOLVER =
  "inline-flex min-h-tactil items-center gap-2 text-sm font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/** Buscador (D-01.9): la referencia va tal cual a GET /envios/resolver; la API la recorta y la mide (T-01.5-22). */
export function BuscarEnvio() {
  const { params, poner, conCuenta } = useParamsUrl();
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { cuentaId } = useCuenta();
  const ref = params.get("ref") ?? "";
  const [texto, setTexto] = useState(ref);
  const resolucion = useResolver(ref, cuentaId);
  const unico = resolucion.data?.resultado === "ENCONTRADO" ? resolucion.data.candidatos[0]?.envio_id : undefined;

  useEffect(() => {
    if (unico) navegar(`/consola/envios/${unico}${conCuenta}`);
  }, [unico, navegar, conCuenta]);

  function buscar(e: FormEvent) {
    e.preventDefault();
    poner({ ref: texto.trim() });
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
                <Link to={`/consola/envios/${c.envio_id}${conCuenta}`} className={ENLACE_VOLVER}>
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

/** Marcas que el servidor deja en `payload._servidor` al recibir un evento de la cola del teléfono (D-15, ADR-030 §4). */
const TEXTO_HORA_DESCARTADA: Record<string, string> = {
  FUTURA: "Hora del teléfono descartada: el teléfono tenía una hora futura",
  ANTERIOR_A_ASIGNACION: "Hora del teléfono descartada: anterior a la asignación",
};
const SUBIDO_DESDE_REVOCADO = "Subido desde un teléfono desactivado";

/**
 * Textos de las marcas del servidor de un evento; sin `_servidor` no hay ninguna. Cuando la hora del teléfono se
 * descartó, la hora que se muestra ya es `hora_servidor` (la consola siempre pinta esa): la marca lo explica.
 */
function marcasServidor(payload: Record<string, unknown>): string[] {
  const servidor = payload._servidor;
  if (typeof servidor !== "object" || servidor === null) return [];
  const { hora_dispositivo_descartada: descartada, dispositivo_revocado: revocado } = servidor as {
    hora_dispositivo_descartada?: unknown;
    dispositivo_revocado?: unknown;
  };
  const marcas: string[] = [];
  if (typeof descartada === "string") marcas.push(TEXTO_HORA_DESCARTADA[descartada] ?? "Hora del teléfono descartada");
  if (revocado === true) marcas.push(SUBIDO_DESDE_REVOCADO);
  return marcas;
}

/** Línea secundaria del evento: el motivo de una corrección y las marcas del servidor. */
function detalleEvento(tipo: string, payload: Record<string, unknown>): string | undefined {
  const partes = [
    ...(tipo === "CORRECCION" && typeof payload.motivo === "string" ? [payload.motivo] : []),
    ...marcasServidor(payload),
  ];
  return partes.length > 0 ? partes.join(" · ") : undefined;
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

/**
 * Cadena de custodia por bulto (D-14): pinta lo que da GET /envios/{id}/custodia en el orden recibido; tramos, nombres
 * y «supuesto» los resuelve la API (regla 5). Su error no tumba el resto del detalle.
 */
function CadenaCustodia({ envioId }: { envioId: string }) {
  const enLinea = useEnLinea();
  const custodia = useCustodia(envioId);
  const c = custodia.data;

  function contenido() {
    if (!enLinea && !c) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (custodia.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar la cadena de custodia. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void custodia.refetch()}
        />
      );
    }
    if (!c) return <EstadoLista estado="cargando" />;
    if (c.bultos.every((b) => b.tramos.length === 0)) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Este envío aún no tiene custodia registrada"
          instruccion="La custodia aparece cuando el envío se recibe en bodega."
        />
      );
    }
    return (
      <div className="flex flex-col gap-4">
        {c.bultos.map((b) => (
          <section key={b.bulto_id} data-testid="cadena-bulto" className="flex flex-col gap-2">
            <h3 className="text-base font-bold text-navy-900">Bulto {b.codigo}</h3>
            <ol className="flex flex-col gap-2">
              {b.tramos.map((t) => (
                <li key={t.evento_id} data-testid="tramo-custodia" className="flex flex-col border-l-4 border-line pl-3 text-base text-ink">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-bold">{t.custodio_nombre ? `${t.custodia_nombre} · ${t.custodio_nombre}` : t.custodia_nombre}</span>
                    {t.supuesto ? (
                      <span className="rounded-control bg-estado-info-fondo px-2 text-sm text-ink" title="Bodega principal supuesta: el evento no guardó la bodega">
                        supuesto
                      </span>
                    ) : null}
                  </span>
                  <span className="text-sm text-muted">
                    desde {fechaHora(t.desde)} · {t.hasta ? `hasta ${fechaHora(t.hasta)}` : "vigente"}
                  </span>
                  <span className="text-sm text-muted">{textoEvento(t.evento_tipo)}</span>
                </li>
              ))}
            </ol>
          </section>
        ))}
      </div>
    );
  }

  return (
    <div data-testid="cadena-custodia">
      <Tarjeta className="flex flex-col gap-4">
        <h2 className="text-xl font-bold text-navy-900">Cadena de custodia</h2>
        {contenido()}
      </Tarjeta>
    </div>
  );
}

/** Detalle (D-01.9): proyección de la API, referencias, bultos y eventos en el orden recibido, en hora de Bogotá. */
export function DetalleEnvio() {
  const { id = "" } = useParams();
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const envio = useEnvio(id);
  const permisos = useYo().data?.permisos ?? [];
  const [dialogo, setDialogo] = useState<"retener" | "desbloquear" | "zona" | null>(null);
  const cerrarDialogo = () => setDialogo(null);
  const e = envio.data;
  // «Desbloquear» solo si la API dice que algún bulto está retenido.
  const hayRetenidos = e?.bultos.some((b) => b.estado === "BLOQUEADO_BODEGA") ?? false;

  const volver = (
    <Link to="/consola/envios" className={`${ENLACE_VOLVER} self-start`}>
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
        <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
          <h1 className="text-2xl font-bold text-navy-900">{e.guia_lucg}</h1>
          <div className="flex flex-wrap items-start gap-3">
            {permisos.includes("etiquetas.imprimir") ? (
              <BotonImprimir pedido={{ envio_id: e.id }}>Imprimir etiquetas</BotonImprimir>
            ) : null}
            {/* Visibilidad por permiso y por el estado que trae la API; la API decide si procede (403/409). */}
            {permisos.includes("envios.bloquear") ? (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("retener")}>
                Retener
              </Boton>
            ) : null}
            {permisos.includes("envios.desbloquear") && hayRetenidos ? (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("desbloquear")}>
                Desbloquear
              </Boton>
            ) : null}
            {permisos.includes("envios.corregir") ? (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("zona")}>
                Corregir zona
              </Boton>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo_panel} />
          {e.marcas.map((m) => (
            <InsigniaMarca key={m} texto={textoControl(m)} />
          ))}
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Tarjeta className="flex flex-col gap-4">
            <h2 className="text-xl font-bold text-navy-900">Datos del envío</h2>
            <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Dato etiqueta="Municipio" valor={e.municipio_codigo ?? "—"} />
              <Dato etiqueta="Zona" valor={e.zona?.nombre ?? "Sin zona"} />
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
                  <li key={b.id} className="flex flex-col">
                    <span>{b.codigo}</span>
                    {/* La hoja vigente la da la API (R34); sin hoja no se muestra nada de rutas. */}
                    {b.hoja_ruta ? (
                      <Link
                        to={`/consola/rutas/hojas/${b.hoja_ruta.id}${conCuenta}`}
                        className={`${ENLACE} inline-flex min-h-tactil items-center self-start text-sm`}
                      >
                        {`Hoja ${b.hoja_ruta.numero} · ${fechaCorta(b.hoja_ruta.fecha)} · ${b.hoja_ruta.repartidor_nombre} · ${b.hoja_ruta.vehiculo_placa}`}
                      </Link>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </Tarjeta>
          <CadenaCustodia envioId={e.id} />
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
                custodia: detalleEvento(ev.tipo, ev.payload),
                codigo: ev.tipo,
              }))}
            />
          )}
        </Tarjeta>
      </div>
      {/* Los diálogos invalidan el envío al terminar: zona y estados se vuelven a leer de la API. */}
      <DialogoRetener envioId={e.id} abierto={dialogo === "retener"} alCerrar={cerrarDialogo} alRetenido={cerrarDialogo} />
      <DialogoDesbloquear
        envioId={e.id}
        abierto={dialogo === "desbloquear"}
        alCerrar={cerrarDialogo}
        alDesbloqueado={cerrarDialogo}
      />
      <DialogoCorregirZona
        envioId={e.id}
        zonaActual={e.zona ?? null}
        abierto={dialogo === "zona"}
        alCerrar={cerrarDialogo}
        alCorregida={cerrarDialogo}
      />
    </div>
  );
}
