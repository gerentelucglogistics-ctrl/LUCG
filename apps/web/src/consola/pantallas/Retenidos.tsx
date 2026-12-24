import { Aviso, Boton, InsigniaMarca, Selector, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import {
  LIMITE_PAGINA,
  useAccionesDevolucion,
  useCuentasFiltro,
  useMotivosBloqueo,
  useRetenidos,
  useYo,
} from "../lib/consultas";
import { fechaHora } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import { TEXTOS_DEVOLVER } from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoDesbloquear } from "./DialogosBodega";
import { BotonesDevolucion, DialogosDecisionDevolucion, type DecisionDevolucion } from "./DialogosDevolucion";

// Retenidos (D-17, D-18): solo presentación. Los días retenido, el orden (el más antiguo primero) y los filtros los
// resuelve la API (regla 5); la consola no calcula fechas.

type Retenido = NonNullable<ReturnType<typeof useRetenidos>["data"]>["renglones"][number];
type Liberar = { envioId: string; bultoId: string };

export default function Retenidos() {
  const enLinea = useEnLinea();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const permisos = useYo().data?.permisos ?? [];
  const puedeLiberar = permisos.includes("envios.desbloquear");
  const cuentas = useCuentasFiltro("retenidos");
  const motivos = useMotivosBloqueo({ todos: true });
  // `cuenta_id` y no `cuenta`: `?cuenta=` es la cuenta aliada de trabajo del marco.
  const cuentaId = params.get("cuenta_id") ?? undefined;
  // Un motivo desconocido de la URL no llega a la API.
  const motivo = motivos.data?.find((m) => m.codigo === params.get("motivo"))?.codigo;
  const consulta = useRetenidos({ cuenta_id: cuentaId, motivo, posicion });
  const [liberar, setLiberar] = useState<Liberar | null>(null);
  // «Devolver» es del envío aunque la fila sea un bulto: el alcance lo dice el diálogo (4.1, D-03, D-05).
  const devoluciones = useAccionesDevolucion();
  const [devolucion, setDevolucion] = useState<DecisionDevolucion | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const hayAcciones = puedeLiberar || devoluciones.puede("devoluciones.decidir");
  const decidirDevolucion = (d: DecisionDevolucion) => {
    setExito(null);
    setDevolucion(d);
  };
  const hayFiltros = cuentaId !== undefined || motivo !== undefined;
  const limpiar = () => poner({ cuenta_id: null, motivo: null, posicion: null });

  // La API pagina en `renglones`; la lista paginada espera `items` con la posición pedida.
  const d = consulta.data;
  const pagina = { ...consulta, data: d ? { items: d.renglones, total: d.total, posicion, limite: LIMITE_PAGINA } : undefined };

  const columnas: ColumnaTabla<Retenido>[] = [
    { clave: "dias", titulo: "Días retenido", numerica: true, celda: (r) => String(r.dias_retenido) },
    {
      clave: "guia",
      titulo: "Guía",
      celda: (r) => (
        <Link to={`/consola/envios/${r.envio_id}${conCuenta}`} className={ENLACE}>
          {r.guia_lucg}
        </Link>
      ),
    },
    { clave: "bulto", titulo: "Bulto", celda: (r) => r.codigo },
    { clave: "cuenta", titulo: "Cuenta", celda: (r) => r.cuenta },
    {
      clave: "motivo",
      titulo: "Motivo",
      celda: (r) => (
        <span className="flex flex-col items-start gap-1">
          {r.motivo_nombre ?? r.motivo ?? "—"}
          {r.por_devolver ? <InsigniaMarca texto={TEXTOS_DEVOLVER.marcaPorDevolver} /> : null}
        </span>
      ),
    },
    { clave: "quien", titulo: "Quién", celda: (r) => r.retenido_por ?? "—" },
    { clave: "desde", titulo: "Desde", celda: (r) => fechaHora(r.desde) },
    ...(hayAcciones
      ? [
          {
            clave: "acciones",
            titulo: "Acciones",
            celda: (r: Retenido) => (
              <div className="flex flex-wrap gap-2">
                {puedeLiberar ? (
                  <Boton
                    variante="secundario"
                    disabled={!enLinea}
                    aria-label={`Desbloquear ${r.codigo}`}
                    onClick={() => setLiberar({ envioId: r.envio_id, bultoId: r.bulto_id })}
                  >
                    Desbloquear
                  </Boton>
                ) : null}
                <BotonesDevolucion
                  envio={{ envio_id: r.envio_id, guia: r.guia_lucg }}
                  acciones={devoluciones.permitidas(r.acciones_devolucion)}
                  disabled={!enLinea}
                  alElegir={decidirDevolucion}
                />
              </div>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">Retenidos</h1>
        <p className="text-sm text-muted">Bultos retenidos en bodega, del que lleva más días al más reciente.</p>
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta="Cuenta"
            valor={cuentaId ?? TODOS}
            alCambiar={(v) => poner({ cuenta_id: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todas" }, ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta="Motivo"
            valor={motivo ?? TODOS}
            alCambiar={(v) => poner({ motivo: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todos" }, ...(motivos.data ?? []).map((m) => ({ valor: m.codigo, texto: m.nombre }))]}
          />
        </div>
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </div>
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      {hayAcciones ? <LineaSinConexion /> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <DialogosDecisionDevolucion decision={devolucion} alCerrar={() => setDevolucion(null)} alHecho={setExito} />
      <ListaPaginada
        consulta={pagina}
        etiqueta="Bultos retenidos"
        queCargar="los retenidos"
        columnas={columnas}
        claveFila={(r) => r.bulto_id}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={
          hayFiltros
            ? {
                titulo: "Ningún bulto retenido coincide",
                instruccion: "Cambia la cuenta o el motivo, o limpia los filtros.",
                accion: (
                  <Boton variante="secundario" onClick={limpiar}>
                    Limpiar filtros
                  </Boton>
                ),
              }
            : {
                titulo: "No hay bultos retenidos",
                instruccion: "Los bultos aparecen aquí cuando se retienen al clasificar, desde el envío o desde un conteo.",
              }
        }
      />
      <DialogoDesbloquear
        envioId={liberar?.envioId ?? ""}
        bultoId={liberar?.bultoId}
        abierto={liberar !== null}
        alCerrar={() => setLiberar(null)}
        alDesbloqueado={() => setLiberar(null)}
      />
    </div>
  );
}
