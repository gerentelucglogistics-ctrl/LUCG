import { Aviso, Boton, EstadoLista, Selector, Tabla, TarjetaIndicador, type ColumnaTabla } from "@lucg/ui";
import { useId, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorCuentas, EstadoConsulta } from "../lib/componentes";
import {
  useCuentasAdmin,
  useResumenOperacion,
  type CuentaOperacion,
  type ResumenOperacion,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { ENLACE, TODOS } from "../lib/textos";
import {
  TEXTOS_OPERACION as T,
  textoAgotadosPorDevolver,
  textoAparte,
  textoDetallePqr,
  textoPorVencerEnTotal,
  textoSinAsignar,
} from "../lib/textosOperacion";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): las cifras las da la API, y cada enlace lleva el mismo filtro con el que ella las contó,
// para que la cifra de la tarjeta sea el total de la lista que abre.

type Atencion = {
  etiqueta: string;
  cifra: number;
  detalle?: string;
  nivel: "alerta" | "error";
  /** Cuántos de `cifra` piden atención, si no son todos. */
  piden?: number;
  destino: string;
};

/** Ruta de la consola con sus filtros, la cuenta filtrada y la de trabajo. */
function useEnlace() {
  const { params } = useParamsUrl();
  return (destino: string, cuentaId = params.get("cuenta_id")) => {
    const [ruta, query] = destino.split("?");
    const p = new URLSearchParams(query);
    if (cuentaId) p.set("cuenta_id", cuentaId);
    const cuenta = params.get("cuenta");
    if (cuenta) p.set("cuenta", cuenta);
    const texto = p.toString();
    return `/consola/${ruta}${texto ? `?${texto}` : ""}`;
  };
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="flex flex-col gap-4">
      <h2 id={id} className="font-display text-xl font-bold text-navy-900">
        {titulo}
      </h2>
      {children}
    </section>
  );
}

const REJILLA = "grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5";

function Cifras({ d }: { d: ResumenOperacion }) {
  const enlace = useEnlace();
  const navegar = useNavigate();
  const irA = (destino: string) => {
    const href = enlace(destino);
    return { href, alActivar: () => navegar(href) };
  };
  const { atencion: a, estado: e, aparte } = d;

  const atencion: Atencion[] = [
    {
      etiqueta: T.tarjetaVencidos,
      cifra: a.vencidos,
      detalle: textoSinAsignar(a.vencidos_sin_asignar),
      nivel: "error",
      destino: "operacion/pendientes?plazo=vencidos",
    },
    {
      etiqueta: T.tarjetaPorVencer,
      cifra: a.por_vencer_sin_asignar,
      detalle: textoPorVencerEnTotal(a.por_vencer),
      nivel: "alerta",
      destino: "operacion/pendientes?plazo=por_vencer&asignacion=sin_asignar",
    },
    {
      etiqueta: T.tarjetaNovedades,
      cifra: a.novedades_sin_decidir,
      detalle: T.detalleNovedades,
      nivel: "alerta",
      // «Sin decidir» no cuenta los agotados: la lista tampoco.
      destino: "rutas/novedades?decision=pendiente&agotados=no",
    },
    {
      etiqueta: T.tarjetaAgotados,
      cifra: a.agotados,
      detalle: textoAgotadosPorDevolver(a.agotados_por_devolver),
      nivel: "error",
      piden: a.agotados - a.agotados_por_devolver,
      destino: "rutas/novedades?agotados=si",
    },
    {
      etiqueta: T.tarjetaPqr,
      cifra: a.pqr_por_vencer_o_vencidas,
      detalle: textoDetallePqr(a.pqr_vencidas),
      nivel: a.pqr_vencidas > 0 ? "error" : "alerta",
      destino: "pqr?plazo=por_vencer_o_vencidas",
    },
  ];
  const pide = (t: Atencion) => (t.piden ?? t.cifra) > 0;

  const estados: [string, number, string?][] = [
    [T.tarjetaEnBodega, e.en_bodega, "en-inventario"],
    [T.tarjetaAsignados, e.asignados, "asignados"],
    [T.tarjetaEnRuta, e.en_ruta, "en-ruta"],
    [T.tarjetaEntregadosHoy, e.entregados_hoy],
    [T.tarjetaDevueltos, e.devueltos_bodega, "devueltos-bodega"],
  ];

  // `textoAparte` omite la parte en 0: se pide de a una para darle su destino.
  const partesAparte = [
    { textos: textoAparte(aparte.vencidos_en_devolucion, 0), destino: "vencidos_en_devolucion" },
    { textos: textoAparte(0, aparte.sin_plazo), destino: "sin_plazo" },
  ].flatMap(({ textos, destino }) => textos.map((texto) => ({ texto, destino })));

  return (
    <>
      <Seccion titulo={T.tituloAtencion}>
        {atencion.some(pide) ? null : <p className="text-base text-ink">{T.nadaPide}</p>}
        <div className={REJILLA}>
          {atencion.map((t) => (
            <TarjetaIndicador
              key={t.etiqueta}
              etiqueta={t.etiqueta}
              cifra={String(t.cifra)}
              detalle={t.detalle}
              nivel={pide(t) ? t.nivel : undefined}
              {...irA(t.destino)}
            />
          ))}
        </div>
      </Seccion>
      <Seccion titulo={T.tituloEstado}>
        <div className={REJILLA}>
          {estados.map(([etiqueta, cifra, grupo]) => (
            <TarjetaIndicador
              key={etiqueta}
              etiqueta={etiqueta}
              cifra={String(cifra)}
              {...(grupo ? irA(`operacion/pendientes?plazo=todos&grupo=${grupo}`) : {})}
            />
          ))}
        </div>
        {partesAparte.length > 0 ? (
          <p className="flex flex-wrap items-center gap-x-2 text-sm text-ink">
            <span>{T.aparte}</span>
            {partesAparte.map(({ texto, destino }, i) => (
              <span key={destino} className="inline-flex items-center gap-x-2">
                {i > 0 ? <span aria-hidden="true">·</span> : null}
                <Link
                  to={enlace(`operacion/pendientes?plazo=${destino}`)}
                  className={`${ENLACE} inline-flex min-h-tactil items-center`}
                >
                  {texto}
                </Link>
              </span>
            ))}
          </p>
        ) : null}
      </Seccion>
    </>
  );
}

