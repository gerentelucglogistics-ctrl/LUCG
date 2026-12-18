import type { components } from "@lucg/api-client";
import { Aviso, Boton, EstadoLista, Selector, Tabla, Tarjeta, type ColumnaTabla } from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { useState, type ComponentType } from "react";
import { Link, useParams } from "react-router-dom";
import { EstadoConsulta } from "../lib/componentes";
import {
  useConflicto,
  useConflictos,
  useYo,
  type AccionConflicto,
  type EstadoConflicto,
  type FiltrosConflictos,
} from "../lib/consultas";
import { fechaCorta, fechaHora, pesos } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { textoEstadoOperativo } from "../lib/textosBodega";
import {
  TEXTOS_CONFLICTOS as T,
  textoMotivoConflicto,
  textosAvisosBultos,
  textoTipoConflicto,
} from "../lib/textosConflictos";
import { textoCausa } from "../lib/textosNovedades";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoAplicar, DialogoDescartar, type PropsDialogoConflicto } from "./DialogosConflictos";

// Bandeja de conflictos de la sección Rutas (3.5, D-04, D-06, D-07, D-09): solo presentación. Qué acciones proceden
// (`acciones_permitidas`), los avisos por bulto y el documento enmascarado los da la API (regla 5, T-3.5-40); los botones
// solo se muestran con `conflictos.resolver`. Los filtros viven en la URL y viajan tal cual.

type Conflicto = components["schemas"]["ConflictoOut"];
type Detalle = components["schemas"]["ConflictoDetalleOut"];
type Accion = { accion: AccionConflicto; conflicto: Pick<Conflicto, "id" | "guia"> };

const ESTADOS: readonly EstadoConflicto[] = ["ABIERTO", "APLICADO", "DESCARTADO"];
/** El estado que la API usa sin filtro: la URL no lo escribe. */
const POR_DEFECTO: EstadoConflicto = "ABIERTO";

const ENLACE_VOLVER =
  "inline-flex min-h-tactil items-center gap-2 self-start text-sm font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";
const ENLACE_EXTERNO = `${ENLACE} inline-flex min-h-tactil items-center self-start text-base`;

/** Permiso para resolver: sin él la fila y el detalle no ofrecen botones (la API responde 403 de todos modos). */
function usePuedeResolver(): boolean {
  return (useYo().data?.permisos ?? []).includes("conflictos.resolver");
}

/** Exactamente las `acciones_permitidas` de la API; sin red, deshabilitadas. */
function BotonesAcciones({ conflicto, alAbrir }: { conflicto: Conflicto | Detalle; alAbrir: (a: Accion) => void }) {
  const enLinea = useEnLinea();
  if (conflicto.acciones_permitidas.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {conflicto.acciones_permitidas.map((accion) => (
        <Boton
          key={accion}
          variante="secundario"
          disabled={!enLinea}
          aria-label={`${T.acciones[accion]} ${conflicto.guia}`}
          onClick={() => alAbrir({ accion, conflicto: { id: conflicto.id, guia: conflicto.guia } })}
        >
          {T.acciones[accion]}
        </Boton>
      ))}
    </div>
  );
}

const DIALOGOS: Record<AccionConflicto, ComponentType<PropsDialogoConflicto>> = {
  APLICAR: DialogoAplicar,
  DESCARTAR: DialogoDescartar,
};

/**
 * Acción abierta y éxito, compartidos por la bandeja y el detalle: `abrir` para los botones y `dialogo` para pintar el
 * diálogo de la acción abierta.
 */
function useAccion() {
  const [accion, setAccion] = useState<Accion | null>(null);
  const [exito, setExito] = useState<string[] | null>(null);
  const Dialogo = accion ? DIALOGOS[accion.accion] : null;
  return {
    exito,
    abrir: (a: Accion) => {
      setExito(null);
      setAccion(a);
    },
    dialogo:
      accion && Dialogo ? (
        <Dialogo
          conflicto={accion.conflicto}
          abierto
          alCerrar={() => setAccion(null)}
          alResolver={(mensajes) => {
            setAccion(null);
            setExito(mensajes);
          }}
        />
      ) : null,
  };
}

function AvisoExito({ mensajes }: { mensajes: string[] | null }) {
  if (!mensajes) return null;
  return (
    <Aviso tipo="ok">
      {mensajes.map((m) => (
        <span key={m} className="block">
          {m}
        </span>
      ))}
    </Aviso>
  );
}

