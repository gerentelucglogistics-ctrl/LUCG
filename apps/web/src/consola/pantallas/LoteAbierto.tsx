import { Aviso, Boton, Campo } from "@lucg/ui";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useRef, useState, type RefObject } from "react";
import { Camara } from "../lib/Camara";
import { Cifra } from "../lib/componentes";
import { useLeerLote, type AccionLote, type useLoteDevolucion } from "../lib/consultas";
import { senalLectura } from "../lib/senal";
import {
  BORDE_RESULTADO_LOTE,
  TEXTOS_LOTE,
  textoErrorDevolucion,
  textoResultadoLote,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";

// Lote abierto (D-07, D-08; UI-SPEC, superficie 3): armar por escaneo, revisar y cerrar. Qué entra, qué falta, qué
// bloquea el cierre y todas las cifras vienen de la API (regla 5).

export type FichaLote = NonNullable<ReturnType<typeof useLoteDevolucion>["data"]>;
type Respuesta = Awaited<ReturnType<ReturnType<typeof useLeerLote>["mutateAsync"]>>;

const T = TEXTOS_LOTE;

type Props = {
  lote: FichaLote;
  /** Las de la API ya cruzadas con los permisos. */
  acciones: AccionLote[];
  campo: RefObject<HTMLInputElement | null>;
  /** Hay un diálogo abierto fuera de esta vista: la cámara no lee. */
  pausado: boolean;
  alCerrarsePorOtro: () => void;
  alCerrar: (numero: number) => void;
};

export function LoteAbierto({ lote, acciones, campo, pausado, alCerrarsePorOtro }: Props) {
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid gap-3 sm:grid-cols-3">
        <Cifra clave="en-lote" etiqueta={T.cifras.enLote} valor={lote.avance.en_lote} />
        <Cifra clave="por-escanear" etiqueta={T.cifras.porEscanear} valor={lote.avance.por_escanear} />
        <Cifra clave="incompletos" etiqueta={T.cifras.incompletos} valor={lote.avance.envios_incompletos} />
      </dl>
      {acciones.includes("ESCANEAR") ? (
        <Lectura lote={lote} campo={campo} pausado={pausado} alCerrarsePorOtro={alCerrarsePorOtro} />
      ) : null}
    </div>
  );
}

// --- lectura ---

/** Una lectura de esta sesión: la clave y la hora se fijan al leer y se reusan al reintentar (regla 4, regla 7). */
type Leida = {
  clave: string;
  codigo: string;
  hora: string;
  estado: "enviando" | "hecha" | "fallo";
  respuesta?: Respuesta;
  fallo?: string;
};

function Lectura({
  lote,
  campo,
  pausado,
  alCerrarsePorOtro,
}: {
  lote: FichaLote;
  campo: RefObject<HTMLInputElement | null>;
  pausado: boolean;
  alCerrarsePorOtro: () => void;
}) {
  const enLinea = useEnLinea();
  const leerApi = useLeerLote(lote.id);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  /** La última leída primero: es la que se muestra, responda cuando responda la API. */
  const [sesion, setSesion] = useState<Leida[]>([]);
  const deshabilitado = !enLinea;

  const actualizar = (clave: string, cambio: Partial<Leida>) =>
    setSesion((s) => s.map((l) => (l.clave === clave ? { ...l, ...cambio } : l)));

  async function enviar(l: Leida) {
    actualizar(l.clave, { estado: "enviando", fallo: undefined });
    try {
      const respuesta = await leerApi.mutateAsync({ codigo: l.codigo, hora_dispositivo: l.hora, clave: l.clave });
      actualizar(l.clave, { estado: "hecha", respuesta });
      senalLectura(respuesta.resultado === "AGREGADO");
    } catch (e) {
      senalLectura(false);
      if (e instanceof Error && e.message === "LOTE_NO_ABIERTO") {
        alCerrarsePorOtro();
        return;
      }
      actualizar(l.clave, { estado: "fallo", fallo: textoErrorDevolucion(e, T.falloLectura) });
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || deshabilitado) return;
    const l: Leida = { clave: crypto.randomUUID(), codigo: limpio, hora: new Date().toISOString(), estado: "enviando" };
    setSesion((s) => [l, ...s]);
    void enviar(l);
  }

  // La cámara llama siempre con el último `leer`.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = (codigo) => (pausado ? undefined : leer(codigo));
  });

  const ultima = sesion[0];
  const fallidas = sesion.filter((l) => l.estado === "fallo");

  return (
    <div className="flex flex-col gap-3">
      {!enLinea ? <Aviso tipo="alerta">{T.sinRed}</Aviso> : null}

      <form
        className="flex flex-col gap-3 md:flex-row md:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          leer(texto);
          setTexto("");
          setTimeout(() => campo.current?.focus(), 0);
        }}
      >
        <div className="flex-1">
          <Campo
            ref={campo}
            etiqueta={T.campo}
            ayuda={T.ayudaCampo}
            autoFocus
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={deshabilitado}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-3 md:pb-7">
          <Boton type="submit" variante="secundario" disabled={deshabilitado || texto.trim() === ""}>
            {T.leer}
          </Boton>
          <Boton variante="secundario" disabled={deshabilitado} onClick={() => setCamara((c) => !c)}>
            {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
            {camara ? "Cerrar cámara" : T.camara}
          </Boton>
        </div>
      </form>

      {camara && !deshabilitado ? (
        <Camara
          textoProgreso={`${T.cifras.enLote}: ${lote.avance.en_lote}`}
          alLeer={(codigo) => leerDesdeCamara.current(codigo)}
        />
      ) : null}

      <div aria-live="polite" data-testid="resultado-lectura">
        {ultima?.respuesta ? <Resultado respuesta={ultima.respuesta} /> : null}
      </div>

      {fallidas.map((l) => (
        <Aviso
          key={l.clave}
          tipo="error"
          accion={
            <Boton
              variante="secundario"
              disabled={deshabilitado}
              aria-label={`${T.reintentar} ${l.codigo}`}
              onClick={() => void enviar(l)}
            >
              {T.reintentar}
            </Boton>
          }
        >
          <span className="block font-bold">{l.codigo}</span>
          <span className="block">{l.fallo}</span>
        </Aviso>
      ))}
    </div>
  );
}

function Resultado({ respuesta: r }: { respuesta: Respuesta }) {
  return (
    <div
      className={`rounded-tarjeta border border-l-4 border-line bg-white p-3 ${BORDE_RESULTADO_LOTE[r.resultado]}`}
    >
      <p className="text-base font-bold text-ink">{textoResultadoLote(r)}</p>
      {r.guia ? (
        <p className="text-sm text-muted">
          {r.codigo_mostrado && r.codigo_mostrado !== r.guia ? `${r.guia} · ${r.codigo_mostrado}` : r.guia}
        </p>
      ) : null}
    </div>
  );
}
