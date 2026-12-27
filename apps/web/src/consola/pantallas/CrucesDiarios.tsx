import { Aviso, Boton, InsigniaMarca, Selector, type ColumnaTabla } from "@lucg/ui";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { EstadoConsulta, ListaPaginada, SinPermiso } from "../lib/componentes";
import { useAvanceCruce, useDiasCruce } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaCorta, fechaHoraCorta } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import {
  efectoDia,
  FILTRO_RESULTADO,
  resultadoCruce,
  TEXTOS_AVANCE,
  TEXTOS_CRUCE as T,
  type ResultadoCruce,
} from "../lib/textosCruce";
import { useCuenta } from "../lib/useCuenta";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";
import { CajaAvance, type AccionAvance } from "./AvanceDias";
import { DialogoInicioCruce } from "./DialogosCruce";

// Solo presentación (regla 5): el resultado, las cifras y el avance los da la API.

export function ResultadoCruceInsignia({
  resultado,
  diferencias,
  faltaReconteo,
}: {
  resultado: ResultadoCruce;
  diferencias: number | null;
  faltaReconteo?: boolean;
}) {
  const { texto, punto } = resultadoCruce(resultado, diferencias, faltaReconteo);
  return (
    <span className="inline-flex items-center gap-2 text-sm font-bold text-ink">
      <span className={`size-2.5 shrink-0 rounded-full ${punto}`} aria-hidden="true" />
      {texto}
    </span>
  );
}

type Dia = NonNullable<ReturnType<typeof useDiasCruce>["data"]>["items"][number];

const RESULTADOS = Object.keys(FILTRO_RESULTADO) as ResultadoCruce[];

/** En espera aún no se comparó y la API no manda cifras: un cero diría que sí. */
const cifra = (valor: number | null) => valor ?? "—";

const C = T.columnas;
const columnas: ColumnaTabla<Dia>[] = [
  { clave: "dia", titulo: C.dia, celda: (d) => fechaCorta(d.dia) },
  {
    clave: "resultado",
    titulo: C.resultado,
    celda: (d) => (
      <span className="flex flex-col items-start gap-1">
        <ResultadoCruceInsignia resultado={d.resultado} diferencias={d.diferencias} faltaReconteo={d.falta_reconteo} />
        {d.cambio_despues ? <InsigniaMarca texto={T.cambioDespues} /> : null}
      </span>
    ),
  },
  { clave: "efecto", titulo: C.efecto, celda: (d) => efectoDia(d.efecto, d.numero) },
  { clave: "diferencias", titulo: C.diferencias, numerica: true, celda: (d) => cifra(d.diferencias) },
  { clave: "sin_causa", titulo: C.sinCausa, numerica: true, celda: (d) => cifra(d.sin_causa) },
  { clave: "sin_hoja", titulo: C.sinHoja, numerica: true, celda: (d) => cifra(d.entregas_sin_hoja) },
  { clave: "medido", titulo: C.medido, celda: (d) => fechaHoraCorta(d.medido_en) },
];

const CAJA = "rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta";
const TITULO_SECCION = "font-display text-xl font-bold text-navy-900";

/** El avance de los diez días y cada día medido de la cuenta, el más reciente primero (D-09). */
export default function CrucesDiarios() {
  const { cuentaId } = useCuenta();
  // Al cambiar de cuenta se monta de nuevo: no hereda el aviso ni el diálogo de la anterior.
  return <Contenido key={cuentaId ?? ""} cuentaId={cuentaId} />;
}