export function Conflictos() {
  const { params, poner, conCuenta } = useParamsUrl();
  const puedeResolver = usePuedeResolver();
  // Un valor desconocido de la URL no llega a la API.
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const hoja = params.get("hoja") ?? "";
  const envio = params.get("envio") ?? "";
  const filtros: FiltrosConflictos = {
    ...(estado ? { estado } : {}),
    ...(hoja ? { hoja_ruta_id: hoja } : {}),
    ...(envio ? { envio_id: envio } : {}),
  };
  const consulta = useConflictos(filtros);
  const { exito, abrir, dialogo } = useAccion();
  const hayFiltros = (estado !== undefined && estado !== POR_DEFECTO) || hoja !== "" || envio !== "";

  const columnas: ColumnaTabla<Conflicto>[] = [
    {
      clave: "guia",
      titulo: T.columnas.guia,
      celda: (c) => (
        <Link to={`/consola/envios/${c.envio_id}${conCuenta}`} className={ENLACE}>
          {c.guia}
        </Link>
      ),
    },
    { clave: "tipo", titulo: T.columnas.tipo, celda: (c) => textoTipoConflicto(c.tipo) },
    { clave: "motivo", titulo: T.columnas.motivo, celda: (c) => textoMotivoConflicto(c.motivo) },
    { clave: "repartidor", titulo: T.columnas.repartidor, celda: (c) => c.repartidor_nombre ?? T.vacio },
    { clave: "hora", titulo: T.columnas.hora, celda: (c) => fechaHora(c.hora_dispositivo) },
    { clave: "veces", titulo: T.columnas.veces, celda: (c) => <span className="tabular-nums">{c.veces}</span> },
    {
      clave: "detalle",
      titulo: T.detalle.verDetalle,
      celda: (c) => (
        <Link
          to={`/consola/rutas/conflictos/${c.id}${conCuenta}`}
          className={ENLACE}
          aria-label={`${T.detalle.verDetalle} ${c.guia}`}
        >
          {T.detalle.verDetalle}
        </Link>
      ),
    },
    ...(puedeResolver
      ? [{ clave: "acciones", titulo: T.columnas.acciones, celda: (c: Conflicto) => <BotonesAcciones conflicto={c} alAbrir={abrir} /> }]
      : []),
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroEstado}
            valor={estado ?? POR_DEFECTO}
            alCambiar={(v) => poner({ estado: v === POR_DEFECTO ? null : v })}
            opciones={ESTADOS.map((e) => ({ valor: e, texto: T.estados[e] }))}
          />
        </div>
        <Boton variante="secundario" onClick={() => poner({ estado: null, hoja: null, envio: null })} disabled={!hayFiltros}>
          {T.limpiar}
        </Boton>
      </div>
      <AvisoExito mensajes={exito} />
      <EstadoConsulta consulta={consulta} queCargar={T.queCargar}>
        {(conflictos) =>
          conflictos.length === 0 ? (
            hayFiltros ? (
              <EstadoLista estado="vacio" titulo={T.vacioFiltrosTitulo} instruccion={T.vacioFiltrosInstruccion} />
            ) : (
              <EstadoLista estado="vacio" titulo={T.vacioTitulo} instruccion={T.vacioInstruccion} />
            )
          ) : (
            <Tabla etiqueta={T.etiquetaTabla} columnas={columnas} filas={conflictos} claveFila={(c) => c.id} />
          )
        }
      </EstadoConsulta>
      {dialogo}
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

/** Lo que reportó el teléfono: receptor, documento ya enmascarado por la API (D-07), causa, nota, cobro y observaciones. */
function Reportado({ d }: { d: Detalle }) {
  const receptor = d.receptor_nombre ? [d.receptor_tipo, d.receptor_nombre].filter(Boolean).join(" · ") : null;
  const datos: [string, string | null | undefined][] = [
    [T.detalle.receptor, receptor],
    [T.detalle.documento, d.documento],
    [T.detalle.causa, d.causa ? textoCausa(d.causa, d.causa_nombre) : null],
    [T.detalle.nota, d.nota],
    [T.detalle.fechaAcordada, d.fecha_acordada ? fechaCorta(d.fecha_acordada) : null],
    [T.detalle.recaudo, d.recaudo != null ? pesos(d.recaudo) : null],
    [T.detalle.observaciones, d.observaciones],
  ];
  const presentes = datos.filter((x): x is [string, string] => Boolean(x[1]));
  if (presentes.length === 0) return null;
  return (
    <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
      {presentes.map(([etiqueta, valor]) => (
        <Dato key={etiqueta} etiqueta={etiqueta} valor={valor} />
      ))}
    </dl>
  );
}

/** Ubicación, fotos y firma con URL firmada (regla 6) y las que faltan por subir, tal como las da la API (D-09). */
function UbicacionEvidencias({ d }: { d: Detalle }) {
  const subidas = d.evidencias.filter((ev) => ev.subida && ev.url);
  const fotos = subidas.filter((ev) => ev.clase === "FOTO");
  const firmas = subidas.filter((ev) => ev.clase === "FIRMA");
  const enlaces = [
    ...fotos.map((ev, i) => ({ ev, texto: T.detalle.verFoto(i + 1) })),
    ...firmas.map((ev, i) => ({ ev, texto: T.detalle.verFirma(i + 1, firmas.length) })),
  ];
  return (
    <>
      {d.mapa ? (
        <a href={d.mapa} target="_blank" rel="noopener noreferrer" className={ENLACE_EXTERNO}>
          {T.detalle.verMapa}
        </a>
      ) : null}
      {d.marca_ubicacion === "SIN_COORDENADAS" ? <Aviso tipo="alerta">{T.detalle.sinCoordenadas}</Aviso> : null}
      {d.marca_ubicacion === "PRECISION_BAJA" ? <Aviso tipo="alerta">{T.detalle.precisionBaja(d.precision_m)}</Aviso> : null}
      {enlaces.length > 0 ? (
        <div className="flex flex-wrap gap-4">
          {enlaces.map(({ ev, texto }) => (
            // URL firmada que vence pronto: se abre en otra pestaña sin acceso a la consola y no se guarda.
            <a key={ev.id} href={ev.url!} target="_blank" rel="noopener noreferrer" className={ENLACE_EXTERNO}>
              {texto}
            </a>
          ))}
        </div>
      ) : null}
      {d.evidencias_pendientes > 0 ? <Aviso tipo="info">{T.fotosFaltantes(d.evidencias_pendientes)}</Aviso> : null}
    </>
  );
}

function FichaConflicto({ d, puedeResolver, alAbrir }: { d: Detalle; puedeResolver: boolean; alAbrir: (a: Accion) => void }) {
  const { conCuenta } = useParamsUrl();
  const avisos = textosAvisosBultos(d.avisos, d.bultos);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.detalle.titulo(d.guia)}</h1>
        <Link to={`/consola/envios/${d.envio_id}${conCuenta}`} className={`${ENLACE} self-start text-sm`}>
          {d.guia}
        </Link>
      </div>
      <Tarjeta className="flex flex-col gap-4">
        <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Dato etiqueta={T.columnas.tipo} valor={textoTipoConflicto(d.tipo)} />
          <Dato etiqueta={T.columnas.motivo} valor={textoMotivoConflicto(d.motivo)} />
          <Dato etiqueta={T.columnas.estado} valor={T.estados[d.estado]} />
          <Dato etiqueta={T.columnas.repartidor} valor={d.repartidor_nombre ?? T.vacio} />
          <Dato etiqueta={T.columnas.hora} valor={fechaHora(d.hora_dispositivo)} />
          <Dato etiqueta={T.columnas.recibido} valor={fechaHora(d.ultimo_en)} />
          <Dato etiqueta={T.columnas.veces} valor={String(d.veces)} />
        </dl>
        {avisos.length > 0 ? (
          <div className="flex flex-col gap-2" aria-label={T.detalle.avisos} role="group">
            {avisos.map((a) => (
              <Aviso key={a} tipo="alerta">
                {a}
              </Aviso>
            ))}
          </div>
        ) : null}
        {puedeResolver ? <BotonesAcciones conflicto={d} alAbrir={alAbrir} /> : null}
      </Tarjeta>
      <Tarjeta className="flex flex-col gap-4">
        <h2 className="text-xl font-bold text-navy-900">{T.detalle.reportado}</h2>
        <Reportado d={d} />
        <UbicacionEvidencias d={d} />
      </Tarjeta>
      <Tarjeta className="flex flex-col gap-2">
        <h2 className="text-xl font-bold text-navy-900">{T.detalle.bultos}</h2>
        <ul className="flex flex-col gap-1">
          {d.bultos.map((b) => (
            <li key={b.bulto_id} className="text-base text-ink">
              <span className="font-bold">{b.codigo_mostrado}</span> · {textoEstadoOperativo(b.estado)}
            </li>
          ))}
        </ul>
      </Tarjeta>
      {d.estado !== "ABIERTO" ? (
        <Tarjeta className="flex flex-col gap-4">
          <h2 className="text-xl font-bold text-navy-900">{T.detalle.resolucion}</h2>
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {d.resuelto_por_nombre ? <Dato etiqueta={T.detalle.resueltoPor} valor={d.resuelto_por_nombre} /> : null}
            {d.resuelto_en ? <Dato etiqueta={T.detalle.resueltoEn} valor={fechaHora(d.resuelto_en)} /> : null}
            {d.motivo_resolucion ? <Dato etiqueta={T.detalle.motivoResolucion} valor={d.motivo_resolucion} /> : null}
          </dl>
        </Tarjeta>
      ) : null}
    </div>
  );
}

/** Detalle para decidir (D-06): `rutas/conflictos/:id`, ruta oculta del menú. */
export function DetalleConflicto() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = useConflicto(id);
  const puedeResolver = usePuedeResolver();
  const { exito, abrir, dialogo } = useAccion();
  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/rutas/conflictos${conCuenta}`} className={ENLACE_VOLVER}>
        <ArrowLeft className="size-4" aria-hidden="true" />
        {T.detalle.volver}
      </Link>
      <AvisoExito mensajes={exito} />
      <EstadoConsulta consulta={consulta} queCargar={T.detalle.queCargar} forma="tarjetas">
        {(d) => <FichaConflicto d={d} puedeResolver={puedeResolver} alAbrir={abrir} />}
      </EstadoConsulta>
      {dialogo}
    </div>
  );
}
