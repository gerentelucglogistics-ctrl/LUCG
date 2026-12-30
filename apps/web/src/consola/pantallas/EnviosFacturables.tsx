import { InsigniaMarca, Selector, type ColumnaTabla } from "@lucg/ui";
import { Link } from "react-router-dom";
import { ListaPaginada } from "../lib/componentes";
import { useEnviosFacturables } from "../lib/consultas";
import { fechaHora, kilos, pesos } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { TEXTOS_FACTURABLES as T } from "../lib/textosFacturables";
import { AVISO_PRECIO, TEXTOS_POR_RESOLVER } from "../lib/textosTarifas";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): el valor, el peso y el aviso de cada envío los da la API; en una lista confirmada, lo
// congelado.

type Envio = NonNullable<ReturnType<typeof useEnviosFacturables>["data"]>["items"][number];
type Aviso = NonNullable<Envio["aviso"]>;

const C = T.columnas;
const TODOS = "TODOS";
/** Referencias y municipios largos pasan a otra línea dentro de su celda. */
const largo = (texto: string) => <span className="inline-block min-w-24 wrap-anywhere">{texto}</span>;

function columnas(conCuenta: string): ColumnaTabla<Envio>[] {
  return [
    {
      clave: "guia",
      titulo: C.guia,
      celda: (f) => (
        <Link to={`/consola/envios/${f.envio_id}${conCuenta}`} className={`${ENLACE} tabular-nums`}>
          {f.guia_lucg}
        </Link>
      ),
    },
    { clave: "referencia", titulo: C.referencia, celda: (f) => largo(f.referencia ?? "—") },
    { clave: "concepto", titulo: C.concepto, celda: (f) => T.concepto[f.concepto] },
    { clave: "hecho", titulo: C.hechoEn, celda: (f) => fechaHora(f.hecho_en) },
    { clave: "municipio", titulo: C.municipio, celda: (f) => largo(T.municipio(f.municipio)) },
    { clave: "bultos", titulo: C.bultos, numerica: true, celda: (f) => String(f.bultos) },
    { clave: "peso", titulo: C.peso, numerica: true, celda: (f) => (f.peso_kg === null ? "—" : kilos(f.peso_kg)) },
    { clave: "valor", titulo: C.valor, numerica: true, celda: (f) => (f.valor === null ? "—" : pesos(f.valor)) },
    { clave: "aviso", titulo: C.aviso, celda: (f) => (f.aviso ? <InsigniaMarca texto={AVISO_PRECIO[f.aviso]} /> : "—") },
  ];
}

const esAviso = (valor: string | null): valor is Aviso => valor !== null && Object.hasOwn(AVISO_PRECIO, valor);

/**
 * «Envíos ({n})» de un mes con valores (D-15). Su página y su filtro van en la URL con claves propias: «Por revisar» ya
 * usa `posicion`. Sin envíos y sin filtro, la sección no sale.
 */
export default function EnviosFacturables({ cuentaId, periodo }: { cuentaId: string; periodo: string }) {
  const { params, poner, conCuenta } = useParamsUrl();
  const pedido = params.get("aviso_envios");
  const aviso = esAviso(pedido) ? pedido : undefined;
  const posicion = Math.max(0, Number.parseInt(params.get("pagina_envios") ?? "0", 10) || 0);
  const consulta = useEnviosFacturables(cuentaId, periodo, { aviso, posicion });
  const irA = (p: number) => poner({ pagina_envios: String(p) });
  useNoQuedarEnPaginaVacia(consulta.data, posicion, irA);

  const total = consulta.data?.total;
  if (!aviso && total === 0) return null;
  return (
    <section className="flex flex-col gap-3">
      <h2 className="font-display text-xl font-bold text-navy-900">
        {total === undefined ? T.envios : T.enviosTitulo(total)}
      </h2>
      <div className="md:w-60">
        <Selector
          etiqueta={C.aviso}
          valor={aviso ?? TODOS}
          alCambiar={(v) => poner({ aviso_envios: v === TODOS ? null : v, pagina_envios: null })}
          opciones={[
            { valor: TODOS, texto: TEXTOS_POR_RESOLVER.todosLosAvisos },
            ...Object.entries(AVISO_PRECIO).map(([valor, texto]) => ({ valor, texto })),
          ]}
        />
      </div>
      <ListaPaginada
        consulta={consulta}
        etiqueta={T.envios}
        queCargar={T.queCargarEnvios}
        columnas={columnas(conCuenta)}
        claveFila={(f) => f.envio_id}
        alPaginar={irA}
        desplazable
        anchoMinimo="min-w-[72rem]"
        vacio={{
          titulo: TEXTOS_POR_RESOLVER.vacioFiltrosTitulo,
          instruccion: TEXTOS_POR_RESOLVER.vacioFiltrosInstruccion,
        }}
      />
    </section>
  );
}
