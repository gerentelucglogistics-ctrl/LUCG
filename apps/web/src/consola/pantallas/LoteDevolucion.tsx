import { Aviso, Boton, Campo, Dialogo, EstadoLista } from "@lucg/ui";
import { useEffect, useRef, useState, type ReactNode, type RefObject } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { EstadoConsulta, LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useAccionesDevolucion, useLoteDevolucion, useReferenciaLote } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { ENLACE } from "../lib/textos";
import { TEXTOS_CERRADO, TEXTOS_LOTE, TEXTOS_RECIBO, textoErrorDevolucion } from "../lib/textosDevolucion";
import { useParamsUrl } from "../lib/useParamsUrl";
import { EstadoLoteInsignia } from "./Devoluciones";
import { LoteAbierto, type FichaLote } from "./LoteAbierto";
import { AccionesLoteCerrado, LoteCerrado } from "./LoteCerrado";
import type { ReciboConfirmado } from "./ReciboDevolucion";

// Página de un lote de devolución (4.1; UI-SPEC, superficies 3 y 4): encabezado común y la vista según el estado que
// manda la API. Aquí no se decide nada del lote (regla 5).

const T = TEXTOS_LOTE;

export default function LoteDevolucion() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const recibido = useReciboConfirmado();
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
    cuerpo = <Lote key={consulta.data.id} lote={consulta.data} recibido={recibido} />;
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

/** Lo que trae la navegación desde «Confirmar recibo». Se borra del historial para que no reaparezca al recargar. */
function useReciboConfirmado(): ReciboConfirmado | undefined {
  const { pathname, search, state } = useLocation();
  const navigate = useNavigate();
  const [recibido] = useState(() => (state as { reciboConfirmado?: ReciboConfirmado } | null)?.reciboConfirmado);
  useEffect(() => {
    if (recibido) navigate({ pathname, search }, { replace: true, state: null });
    // Solo al llegar: la ruta no cambia.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return recibido;
}

function textoYaNoAbierto(estado: FichaLote["estado"]): string {
  if (estado === "ABIERTO") return T.yaNoAbierto;
  return estado === "ANULADO" ? T.anuladoPorOtro : T.cerradoPorOtro;
}

function Lote({ lote, recibido }: { lote: FichaLote; recibido: ReciboConfirmado | undefined }) {
  const { permitidas } = useAccionesDevolucion();
  const campo = useRef<HTMLInputElement>(null);
  const [editando, setEditando] = useState(false);
  // La ficha puede tardar en reflejar el cierre: lo que ya respondió la API manda.
  const [cerradoPorOtro, setCerradoPorOtro] = useState(false);
  const [cerradoAqui, setCerradoAqui] = useState<number | null>(null);
  const abierto = lote.estado === "ABIERTO" && !cerradoPorOtro && cerradoAqui === null;

  // Con la ficha aún en ABIERTO (cierre recién respondido) la vista cerrada espera al refresco.
  const cerrado = lote.estado !== "ABIERTO" && lote.estado !== "ANULADO";

  // Los huecos son fijos: al pasar de abierto a cerrado no se desmontan el encabezado ni los avisos.
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <Encabezado lote={lote} campo={campo} editando={editando} alEditar={setEditando} />
        {cerrado ? <AccionesLoteCerrado lote={lote} /> : null}
      </div>
      {cerradoPorOtro ? <Aviso tipo="alerta">{textoYaNoAbierto(lote.estado)}</Aviso> : null}
      {recibido ? <Aviso tipo="ok">{TEXTOS_RECIBO.exito(recibido.recibidos, recibido.total)}</Aviso> : null}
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
      {cerrado ? <LoteCerrado lote={lote} /> : null}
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
    <div className="flex min-w-0 flex-col gap-1">
      <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo(lote.numero)}</h1>
      <div className="flex flex-wrap items-center gap-3 text-sm text-ink">
        <EstadoLoteInsignia estado={lote.estado} />
        <span>{lote.cuenta}</span>
        {lote.referencia_aliado ? (
          <span className="min-w-0 break-words">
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
