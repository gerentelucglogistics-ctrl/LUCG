import { Boton, Selector, type ColumnaTabla } from "@lucg/ui";
import { Link, useNavigate } from "react-router-dom";
import { ListaPaginada } from "../lib/componentes";
import { useActas, useCuentasRelacion, type EstadoActa } from "../lib/consultas";
import { fechaHora } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): el estado, el plazo y los totales del acta los da la API.

const TEXTO_ESTADO_ACTA: Record<EstadoActa, string> = {
  EMITIDA: "Emitida",
  ACEPTADA_TACITA: "Aceptada tácitamente",
  OBJETADA: "Objetada",
  RESUELTA: "Resuelta",
};

// Mapa estático para que Tailwind detecte las clases. Regla de lucg-ui: el texto va en ink, el color solo en el punto.
const PUNTO_ESTADO_ACTA: Record<EstadoActa, string> = {
  EMITIDA: "bg-estado-info",
  ACEPTADA_TACITA: "bg-estado-ok",
  OBJETADA: "bg-estado-alerta",
  RESUELTA: "bg-estado-ok",
};

const ESTADOS = Object.keys(TEXTO_ESTADO_ACTA) as EstadoActa[];

function textoTipoActa(tipo: string): string {
  return tipo === "COMPLEMENTARIA" ? "Complementaria" : "Principal";
}

/** «Principal» o «Complementaria» (la API decide cuál es cada acta). */
export function TipoActa({ tipo }: { tipo: string }) {
  return <>{textoTipoActa(tipo)}</>;
}

/** Estado del acta con su punto de color; el nombre siempre en texto (nunca solo color). */
export function EstadoActaInsignia({ estado }: { estado: EstadoActa }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm font-bold text-ink">
      <span className={`size-2.5 shrink-0 rounded-full ${PUNTO_ESTADO_ACTA[estado]}`} aria-hidden="true" />
      {TEXTO_ESTADO_ACTA[estado]}
    </span>
  );
}

/** Plazo de aceptación tácita tal como lo dio la API; sin notificación enviada aún no corre. */
function textoVence(venceEn: string | null): string {
  return venceEn ? fechaHora(venceEn) : "Sin notificar";
}

type Acta = NonNullable<ReturnType<typeof useActas>["data"]>["items"][number];

/** Actas de recepción (D-11): filtros por cuenta, relación y estado en la URL, paginadas por la API. */
export function ListaActas() {
  const navegar = useNavigate();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const cuentas = useCuentasRelacion();
  const nombreCuenta = (id: string) => cuentas.data?.find((c) => c.id === id)?.nombre ?? "Cuenta";
  // `cuenta_id` y no `cuenta`: `?cuenta=` es la cuenta aliada de trabajo del marco.
  const cuentaId = params.get("cuenta_id") ?? undefined;
  const relacionId = params.get("relacion_id") ?? undefined;
  // Un estado desconocido de la URL no llega a la API.
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useActas({ cuenta_id: cuentaId, relacion_id: relacionId, estado, posicion });
  const hayFiltros = cuentaId !== undefined || relacionId !== undefined || estado !== undefined;
  const limpiar = () => poner({ cuenta_id: null, relacion_id: null, estado: null, posicion: null });

  const columnas: ColumnaTabla<Acta>[] = [
    { clave: "numero", titulo: "Número", numerica: true, celda: (a) => String(a.numero) },
    { clave: "cuenta", titulo: "Cuenta", celda: (a) => nombreCuenta(a.cuenta_id) },
    { clave: "tipo", titulo: "Tipo", celda: (a) => textoTipoActa(a.tipo) },
    { clave: "cerrada", titulo: "Cerrada en", celda: (a) => fechaHora(a.cerrada_en) },
    { clave: "estado", titulo: "Estado", celda: (a) => <EstadoActaInsignia estado={a.estado} /> },
    { clave: "vence", titulo: "Vence en", celda: (a) => textoVence(a.vence_en) },
  ];

  return (
    <div className="flex flex-col gap-4">
      <h1 className="font-display text-2xl font-bold text-navy-900">Actas de recepción</h1>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta="Cuenta"
            valor={cuentaId ?? TODOS}
            alCambiar={(v) => poner({ cuenta_id: v === TODOS ? null : v, posicion: null })}
            opciones={[
              { valor: TODOS, texto: "Todas" },
              ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta="Estado"
            valor={estado ?? TODOS}
            alCambiar={(v) => poner({ estado: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todos" }, ...ESTADOS.map((e) => ({ valor: e, texto: TEXTO_ESTADO_ACTA[e] }))]}
          />
        </div>
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </div>
      {relacionId ? (
        <div className="flex flex-wrap items-center gap-3 text-sm text-ink">
          <span>Solo las actas de una relación.</span>
          <Link to={`/consola/relaciones/${relacionId}${conCuenta}`} className={ENLACE}>
            Ver la relación
          </Link>
          <Boton variante="fantasma" onClick={() => poner({ relacion_id: null, posicion: null })}>
            Ver todas las actas
          </Boton>
        </div>
      ) : null}
      <ListaPaginada
        consulta={consulta}
        etiqueta="Actas de recepción"
        queCargar="las actas"
        columnas={columnas}
        claveFila={(a) => a.id}
        alActivarFila={(a) => navegar(`/consola/actas/${a.id}${conCuenta}`)}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={
          hayFiltros
            ? {
                titulo: "Ninguna acta coincide",
                instruccion: "Cambia la cuenta o el estado, o limpia los filtros.",
                accion: (
                  <Boton variante="secundario" onClick={limpiar}>
                    Limpiar filtros
                  </Boton>
                ),
              }
            : {
                titulo: "Aún no hay actas de recepción",
                instruccion: "Las actas se emiten al cerrar la recepción de una relación de llegada.",
              }
        }
      />
    </div>
  );
}
