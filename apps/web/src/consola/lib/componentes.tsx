import { Aviso, Boton, EstadoLista, Paginador, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { Printer, TriangleAlert } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { esCuentaSinConector, falloReemplaza } from "./conector";
import { LIMITE_PAGINA, periodoPorDefecto, useImprimirEtiquetas, usePeriodos } from "./consultas";
import { ErrorApi } from "./errores";
import { abrirVentanaPdf } from "./imprimir";
import { ENLACE, SIN_ACCIONES, SIN_CONEXION, TODOS } from "./textos";
import { textoRechazo } from "./textosRecepcion";
import { useEnLinea } from "./useEnLinea";
import { useParamsUrl } from "./useParamsUrl";

type ConsultaMinima<T> = { data?: T; error?: unknown; isError: boolean; refetch: () => unknown };

/** Pantalla que la API rechazó con 403: el menú oculta lo que no se puede usar, pero la decisión es de la API (Pitfall 11). */
export function SinPermiso() {
  return <EstadoLista estado="vacio" titulo="Sin permiso" instruccion="No tienes permiso para ver esta pantalla." />;
}

/**
 * La cuenta elegida existe pero no usa el conector IMILE (D-08 de 3.5.1). El enlace lleva solo `?cuenta=`: el resto de la
 * URL son filtros de la pantalla que se deja.
 */
export function SinConector() {
  const { conCuenta } = useParamsUrl();
  return (
    <EstadoLista
      estado="vacio"
      titulo="Esta cuenta no usa el conector IMILE"
      instruccion="Elige otra cuenta en el encabezado o busca sus envíos."
      accion={
        <Link to={`/consola/envios${conCuenta}`} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
          Ir a Envíos
        </Link>
      }
    />
  );
}

/** Aviso de un refresco fallido sobre datos que siguen en pantalla. */
export function AvisoSinActualizar({ que, alReintentar }: { que: string; alReintentar: () => void }) {
  return (
    <Aviso
      tipo="alerta"
      accion={
        <Boton variante="secundario" onClick={alReintentar}>
          Reintentar
        </Boton>
      }
    >
      {`No pudimos actualizar ${que}. Lo que ves puede estar desactualizado.`}
    </Aviso>
  );
}

/**
 * Los tres estados de una consulta antes de tener datos: sin conexión (se evalúa primero: una consulta pausada queda
 * pendiente y mostraría el esqueleto), error con «Reintentar» y cargando. Con datos llama a `children`, también si el
 * refresco falló, con su aviso (`falloReemplaza`). `queCargar` completa «No pudimos cargar …» (p. ej. «las
 * importaciones»).
 */
export function EstadoConsulta<T>({
  consulta,
  queCargar,
  forma = "tabla",
  children,
}: {
  consulta: ConsultaMinima<T>;
  queCargar: string;
  forma?: "tabla" | "tarjetas";
  children: (datos: T) => ReactNode;
}) {
  const enLinea = useEnLinea();
  const d = consulta.data;
  if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
  if (consulta.isError && (d === undefined || falloReemplaza(consulta.error))) {
    if (consulta.error instanceof ErrorApi && consulta.error.status === 403) return <SinPermiso />;
    if (esCuentaSinConector(consulta.error)) return <SinConector />;
    return (
      <EstadoLista
        estado="error"
        mensaje={`No pudimos cargar ${queCargar}. Revisa la conexión y toca «Reintentar».`}
        alReintentar={() => void consulta.refetch()}
      />
    );
  }
  if (!d) return <EstadoLista estado="cargando" forma={forma} />;
  // El aviso ocupa siempre su posición: al aparecer no vuelve a montar lo de abajo.
  return (
    <>
      {consulta.isError ? <AvisoSinActualizar que={queCargar} alReintentar={() => void consulta.refetch()} /> : null}
      {children(d)}
    </>
  );
}

type Pagina<T> = { items: T[]; total: number; posicion: number; limite: number };

/** Lista paginada por la API: estados de la consulta, vacío con instrucción, tabla y paginador. */
export function ListaPaginada<T>({
  consulta,
  etiqueta,
  queCargar = etiqueta.toLowerCase(),
  vacio,
  columnas,
  claveFila,
  alPaginar,
  alActivarFila,
  encima,
  desplazable,
  anchoMinimo,
  sinPaginadorSiCabe,
}: {
  consulta: ConsultaMinima<Pagina<T>>;
  etiqueta: string;
  queCargar?: string;
  vacio: { titulo: string; instruccion: string; accion?: ReactNode };
  columnas: ColumnaTabla<T>[];
  claveFila: (fila: T) => string;
  alPaginar: (posicion: number) => void;
  alActivarFila?: (fila: T) => void;
  /** Aviso sobre la tabla, solo cuando hay filas. */
  encima?: (d: Pagina<T>) => ReactNode;
  /** Para las que no caben a 1024 px: se desplaza la tabla y no la página (`Tabla`). */
  desplazable?: boolean;
  /** Clase de ancho mínimo de la tabla desplazable, p. ej. `min-w-[72rem]`. */
  anchoMinimo?: string;
  /** Sin paginador cuando todo cabe en la primera página. */
  sinPaginadorSiCabe?: boolean;
}) {
  return (
    <EstadoConsulta consulta={consulta} queCargar={queCargar}>
      {(d) =>
        d.items.length === 0 ? (
          <EstadoLista estado="vacio" titulo={vacio.titulo} instruccion={vacio.instruccion} accion={vacio.accion} />
        ) : (
          <div className="flex flex-col gap-4">
            {encima?.(d)}
            <Tabla
              etiqueta={etiqueta}
              columnas={columnas}
              filas={d.items}
              claveFila={claveFila}
              alActivarFila={alActivarFila}
              desplazable={desplazable}
              anchoMinimo={anchoMinimo}
            />
            {sinPaginadorSiCabe && d.posicion === 0 && d.total <= d.items.length ? null : (
              <Paginador total={d.total} posicion={d.posicion} limite={d.limite || LIMITE_PAGINA} alCambiar={alPaginar} />
            )}
          </div>
        )
      }
    </EstadoConsulta>
  );
}

/**
 * Pantalla sin periodo en la URL: lleva al periodo que toca según los estados de la API y conserva `?cuenta=`. Sin periodos
 * muestra el vacío con instrucción y no redirige.
 */
export function RedirigirAPeriodo({
  titulo,
  abierto,
  destino,
}: {
  titulo: string;
  abierto: "abierto-mas-reciente" | "abierto-mas-antiguo";
  /** Ruta de la pantalla con periodo, sin barra final: `/consola/liquidacion`. */
  destino: string;
}) {
  const { search } = useLocation();
  const periodos = usePeriodos();
  return (
    <EstadoConsulta consulta={periodos} queCargar="los periodos">
      {(d) => {
        const periodo = periodoPorDefecto(d, abierto);
        if (periodo !== undefined) return <Navigate replace to={`${destino}/${periodo}${search}`} />;
        return (
          <div className="flex flex-col gap-4">
            <h1 className="text-2xl font-bold text-navy-900">{titulo}</h1>
            <EstadoLista
              estado="vacio"
              titulo="Aún no hay periodos de liquidación"
              instruccion="Aún no hay periodos de liquidación. Se crean al importar entregas."
            />
          </div>
        );
      }}
    </EstadoConsulta>
  );
}

/** Aviso de un periodo cerrado: lo que diga `children` y, si la API la dio, la huella del cierre. */
export function AvisoCerrado({ huella, children }: { huella: string | null; children: ReactNode }) {
  return (
    <Aviso tipo="ok">
      {children}
      {huella ? (
        <span className="block">
          Huella: <code className="break-all">{huella}</code>
        </span>
      ) : null}
    </Aviso>
  );
}

/** Insignia de un repartidor sin documento (docs/legal/pago-repartidores.md): no se le puede pagar hasta tenerlo. */
export function InsigniaSinDocumento() {
  return (
    <span className="inline-flex h-6 items-center rounded-full bg-estado-alerta-fondo px-2 text-sm font-bold text-ink">
      sin documento
    </span>
  );
}

/**
 * Cancelar y guardar de un diálogo de formulario; guardar se deshabilita sin conexión o mientras se envía.
 * `textoVolver` cambia «Cancelar» donde se confundiría con una acción de la pantalla.
 */
export function PieFormulario({
  alCerrar,
  alGuardar,
  habilitado,
  ocupado,
  textoGuardar,
  textoVolver = "Cancelar",
  esperarAlGuardar = false,
}: {
  alCerrar: () => void;
  alGuardar: () => void;
  habilitado: boolean;
  ocupado: boolean;
  textoGuardar: string;
  textoVolver?: string;
  /** Mientras guarda no se puede volver: quien cierra creería que canceló algo que la API ya guardó. */
  esperarAlGuardar?: boolean;
}) {
  const enLinea = useEnLinea();
  return (
    <>
      <Boton variante="secundario" disabled={esperarAlGuardar && ocupado} onClick={alCerrar}>
        {textoVolver}
      </Boton>
      <Boton ocupado={ocupado} disabled={!habilitado || !enLinea || ocupado} onClick={alGuardar}>
        {textoGuardar}
      </Boton>
    </>
  );
}

/** «antes → después»: la flecha no se lee; el lector de pantalla oye «de … a …». */
function DeAntesADespues({ antes, despues }: { antes: string; despues: string }) {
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

/** «etiqueta: antes → después». */
export function CambioValor({ etiqueta, ...cambio }: { etiqueta: string; antes: string; despues: string }) {
  return (
    <span className="text-base wrap-anywhere text-ink">
      {`${etiqueta}: `}
      <DeAntesADespues {...cambio} />
    </span>
  );
}

/** Línea que avisa que las acciones están deshabilitadas sin conexión. */
export function LineaSinConexion() {
  return useEnLinea() ? null : <p className="text-sm text-ink">{SIN_ACCIONES}</p>;
}

/** Insignia de un aliado sin cláusula de transmisión: icono y texto, no solo color (D-21). */
export function InsigniaClausulaPendiente() {
  return (
    <span className="inline-flex h-6 items-center gap-1 rounded-full bg-estado-alerta-fondo px-2 text-sm font-bold text-ink">
      <TriangleAlert className="size-4" aria-hidden="true" />
      Falta cláusula de transmisión
    </span>
  );
}

/** Cifra de un conteo dentro de un `<dl>`: el valor llega de la API, aquí no se calcula (regla 5). */
export function Cifra({ clave, etiqueta, valor }: { clave: string; etiqueta: string; valor: number }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd data-testid={`cifra-${clave}`} className="text-2xl font-bold tabular-nums text-navy-900">
        {valor}
      </dd>
    </div>
  );
}

const FALLO_IMPRIMIR = "No pudimos generar las etiquetas. Revisa la conexión e inténtalo de nuevo.";

/**
 * Pide a la API el PDF de etiquetas de un envío o de una relación y lo abre para imprimir (D-07, D-09). Una clave por
 * clic: cada impresión queda auditada. Qué bultos se etiquetan lo decide la API (D-08), también a pedido; el rechazo se
 * muestra con el texto de su código. La pantalla decide si lo muestra (permiso `etiquetas.imprimir`) y pone el texto del botón.
 */
export function BotonImprimir({
  pedido,
  children,
}: {
  /** Con `bulto_ids` y `a_pedido` pide la etiqueta LUCG de un bulto concreto (D-08); la API decide si procede. */
  pedido: { envio_id: string; bulto_ids?: string[]; a_pedido?: boolean } | { relacion_id: string };
  children: ReactNode;
}) {
  const enLinea = useEnLinea();
  const imprimir = useImprimirEtiquetas();
  // Con la pestaña bloqueada la mutación devuelve la URL del PDF: se ofrece «Abrir PDF» y se libera al cambiar o salir.
  const enlace = imprimir.data ?? null;
  useEffect(() => (enlace ? () => URL.revokeObjectURL(enlace) : undefined), [enlace]);
  return (
    <div className="flex flex-col gap-2">
      <Boton
        variante="secundario"
        ocupado={imprimir.isPending}
        disabled={!enLinea || imprimir.isPending}
        // La pestaña se abre aquí, dentro del gesto del usuario (ME-01); el PDF llega a ella cuando responde la API.
        onClick={() => imprimir.mutate({ ...pedido, clave: crypto.randomUUID(), ventana: abrirVentanaPdf() })}
      >
        <Printer className="size-4" aria-hidden="true" />
        {children}
      </Boton>
      {imprimir.isError ? <Aviso tipo="error">{textoRechazo(imprimir.error, FALLO_IMPRIMIR)}</Aviso> : null}
      {enlace ? (
        <Aviso tipo="alerta">
          El navegador no abrió la pestaña de las etiquetas.{" "}
          <a href={enlace} target="_blank" rel="noopener" className={ENLACE}>
            Abrir PDF
          </a>
        </Aviso>
      ) : null}
    </div>
  );
}

/** Referencias y municipios largos pasan a otra línea dentro de su celda. */
export function TextoLargo({ texto }: { texto: string }) {
  return <span className="inline-block min-w-24 wrap-anywhere">{texto}</span>;
}

/** Filtro de una lista que vive en la URL: `TODOS` lo quita y cambiarlo vuelve a la primera página. */
export function FiltroUrl({
  etiqueta,
  clave,
  valor,
  opciones,
  clavePagina = "posicion",
}: {
  etiqueta: string;
  clave: string;
  clavePagina?: string;
  valor: string | undefined;
  opciones: { valor: string; texto: string }[];
}) {
  const { poner } = useParamsUrl();
  return (
    <div className="md:w-60">
      <Selector
        etiqueta={etiqueta}
        valor={valor ?? TODOS}
        alCambiar={(v) => poner({ [clave]: v === TODOS ? null : v, [clavePagina]: null })}
        opciones={opciones}
      />
    </div>
  );
}

/** La lista de cuentas de un filtro no cargó (ME-03): se dice, en vez de dejar el selector vacío. */
export function ErrorCuentas({ alReintentar }: { alReintentar: () => void }) {
  return (
    <Aviso
      tipo="error"
      accion={
        <Boton variante="secundario" onClick={alReintentar}>
          Reintentar
        </Boton>
      }
    >
      No pudimos cargar las cuentas.
    </Aviso>
  );
}
