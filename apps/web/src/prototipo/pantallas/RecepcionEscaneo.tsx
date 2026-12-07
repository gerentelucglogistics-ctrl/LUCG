import { Aviso, Boton, Campo, EstadoLista, useEstadoDemo, type TipoAviso } from "@lucg/ui";
import { CircleAlert, CircleCheck, TriangleAlert, X } from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { RELACION_LLEGADA, RESULTADOS_ESCANEO, type ResultadoEscaneo } from "../datos/recepcion";

// T-00.3-57: el texto del lector solo se compara con los datos falsos y se renderiza como texto.
const LONGITUD_MAXIMA = 50;

/** Quita `?demo=` de la URL (el «Reintentar» de los estados) y avisa a `useEstadoDemo`. */
function quitarDemo(
  params: URLSearchParams,
  poner: (siguiente: URLSearchParams, opciones: { replace: boolean }) => void,
): void {
  const siguiente = new URLSearchParams(params);
  siguiente.delete("demo");
  poner(siguiente, { replace: true });
  window.dispatchEvent(new PopStateEvent("popstate"));
}

type ResultadoMostrado = ResultadoEscaneo | "ya-en-lote";
type Elemento = { guia: string; resultado: ResultadoEscaneo };
type Quitado = { elemento: Elemento; indice: number };
type Ultimo = { guia: string; resultado: ResultadoMostrado };

const TEXTO: Record<ResultadoMostrado, string> = {
  coincide: "Coincide con la relación de llegada",
  "no-en-relacion": "No está en la relación de llegada",
  "ya-en-lote": "Ya está en este lote",
  "no-reconocida": "Guía no reconocida",
};

const TIPO: Record<ResultadoMostrado, TipoAviso> = {
  coincide: "ok",
  "no-en-relacion": "alerta",
  "ya-en-lote": "alerta",
  "no-reconocida": "error",
};

function IconoResultado({ resultado }: { resultado: ResultadoMostrado }) {
  const clase = "size-5 shrink-0";
  if (resultado === "coincide") return <CircleCheck className={`${clase} text-estado-ok`} aria-hidden="true" />;
  if (resultado === "no-reconocida") return <CircleAlert className={`${clase} text-estado-error`} aria-hidden="true" />;
  return <TriangleAlert className={`${clase} text-estado-alerta`} aria-hidden="true" />;
}