type FilaCuenta = { id: string | null; nombre: string; cifras: CuentaOperacion | null; pqr: number };

function PorCuenta({ d }: { d: ResumenOperacion }) {
  const enlace = useEnlace();
  const filas: FilaCuenta[] = [
    ...d.por_cuenta.map((c) => ({ id: c.cuenta_id, nombre: c.nombre, cifras: c, pqr: c.pqr_por_vencer_o_vencidas })),
    ...(d.pqr_sin_cuenta > 0 ? [{ id: null, nombre: T.sinCuenta, cifras: null, pqr: d.pqr_sin_cuenta }] : []),
  ];
  if (filas.length === 0) return null;

  const cifra = (
    clave: "pendientes" | "vencidos" | "por_vencer_sin_asignar" | "novedades_sin_decidir" | "agotados",
    titulo: string,
  ): ColumnaTabla<FilaCuenta> => ({ clave, titulo, numerica: true, celda: (f) => f.cifras?.[clave] ?? "—" });
  const columnas: ColumnaTabla<FilaCuenta>[] = [
    {
      clave: "cuenta",
      titulo: T.columnaCuenta,
      celda: (f) =>
        f.id ? (
          <Link to={enlace("operacion", f.id)} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
            {f.nombre}
          </Link>
        ) : (
          f.nombre
        ),
    },
    cifra("pendientes", T.columnaPendientes),
    cifra("vencidos", T.columnaVencidos),
    cifra("por_vencer_sin_asignar", T.columnaPorVencer),
    cifra("novedades_sin_decidir", T.columnaNovedades),
    cifra("agotados", T.columnaAgotados),
    { clave: "pqr", titulo: T.columnaPqr, numerica: true, celda: (f) => f.pqr },
  ];

  return (
    <Seccion titulo={T.tituloPorCuenta}>
      <Tabla etiqueta={T.tituloPorCuenta} columnas={columnas} filas={filas} claveFila={(f) => f.id ?? "sin-cuenta"} />
    </Seccion>
  );
}

/** Tablero «Operación» (D-06 a D-08): lo que pide atención, el estado de la operación y la tabla por cuenta. */
export default function Operacion() {
  const { params, poner } = useParamsUrl();
  // `cuenta_id` es el filtro; `cuenta` es la cuenta de trabajo del marco.
  const cuentaId = params.get("cuenta_id") || undefined;
  const cuentas = useCuentasAdmin(undefined, undefined);
  const consulta = useResumenOperacion(cuentaId);
  const d = consulta.data;
  // Un refresco que falla deja las cifras; un 403 sí las quita.
  const sinActualizar =
    d !== undefined && consulta.isError && !(consulta.error instanceof ErrorApi && consulta.error.status === 403);

  // Mientras carga, el nombre sale de la lista del filtro: nunca «Todas las cuentas» con una elegida.
  const nombreCuenta =
    cuentaId && (d?.cuenta_nombre ?? cuentas.data?.find((c) => c.id === cuentaId)?.nombre ?? T.filtroCuenta);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1 md:flex-row md:items-end md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
          <p className="text-sm text-muted">{T.descripcion(nombreCuenta)}</p>
        </div>
        {d ? <p className="text-sm text-muted">{T.actualizado(d.calculado_en)}</p> : null}
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroCuenta}
            valor={cuentaId ?? TODOS}
            alCambiar={(v) => poner({ cuenta_id: v === TODOS ? null : v })}
            opciones={[
              { valor: TODOS, texto: T.todas },
              ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
            ]}
          />
        </div>
        <Boton variante="secundario" onClick={() => poner({ cuenta_id: null })} disabled={cuentaId === undefined}>
          {T.limpiarFiltro}
        </Boton>
      </div>
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      {sinActualizar ? <Aviso tipo="alerta">{T.avisoSinActualizar(d.calculado_en)}</Aviso> : null}
      <EstadoConsulta
        consulta={{ ...consulta, isError: consulta.isError && !sinActualizar }}
        queCargar="el tablero"
        forma="tarjetas"
      >
        {(r) =>
          // Las PQR no necesitan envíos: con alguna, el tablero se muestra.
          !r.hay_envios && r.atencion.pqr_por_vencer_o_vencidas === 0 ? (
            <EstadoLista estado="vacio" titulo={T.vacioTitulo} instruccion={T.vacioInstruccion} />
          ) : (
            <>
              <Cifras d={r} />
              {cuentaId === undefined ? <PorCuenta d={r} /> : null}
            </>
          )
        }
      </EstadoConsulta>
    </div>
  );
}
