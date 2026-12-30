import type { components } from "@lucg/api-client";
import { Aviso, Boton, EstadoLista } from "@lucg/ui";
import { useCallback } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import { useTarifa } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaCorta, fechaHoraCorta } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  nombreDestino,
  TEXTOS_FORMULARIO,
  TEXTOS_TARIFAS as T,
  textoCambioDestino,
  textoCambioValor,
  textoRevision,
  textoVigencia,
} from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { CambioValor, InsigniaTarifa, TablaValores } from "./PanelTarifas";

type Tarifa = components["schemas"]["TarifaDetalleOut"];
type Revision = components["schemas"]["RevisionTarifaOut"];
type CambioDestino = components["schemas"]["CambioDestinoOut"];

/** El aviso de éxito con el que el formulario abre el detalle (`navegar(ruta, { state })`). */
export type EstadoDetalleTarifa = { aviso: string };

/** Una excepción nueva o quitada va en una línea; si cambió valores, uno por línea. */
function LineasDestino({ cambio }: { cambio: CambioDestino }) {
  const linea = textoCambioDestino(cambio);
  if (linea) return <span className="text-base wrap-anywhere text-ink">{linea}</span>;
  return cambio.valores.map((v) => {
    const { etiqueta, antes, despues } = textoCambioValor(v);
    return (
      <CambioValor
        key={v.campo}
        etiqueta={`${nombreDestino(cambio.municipio, cambio.zona)} · ${etiqueta}`}
        antes={antes}
        despues={despues}
      />
    );
  });
}

function Cambio({ revision }: { revision: Revision }) {
  const { vigente_desde: fecha, motivo } = revision;
  return (
    <li className="flex flex-col gap-1 border-l-4 border-line pl-3">
      <span className="text-base font-bold text-ink">{textoRevision(revision)}</span>
      {fecha ? (
        <CambioValor
          etiqueta={TEXTOS_FORMULARIO.vigenteDesde}
          antes={fechaCorta(fecha.antes)}
          despues={fechaCorta(fecha.despues)}
        />
      ) : null}
      {revision.cambios.map((c) => (
        <LineasDestino key={`${c.municipio}:${c.zona}`} cambio={c} />
      ))}
      {motivo ? (
        <span className="text-base whitespace-pre-line wrap-anywhere text-ink">{`${TEXTOS_FORMULARIO.motivo}: ${motivo}`}</span>
      ) : null}
      <span className="text-sm text-muted">{`${revision.autor} · ${fechaHoraCorta(revision.creado_en)}`}</span>
    </li>
  );
}

/** Editar la programada o corregir: solo lo que la API ofrece en `acciones_permitidas`. */
function Acciones({ tarifa }: { tarifa: Tarifa }) {
  const enLinea = useEnLinea();
  const navegar = useNavigate();
  const { conCuenta } = useParamsUrl();
  const editar = tarifa.acciones_permitidas.includes("EDITAR");
  const corregir = tarifa.acciones_permitidas.includes("CORREGIR");
  if (!editar && !corregir) return null;
  const abrir = (accion: "editar" | "corregir") => navegar(`/consola/tarifas/${tarifa.id}/${accion}${conCuenta}`);
  return (
    <div className="flex flex-col items-start gap-2">
      {editar ? (
        <Boton variante="secundario" disabled={!enLinea} onClick={() => abrir("editar")}>
          {T.editar}
        </Boton>
      ) : null}
      {corregir ? (
        <>
          <Boton variante="secundario" disabled={!enLinea} onClick={() => abrir("corregir")}>
            {T.corregir}
          </Boton>
          <p className="text-sm text-muted">{T.ayudaCorregir}</p>
        </>
      ) : null}
      <LineaSinConexion />
    </div>
  );
}

function Ficha({ id }: { id: string }) {
  const consulta = useTarifa(id);
  const { conCuenta } = useParamsUrl();
  const aviso = (useLocation().state as Partial<EstadoDetalleTarifa> | null)?.aviso;
  // Al aparecer, el aviso toma el foco: quien usa lector de pantalla oye que se guardó.
  const enfocar = useCallback((nodo: HTMLDivElement | null) => nodo?.focus(), []);

  if (consulta.error instanceof ErrorApi && consulta.error.status === 404) {
    return <EstadoLista estado="vacio" titulo={T.noEncontrada} />;
  }

  const volver = (tarifa: Tarifa) => {
    if (tarifa.cuenta_id === null) return `/consola/tarifas/general${conCuenta}`;
    const filtro = new URLSearchParams(conCuenta);
    filtro.set("pestana", "tarifas");
    return `/consola/cuentas/${tarifa.cuenta_id}?${filtro}`;
  };

  return (
    <EstadoConsulta consulta={consulta} queCargar={T.queCargarDetalle} forma="tarjetas">
      {(tarifa) => (
        <div className="flex flex-col gap-6">
          {aviso ? (
            <div ref={enfocar} tabIndex={-1}>
              <Aviso tipo="ok">{aviso}</Aviso>
            </div>
          ) : null}
          <div className="flex flex-col items-start gap-2">
            <Link to={volver(tarifa)} className={`${ENLACE} wrap-anywhere`}>
              {tarifa.cuenta_nombre ? T.volverACuenta(tarifa.cuenta_nombre) : T.volverAGeneral}
            </Link>
            <h1 className="font-display text-2xl font-bold wrap-anywhere text-navy-900">
              {T.tituloDetalle(tarifa.cuenta_nombre)}
            </h1>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink">
              <InsigniaTarifa estado={tarifa.estado} />
              <span>{textoVigencia(tarifa.vigente_desde, tarifa.vigente_hasta)}</span>
              <span>{tarifa.servicio_nombre}</span>
            </div>
          </div>
          <Acciones tarifa={tarifa} />
          <TablaValores valores={tarifa.valores} excepciones={tarifa.excepciones} />
          <section className="flex flex-col gap-3">
            <h2 className="font-display text-xl font-bold text-navy-900">{T.cambios}</h2>
            <ol className="flex flex-col gap-4">
              {tarifa.revisiones.map((r) => (
                <Cambio key={r.numero} revision={r} />
              ))}
            </ol>
          </section>
        </div>
      )}
    </EstadoConsulta>
  );
}

/** Detalle de una tarifa de cuenta o de la general, con todos sus cambios (5.1, D-09). Cada una se monta de nuevo. */
export default function DetalleTarifa() {
  const { id = "" } = useParams();
  return <Ficha key={id} id={id} />;
}