function Contenido({ cuentaId }: { cuentaId: string | undefined }) {
  const navegar = useNavigate();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  // Un código desconocido de la URL no llega a la API.
  const resultado = RESULTADOS.find((r) => r === params.get("resultado"));
  const avance = useAvanceCruce(cuentaId);
  const dias = useDiasCruce(cuentaId, posicion, resultado);
  useNoQuedarEnPaginaVacia(dias.data, posicion, (p) => poner({ posicion: p === 0 ? null : String(p) }));

  const [inicio, setInicio] = useState<{ accion: AccionAvance; inicio: string | null } | null>(null);
  const [aviso, setAviso] = useState<{ tipo: "ok" | "alerta"; texto: string } | null>(null);
  const cajaAviso = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (aviso?.tipo !== "ok") return;
    // Radix devuelve el foco al botón en una tarea posterior al cierre del diálogo: este va después.
    const espera = setTimeout(() => cajaAviso.current?.focus(), 0);
    return () => clearTimeout(espera);
  }, [aviso]);

  const limpiar = () => poner({ resultado: null, posicion: null });
  const botonLimpiar = (
    <Boton variante="secundario" onClick={limpiar} disabled={!resultado}>
      {T.limpiar}
    </Boton>
  );
  const sinPermiso = [avance, dias].some((c) => c.isError && c.error instanceof ErrorApi && c.error.status === 403);

  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      {sinPermiso ? (
        <SinPermiso />
      ) : (
        <>
          {aviso ? (
            <div ref={cajaAviso} tabIndex={-1}>
              <Aviso tipo={aviso.tipo}>{aviso.texto}</Aviso>
            </div>
          ) : null}
          <section aria-labelledby="titulo-avance" className={`flex flex-col gap-3 ${CAJA}`}>
            <h2 id="titulo-avance" className={TITULO_SECCION}>
              {TEXTOS_AVANCE.titulo}
            </h2>
            <EstadoConsulta consulta={avance} queCargar={TEXTOS_AVANCE.queCargar} forma="tarjetas">
              {(d) => (
                <CajaAvance
                  avance={d}
                  conCuenta={conCuenta}
                  alPedirInicio={(accion) => {
                    setAviso(null);
                    setInicio({ accion, inicio: d.inicio });
                  }}
                />
              )}
            </EstadoConsulta>
          </section>
          <section aria-labelledby="titulo-dias" className="flex flex-col gap-4">
            <h2 id="titulo-dias" className={TITULO_SECCION}>
              {T.diasTitulo}
            </h2>
            <div className="flex flex-col gap-3 md:flex-row md:items-end">
              <div className="md:w-60">
                <Selector
                  etiqueta={T.filtroResultado}
                  valor={resultado ?? TODOS}
                  alCambiar={(v) => poner({ resultado: v === TODOS ? null : v, posicion: null })}
                  opciones={[
                    { valor: TODOS, texto: T.todos },
                    ...RESULTADOS.map((r) => ({ valor: r, texto: FILTRO_RESULTADO[r] })),
                  ]}
                />
              </div>
              {botonLimpiar}
            </div>
            <ListaPaginada
              consulta={dias}
              etiqueta={T.etiquetaTabla}
              queCargar={T.queCargar}
              columnas={columnas}
              claveFila={(d) => d.dia}
              alActivarFila={(d) => navegar(`/consola/imile/cruce/${d.dia}${conCuenta}`)}
              alPaginar={(p) => poner({ posicion: String(p) })}
              // Siete columnas: si no caben, se desplaza la tabla y no la página.
              desplazable
              sinPaginadorSiCabe
              vacio={
                resultado
                  ? { titulo: T.vacioFiltroTitulo, instruccion: T.vacioFiltroInstruccion, accion: botonLimpiar }
                  : {
                      titulo: T.vacioTitulo,
                      instruccion: T.vacioInstruccion,
                      accion: (
                        <Link
                          to={`/consola/imile/carga${conCuenta}`}
                          className={`${ENLACE} inline-flex min-h-tactil items-center`}
                        >
                          {T.cargar}
                        </Link>
                      ),
                    }
              }
            />
          </section>
        </>
      )}
      {inicio && cuentaId ? (
        <DialogoInicioCruce
          cuenta={cuentaId}
          accion={inicio.accion}
          inicio={inicio.inicio}
          alCerrar={(texto) => {
            setInicio(null);
            if (texto) setAviso({ tipo: "alerta", texto });
          }}
          alHecho={(texto) => {
            setInicio(null);
            setAviso({ tipo: "ok", texto });
          }}
        />
      ) : null}
    </div>
  );
}
