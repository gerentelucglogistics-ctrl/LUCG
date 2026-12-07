import { Aviso, Boton, Campo, EstadoLista, Paginador, Selector, Tabla, TarjetaIndicador, type ColumnaTabla } from "@lucg/ui";
import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { LIMITE_PAGINA, useHallazgos, type ControlCalidad } from "../lib/consultas";
import { TEXTO_CONTROL, textoControl } from "../lib/etiquetas";
import { fechaHora } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const TODOS = "todos";
const CONTROLES = Object.keys(TEXTO_CONTROL) as ControlCalidad[];
const FECHA_ISO = /^\d{4}-\d{2}-\d{2}$/;

type Hallazgo = NonNullable<ReturnType<typeof useHallazgos>["data"]>["items"][number];

const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

/** Valores medidos y umbral del hallazgo, tal como los entrega la API (solo escalares). */
function textoDetalle(detalle: Hallazgo["detalle"]): string {
  const partes = Object.entries(detalle)
    .filter(([, v]) => typeof v === "string" || typeof v === "number" || typeof v === "boolean")
    .map(([k, v]) => `${k}: ${String(v)}`);
  return partes.length > 0 ? partes.join(" · ") : "—";
}

/** Hallazgos de calidad IMILE (D-01.4): solo lectura; la revisión llega en la fase 3.5 (D-02). */
export default function Hallazgos() {
  const enLinea = useEnLinea();
  const [params, setParams] = useSearchParams();
  const { cuentaId } = useCuenta();
  // Un valor desconocido de la URL no llega a la API.
  const control = CONTROLES.find((c) => c === params.get("control"));
  const dia = FECHA_ISO.test(params.get("dia") ?? "") ? (params.get("dia") ?? undefined) : undefined;
  const da = params.get("da")?.trim() || undefined;
  const posicion = Math.max(0, Number.parseInt(params.get("posicion") ?? "0", 10) || 0);
  const consulta = useHallazgos(cuentaId, { control, dia, da, posicion });
  const d = consulta.data;
  const [borrador, setBorrador] = useState({ dia: dia ?? "", da: da ?? "" });
  const hayFiltros = control !== undefined || dia !== undefined || da !== undefined;
  const cuentaUrl = params.get("cuenta");

  function poner(cambios: Record<string, string | null>) {
    const siguiente = new URLSearchParams(params);
    for (const [clave, valor] of Object.entries(cambios)) {
      if (valor === null || valor === "") siguiente.delete(clave);
      else siguiente.set(clave, valor);
    }
    setParams(siguiente, { replace: true });
  }
  function filtrar(e: FormEvent) {
    e.preventDefault();
    poner({ dia: borrador.dia, da: borrador.da.trim(), posicion: null });
  }
  function limpiar() {
    setBorrador({ dia: "", da: "" });
    poner({ control: null, dia: null, da: null, posicion: null });
  }

  const columnas: ColumnaTabla<Hallazgo>[] = [
    { clave: "dia", titulo: "Día", celda: (h) => h.dia },
    { clave: "control", titulo: "Control", celda: (h) => textoControl(h.control) },
    {
      clave: "guia",
      titulo: "Guía IMILE",
      celda: (h) =>
        h.guia ? (
          <Link to={`/consola/envios/${h.envio_id}${cuentaUrl ? `?cuenta=${cuentaUrl}` : ""}`} className={ENLACE}>
            {h.guia}
          </Link>
        ) : (
          "—"
        ),
    },
    { clave: "da", titulo: "DA", celda: (h) => h.da_normalizado ?? "—" },
    { clave: "detalle", titulo: "Detalle", celda: (h) => textoDetalle(h.detalle) },
  ];

  function contenido() {
    if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (consulta.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar los hallazgos. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void consulta.refetch()}
        />
      );
    }
    if (!d) return <EstadoLista estado="cargando" forma="tabla" />;
    return (
      <div className="flex flex-col gap-4">
        {d.calculado_hasta ? (
          <Aviso tipo="info">Calculado hasta: {fechaHora(d.calculado_hasta)} (hora de Bogotá)</Aviso>
        ) : (
          <Aviso tipo="alerta">Aún no se han calculado los controles de esta cuenta.</Aviso>
        )}
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          {CONTROLES.map((c) => (
            <div key={c} data-testid={`conteo-${c}`} className="contents">
              <TarjetaIndicador
                etiqueta={textoControl(c)}
                cifra={String(d.conteos_por_control[c] ?? 0)}
                detalle={control === c ? "Filtro activo" : undefined}
                alActivar={() => poner({ control: c, posicion: null })}
              />
            </div>
          ))}
        </div>
        {d.items.length === 0 ? (
          <EstadoLista
            estado="vacio"
            titulo="No hay hallazgos para estos filtros"
            instruccion="Cambia el control, el día o el DA, o limpia los filtros."
          />
        ) : (
          <>
            <Tabla etiqueta="Hallazgos de calidad" columnas={columnas} filas={d.items} claveFila={(h) => String(h.id)} />
            <Paginador
              total={d.total}
              posicion={d.posicion}
              limite={d.limite || LIMITE_PAGINA}
              alCambiar={(p) => poner({ posicion: String(p) })}
            />
          </>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Hallazgos de calidad IMILE</h1>
      <p className="text-sm text-muted">La revisión de hallazgos llega en una fase posterior.</p>
      <form onSubmit={filtrar} className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-72">
          <Selector
            etiqueta="Control"
            valor={control ?? TODOS}
            alCambiar={(v) => poner({ control: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todos" }, ...CONTROLES.map((c) => ({ valor: c, texto: textoControl(c) }))]}
          />
        </div>
        <div className="md:w-48">
          <Campo
            etiqueta="Día"
            type="date"
            value={borrador.dia}
            onChange={(e) => setBorrador({ ...borrador, dia: e.target.value })}
          />
        </div>
        <div className="md:w-60">
          <Campo etiqueta="DA" value={borrador.da} onChange={(e) => setBorrador({ ...borrador, da: e.target.value })} />
        </div>
        <Boton type="submit">Filtrar</Boton>
        <Boton type="button" variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </form>
      {contenido()}
    </div>
  );
}
