import { type ColumnaTabla } from "@lucg/ui";
import { Link } from "react-router-dom";
import { ListaPaginada } from "../lib/componentes";
import { useDiasCruce } from "../lib/consultas";
import { fechaCorta, fechaHoraCorta } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { resultadoCruce, TEXTOS_CRUCE as T, type ResultadoCruce } from "../lib/textosCruce";
import { useCuenta } from "../lib/useCuenta";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): el resultado y las cifras de cada día los da la API.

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

const C = T.columnas;
const columnas: ColumnaTabla<Dia>[] = [
  { clave: "dia", titulo: C.dia, celda: (d) => fechaCorta(d.dia) },
  {
    clave: "resultado",
    titulo: C.resultado,
    celda: (d) => (
      <ResultadoCruceInsignia resultado={d.resultado} diferencias={d.diferencias} faltaReconteo={d.falta_reconteo} />
    ),
  },
  {
    clave: "diferencias",
    titulo: C.diferencias,
    numerica: true,
    // En espera aún no se comparó: un cero diría que sí.
    celda: (d) => (d.resultado === "EN_ESPERA" ? "—" : String(d.diferencias)),
  },
  { clave: "medido", titulo: C.medido, celda: (d) => fechaHoraCorta(d.medido_en) },
];

/** Cada día medido de la cuenta de trabajo, el más reciente primero (D-09). */
export default function CrucesDiarios() {
  const { poner, posicion, conCuenta } = useParamsUrl();
  const { cuentaId } = useCuenta();
  const consulta = useDiasCruce(cuentaId, posicion);
  useNoQuedarEnPaginaVacia(consulta.data, posicion, (p) => poner({ posicion: p === 0 ? null : String(p) }));

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      <ListaPaginada
        consulta={consulta}
        etiqueta={T.etiquetaTabla}
        queCargar={T.queCargar}
        columnas={columnas}
        claveFila={(d) => d.dia}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={{
          titulo: T.vacioTitulo,
          instruccion: T.vacioInstruccion,
          accion: (
            <Link to={`/consola/imile/carga${conCuenta}`} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
              {T.cargar}
            </Link>
          ),
        }}
      />
    </div>
  );
}
