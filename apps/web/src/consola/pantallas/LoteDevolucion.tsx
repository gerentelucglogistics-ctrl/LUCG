import { Aviso, Boton, Campo, Dialogo, EstadoLista } from "@lucg/ui";
import { useRef, useState, type ReactNode, type RefObject } from "react";
import { Link, useParams } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { EstadoConsulta, LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useAccionesDevolucion, useLoteDevolucion, useReferenciaLote } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaHora } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { TEXTOS_CERRADO, TEXTOS_LOTE, textoErrorDevolucion } from "../lib/textosDevolucion";
import { useParamsUrl } from "../lib/useParamsUrl";
import { EstadoLoteInsignia } from "./Devoluciones";
import { LoteAbierto, type FichaLote } from "./LoteAbierto";

// Página de un lote de devolución (4.1; UI-SPEC, superficies 3 y 4): encabezado común y la vista según el estado que
// manda la API. Aquí no se decide nada del lote (regla 5).

const T = TEXTOS_LOTE;

export default function LoteDevolucion() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = useLoteDevolucion(id);
  const api = consulta.error instanceof ErrorApi ? consulta.error : undefined;
  const lotes = `/consola/bodega/devoluciones?tab=lotes${conCuenta.replace("?", "&")}`;

  let cuerpo: ReactNode;
  if (api?.message === "LOTE_NO_ENCONTRADO") {
    cuerpo = (
      <EstadoLista
        estado="vacio"
        titulo={T.noEncontrado}
        accion={
          <Link to={lotes} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
            {T.irALotes}
          </Link>
        }
      />
    );
  } else if (api?.message === "INTEGRIDAD_LOTE") {
    cuerpo = <Aviso tipo="error">{textoErrorDevolucion(api, "")}</Aviso>;
  } else if (consulta.data) {
    // Con datos en pantalla, un refresco fallido no desmonta la lectura: las que no pasaron siguen con «Reintentar».
    cuerpo = <Lote key={consulta.data.id} lote={consulta.data} />;
  } else {
    cuerpo = (
      <EstadoConsulta consulta={consulta} queCargar={T.queCargar.lote} forma="tarjetas">
        {() => null}
      </EstadoConsulta>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/bodega/devoluciones${conCuenta}`} className={ENLACE}>
        {T.volver}
      </Link>
      {cuerpo}
    </div>
  );
}

function Lote({ lote }: { lote: FichaLote }) {
  const { permitidas } = useAccionesDevolucion();
  const campo = useRef<HTMLInputElement>(null);
  const [editando, setEditando] = useState(false);
  // La ficha puede tardar en reflejar el cierre: lo que ya respondió la API manda.
  const [cerradoPorOtro, setCerradoPorOtro] = useState(false);
  const [cerradoAqui, setCerradoAqui] = useState<number | null>(null);
  const abierto = lote.estado === "ABIERTO" && !cerradoPorOtro && cerradoAqui === null;

  return (
    <div className="flex flex-col gap-4">
      <Encabezado lote={lote} campo={campo} editando={editando} alEditar={setEditando} />
      {cerradoPorOtro ? <Aviso tipo="alerta">{T.cerradoPorOtro}</Aviso> : null}
      {cerradoAqui !== null ? <Aviso tipo="ok">{T.cerrado(lote.acta?.numero ?? cerradoAqui)}</Aviso> : null}
      {abierto ? (
        <LoteAbierto
          lote={lote}
          acciones={permitidas(lote.acciones_permitidas)}
          campo={campo}
          pausado={editando}
          alCerrarsePorOtro={() => setCerradoPorOtro(true)}
          alCerrar={setCerradoAqui}
        />
      ) : null}
      {lote.estado === "ANULADO" && lote.anulado_en ? (
        <Aviso tipo="alerta">{TEXTOS_CERRADO.anulado(lote.anulado_en, lote.motivo_anulacion ?? "")}</Aviso>
      ) : null}
      {lote.acta ? <DatosActa acta={lote.acta} /> : null}
    </div>
  );
}

function Encabezado({
  lote,
  campo,
  editando,
  alEditar,
}: {
  lote: FichaLote;
  /** El campo de lectura del lote abierto: ahí vuelve el foco al cerrar el diálogo. */
  campo: RefObject<HTMLInputElement | null>;
  editando: boolean;
  alEditar: (editando: boolean) => void;
}) {
  const { permitidas } = useAccionesDevolucion();
  const puedeEditar = permitidas(lote.acciones_permitidas).includes("EDITAR_REFERENCIA");

  return (
    <div className="flex flex-col gap-1">
      <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo(lote.numero)}</h1>
      <div className="flex flex-wrap items-center gap-3 text-sm text-ink">
        <EstadoLoteInsignia estado={lote.estado} />
        <span>{lote.cuenta}</span>
        {lote.referencia_aliado ? (
          <span>
            {T.referencia}: {lote.referencia_aliado}
          </span>
        ) : null}
        {puedeEditar ? (
          <Boton
            variante="fantasma"
            onClick={() => {
              // El diálogo devuelve el foco a lo que lo tenía al abrirse.
              campo.current?.focus();
              alEditar(true);
            }}
          >
            {lote.referencia_aliado ? T.editarReferencia : T.agregarReferencia}
          </Boton>
        ) : null}
      </div>
      {editando ? <DialogoReferencia lote={lote} alCerrar={() => alEditar(false)} /> : null}
    </div>
  );
}

function DialogoReferencia({ lote, alCerrar }: { lote: FichaLote; alCerrar: () => void }) {
  const intencion = useIntencion();
  const guardar = useReferenciaLote(lote.id);
  const [texto, setTexto] = useState(lote.referencia_aliado ?? "");

  function enviar() {
    const datos = { referencia_aliado: texto.trim() || null };
    guardar.mutate({ ...datos, clave: intencion(datos).clave }, { onSuccess: alCerrar });
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(abierto) => (abierto ? undefined : alCerrar())}
      titulo={lote.referencia_aliado ? T.editarReferencia : T.agregarReferencia}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={enviar}
          habilitado
          ocupado={guardar.isPending}
          textoGuardar={T.guardar}
          textoVolver={T.volverDialogo}
        />
      }
    >
      <Campo etiqueta={T.referencia} maxLength={100} value={texto} onChange={(e) => setTexto(e.target.value)} />
      <LineaSinConexion />
      {guardar.isError ? <Aviso tipo="error">{textoErrorDevolucion(guardar.error, T.falloReferencia)}</Aviso> : null}
    </Dialogo>
  );
}

/** Lo que la ficha ya trae del acta; el resto de la vista cerrada (salida, recibos, bultos) va aparte. */
function DatosActa({ acta }: { acta: NonNullable<FichaLote["acta"]> }) {
  const datos: [string, ReactNode][] = [
    [TEXTOS_CERRADO.cerradaEl, fechaHora(acta.cerrada_en)],
    [TEXTOS_CERRADO.cerradaPor, acta.cerrada_por_nombre ?? "—"],
    [TEXTOS_CERRADO.envios, acta.envios],
    [TEXTOS_CERRADO.bultos, acta.bultos],
  ];
  return (
    <section className="flex flex-col gap-3 rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta">
      <h2 className="font-display text-xl font-bold text-navy-900">{TEXTOS_CERRADO.acta(acta.numero)}</h2>
      <dl className="grid gap-4 sm:grid-cols-4">
        {datos.map(([termino, valor]) => (
          <div key={termino} className="flex flex-col gap-1">
            <dt className="text-sm text-muted">{termino}</dt>
            <dd className="text-base font-bold text-ink">{valor}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