export default function RecepcionEscaneo() {
  const [params, setParams] = useSearchParams();
  const demo = useEstadoDemo();
  const [texto, setTexto] = useState("");
  const [lote, setLote] = useState<Elemento[]>([]);
  const [ultimo, setUltimo] = useState<Ultimo | null>(null);
  const [quitado, setQuitado] = useState<Quitado | null>(null);
  const [confirmados, setConfirmados] = useState<number | null>(null);
  const campo = useRef<HTMLInputElement>(null);
  const temporizador = useRef<ReturnType<typeof setTimeout> | null>(null);
  const sinConexion = demo === "sin-conexion";

  useEffect(() => {
    campo.current?.focus();
  }, [demo]);

  useEffect(
    () => () => {
      if (temporizador.current) clearTimeout(temporizador.current);
    },
    [],
  );

  function agregar() {
    const guia = texto.trim().slice(0, LONGITUD_MAXIMA);
    if (!guia) return;
    setTexto("");
    setConfirmados(null);
    if (lote.some((e) => e.guia === guia)) {
      setUltimo({ guia, resultado: "ya-en-lote" });
      return;
    }
    const resultado = RESULTADOS_ESCANEO[guia] ?? "no-reconocida";
    setUltimo({ guia, resultado });
    // Una guía no reconocida solo se avisa; no entra al lote.
    if (resultado !== "no-reconocida") setLote((l) => [{ guia, resultado }, ...l]);
  }

  function alTeclear(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      agregar();
    }
  }

  function quitar(elemento: Elemento) {
    const indice = lote.findIndex((e) => e.guia === elemento.guia);
    setLote((l) => l.filter((e) => e.guia !== elemento.guia));
    setQuitado({ elemento, indice });
    if (temporizador.current) clearTimeout(temporizador.current);
    temporizador.current = setTimeout(() => setQuitado(null), 5000);
  }

  function deshacer() {
    if (!quitado) return;
    const { elemento, indice } = quitado;
    setLote((l) => [...l.slice(0, indice), elemento, ...l.slice(indice)]);
    setQuitado(null);
    if (temporizador.current) clearTimeout(temporizador.current);
  }

  function confirmar() {
    setConfirmados(lote.length);
    setLote([]);
    setUltimo(null);
    setQuitado(null);
  }

  const coinciden = lote.filter((e) => e.resultado === "coincide").length;
  const total = RELACION_LLEGADA.length;
  const efectivo = demo === "vacio" ? [] : lote;

  function lista() {
    if (demo === "cargando") return <EstadoLista estado="cargando" forma="tabla" />;
    if (demo === "error") {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar la relación de llegada. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      );
    }
    if (efectivo.length === 0) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Aún no has escaneado envíos"
          instruccion="Escanea la primera guía con el lector o escríbela y presiona Enter."
        />
      );
    }
    return (
      <ul aria-label="Lote de recepción" className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
        {efectivo.map((e) => (
          <li key={e.guia} className="flex min-h-tactil items-center gap-3 px-4 py-2">
            <span className="min-w-0 flex-1 text-base font-bold text-ink">{e.guia}</span>
            <span className="flex items-center gap-2 text-sm text-ink">
              <IconoResultado resultado={e.resultado} />
              {TEXTO[e.resultado]}
            </span>
            <Boton variante="fantasma" tamano="icono-consola" aria-label="Quitar del lote" onClick={() => quitar(e)}>
              <X className="size-5" aria-hidden="true" />
            </Boton>
          </li>
        ))}
      </ul>
    );
  }

  const mostrarLote = demo !== "cargando" && demo !== "error";
  const cantidad = demo === "vacio" ? 0 : lote.length;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Recepción por escaneo</h1>
        <Boton disabled={cantidad === 0 || sinConexion} onClick={confirmar}>
          {`Confirmar recepción de ${cantidad} envíos`}
        </Boton>
      </div>
      {sinConexion ? (
        <p className="text-sm text-ink">Confirmar la recepción no está disponible sin conexión. Los escaneos se conservan.</p>
      ) : null}
      {confirmados !== null ? (
        <Aviso tipo="ok">{`Recepción confirmada: ${confirmados} envíos recibidos en bodega.`}</Aviso>
      ) : null}

      <Campo
        ref={campo}
        etiqueta="Escanea la guía o escríbela"
        value={texto}
        maxLength={LONGITUD_MAXIMA}
        autoComplete="off"
        className="h-14 text-xl"
        onChange={(e) => setTexto(e.target.value)}
        onKeyDown={alTeclear}
      />

      {ultimo ? (
        <Aviso tipo={TIPO[ultimo.resultado]}>
          <span className="font-bold">{ultimo.guia}</span>: {TEXTO[ultimo.resultado]}
        </Aviso>
      ) : null}

      {quitado ? (
        <Aviso
          tipo="info"
          accion={
            <Boton variante="secundario" onClick={deshacer}>
              Deshacer
            </Boton>
          }
        >
          {quitado.elemento.guia} se quitó del lote.
        </Aviso>
      ) : null}

      {mostrarLote ? (
        <div className="flex flex-col gap-2">
          <p className="text-base font-bold text-navy-900">{cantidad} escaneados</p>
          <div
            role="progressbar"
            aria-label="Avance contra la relación de llegada"
            aria-valuemin={0}
            aria-valuemax={total}
            aria-valuenow={demo === "vacio" ? 0 : coinciden}
            className="h-2 w-full overflow-hidden rounded-full bg-navy-50"
          >
            <div
              className="h-full bg-brand-700"
              style={{ width: `${((demo === "vacio" ? 0 : coinciden) / total) * 100}%` }}
            />
          </div>
          <p className="text-sm text-muted">
            {demo === "vacio" ? 0 : coinciden} de {total} de la relación de llegada
          </p>
        </div>
      ) : null}

      {lista()}
    </div>
  );
}
