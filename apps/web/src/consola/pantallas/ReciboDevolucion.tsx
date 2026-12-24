import {
  Aviso,
  Boton,
  Campo,
  CargaArchivo,
  Casilla,
  DialogoConfirmacion,
  EstadoLista,
  Paginador,
  Tabla,
  type ColumnaTabla,
} from "@lucg/ui";
import { CircleAlert, FileCheck } from "lucide-react";
import { useId, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { EstadoConsulta, LineaSinConexion, SinPermiso } from "../lib/componentes";
import {
  useAccionesDevolucion,
  useLoteDevolucion,
  usePorConfirmar,
  useRegistrarRecibo,
  useSubirActaFirmada,
  useYo,
} from "../lib/consultas";
import { ErrorApi, esError4xx } from "../lib/errores";
import { fechaHora, tamanoTexto } from "../lib/formato";
import { prepararActa } from "../lib/subirActaFirmada";
import { ENLACE } from "../lib/textos";
import {
  TEXTOS_CERRADO,
  TEXTOS_LOTE,
  TEXTOS_RECIBO,
  rutaLoteDevolucion,
  textoErrorDevolucion,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import type { FichaLote } from "./LoteAbierto";

// Confirmar el recibo de un lote (4.1; UI-SPEC, superficie 5; D-11 y D-12). Qué bultos se esperan y si ya hubo un recibo lo
// dice la API; la consola solo recoge las marcas, el acta firmada, quién recibió y la fecha (regla 5).

const T = TEXTOS_RECIBO;
/** Bultos por página; la API los entrega todos. */
const POR_PAGINA = 15;

type Bulto = FichaLote["entregados_por_imile"][number];
/** Lo que se está confirmando: los bultos en pantalla y si es el primer recibo del lote. */
type Vista = { bultos: Bulto[]; primero: boolean };
type Errores = { nombre?: string; fecha?: string };
/** Lo que el lote muestra al volver (`location.state`). */
export type ReciboConfirmado = { recibidos: number; total: number };

export default function ReciboDevolucion() {
  const { id = "" } = useParams();
  const { conCuenta } = useParamsUrl();
  const yo = useYo();
  const { puede } = useAccionesDevolucion();
  const lote = useLoteDevolucion(id);
  const pendientes = usePorConfirmar(id);
  const alLote = rutaLoteDevolucion(id, conCuenta);

  if (yo.data && !puede("devoluciones.confirmar")) return <SinPermiso />;

  let cuerpo: ReactNode;
  if (lote.error instanceof ErrorApi && lote.error.message === "LOTE_NO_ENCONTRADO") {
    cuerpo = <EstadoLista estado="vacio" titulo={TEXTOS_LOTE.noEncontrado} />;
  } else if (yo.data && lote.data && pendientes.data) {
    // Con datos en pantalla, un refresco fallido no desmonta el formulario: conserva todo lo escrito.
    cuerpo = <Formulario key={lote.data.id} lote={lote.data} pendientes={pendientes.data} alLote={alLote} />;
  } else {
    cuerpo = (
      <EstadoConsulta
        consulta={!yo.data ? yo : !lote.data ? lote : pendientes}
        queCargar={lote.data ? TEXTOS_LOTE.queCargar.bultos : TEXTOS_LOTE.queCargar.lote}
        forma="tarjetas"
      >
        {() => null}
      </EstadoConsulta>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Link to={alLote} className={ENLACE}>
        {T.volver}
      </Link>
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        {lote.data ? <p className="text-sm text-ink">{T.subtitulo(lote.data.numero, lote.data.cuenta)}</p> : null}
      </div>
      {cuerpo}
    </div>
  );
}

function Formulario({ lote, pendientes, alLote }: { lote: FichaLote; pendientes: Bulto[]; alLote: string }) {
  // Solo lo que la persona tocó: lo demás sigue el valor de partida (D-12).
  const [elecciones, setElecciones] = useState<ReadonlyMap<string, boolean>>(new Map());
  const [posicion, setPosicion] = useState(0);
  const [nombre, setNombre] = useState("");
  const [fecha, setFecha] = useState(hoyEnBogota);
  const acta = useActa();
  const [errores, setErrores] = useState<Errores>({});
  const [fallo, setFallo] = useState<unknown>(null);
  const [confirmando, setConfirmando] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const enLinea = useEnLinea();
  const navigate = useNavigate();
  const intencion = useIntencion();
  const subir = useSubirActaFirmada(lote.id);
  const registrar = useRegistrarRecibo(lote.id);
  const subida = useRef<{ de: object; datos: Awaited<ReturnType<typeof subir.mutateAsync>> } | null>(null);
  const campoNombre = useRef<HTMLInputElement>(null);
  const campoFecha = useRef<HTMLInputElement>(null);
  const idSinMarcados = useId();
  // Mientras se envía, y si el registro quedó sin respuesta, manda lo que se envió: pudo haber pasado, y reintentar con
  // el mismo cuerpo y la misma clave no duplica.
  const [enviada, setEnviada] = useState<Vista | null>(null);

  // Primer recibo: todo marcado y se desmarca lo que faltó; en los siguientes, nada.
  const vista = enviada ?? { bultos: pendientes, primero: lote.recibos.length === 0 };
  const { bultos, primero } = vista;
  const marcado = (b: Bulto) => elecciones.get(b.bulto_id) ?? primero;
  const marcados = bultos.filter(marcado);
  const recibidos = marcados.length;
  const faltan = bultos.length - recibidos;
  // La lista puede encogerse con la página abierta.
  const desde = posicion < bultos.length ? posicion : 0;

  const marcarTodos = (valor: boolean) => setElecciones(new Map(bultos.map((b) => [b.bulto_id, valor])));

  /** Lo que falta se señala junto a su campo y el foco va al primero. */
  function revisar() {
    const faltantes: Errores = {
      nombre: nombre.trim() ? undefined : T.faltaNombre,
      fecha: fecha ? undefined : T.faltaFecha,
    };
    setErrores(faltantes);
    setFallo(null);
    if (!acta.elegida) {
      // Una foto que no se pudo leer conserva su propio texto.
      if (!acta.error) acta.rechazar(T.faltaArchivo);
      acta.enfocar();
    } else {
      acta.rechazar(null);
      if (faltantes.nombre) campoNombre.current?.focus();
      else if (faltantes.fecha) campoFecha.current?.focus();
      else setConfirmando(true);
    }
  }

  /** El archivo primero (una vez por archivo elegido) y después el registro con su id. */
  async function confirmar() {
    const elegida = acta.elegida;
    if (!elegida) return;
    setOcupado(true);
    setEnviada(vista);
    let sinRespuesta = false;
    try {
      let datos = subida.current?.de === elegida ? subida.current.datos : null;
      if (!datos) {
        // Una foto ilegible ya quedó señalada al elegirla.
        const archivo = await elegida.lista.catch(() => null);
        if (!archivo) return;
        datos = await subir.mutateAsync(archivo);
        subida.current = { de: elegida, datos };
      }
      const cuerpo = {
        ...datos,
        recibio_nombre: nombre.trim(),
        fecha_recibo: fecha,
        // Ordenados, para que la clave no cambie por el orden.
        bultos: marcados.map((b) => b.bulto_id).sort(),
      };
      try {
        await registrar.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave });
      } catch (e) {
        sinRespuesta = !esError4xx(e);
        throw e;
      }
      const state: { reciboConfirmado: ReciboConfirmado } = {
        reciboConfirmado: { recibidos: cuerpo.bultos.length, total: bultos.length },
      };
      // `replace`: volver atrás no regresa a un formulario ya confirmado.
      navigate(alLote, { replace: true, state });
    } catch (e) {
      senalar(e);
    } finally {
      if (!sinRespuesta) setEnviada(null);
      setOcupado(false);
    }
  }

  /** Cada rechazo junto a lo que hay que corregir; lo demás, sobre el botón. */
  function senalar(e: unknown) {
    const api = e instanceof ErrorApi ? e : undefined;
    const texto = textoErrorDevolucion(e, T.fallo);
    if (api?.message === "ACTA_FIRMADA_NO_ENCONTRADA") subida.current = null;
    if (api && ["ACTA_FIRMADA_NO_ENCONTRADA", "ARCHIVO_INVALIDO", "ARCHIVO_DEMASIADO_GRANDE"].includes(api.message)) {
      acta.rechazar(texto);
    } else if (api?.message === "FECHA_RECIBO_INVALIDA") {
      setErrores({ fecha: texto });
    } else if (api?.campos.recibio_nombre || api?.campos.fecha_recibo) {
      setErrores({ nombre: api.campos.recibio_nombre, fecha: api.campos.fecha_recibo });
    } else {
      setFallo(e);
    }
  }

  if (bultos.length === 0) {
    return (
      <EstadoLista
        estado="vacio"
        titulo={T.vacio}
        accion={
          <Link to={alLote} className={`${ENLACE} inline-flex min-h-tactil items-center`}>
            {T.volver}
          </Link>
        }
      />
    );
  }

  const columnas: ColumnaTabla<Bulto>[] = [
    {
      clave: "marca",
      titulo: T.columnaRecibido,
      celda: (b) => (
        <Casilla
          etiqueta={T.casilla(b.codigo_mostrado)}
          marcada={marcado(b)}
          alCambiar={(valor) => setElecciones((antes) => new Map(antes).set(b.bulto_id, valor))}
        />
      ),
    },
    { clave: "guia", titulo: TEXTOS_CERRADO.columnas.guia, celda: (b) => b.guia },
    { clave: "referencia", titulo: TEXTOS_CERRADO.columnas.referencia, celda: (b) => b.referencia ?? "—" },
    { clave: "bulto", titulo: TEXTOS_CERRADO.columnas.bulto, celda: (b) => b.codigo_mostrado },
    { clave: "motivo", titulo: TEXTOS_CERRADO.columnas.motivo, celda: (b) => b.motivo },
  ];

  return (
    // Mientras se envía no se cambia nada: un lote grande tarda varios segundos.
    <fieldset disabled={ocupado} className="flex min-w-0 flex-col gap-4">
      <CampoActa acta={acta} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Campo
          etiqueta={T.quienRecibio}
          ayuda={T.ayudaQuienRecibio}
          maxLength={120}
          autoComplete="off"
          ref={campoNombre}
          value={nombre}
          error={errores.nombre}
          onChange={(e) => {
            setNombre(e.target.value);
            setErrores((antes) => ({ ...antes, nombre: undefined }));
          }}
        />
        <Campo
          etiqueta={T.fecha}
          type="date"
          ref={campoFecha}
          value={fecha}
          error={errores.fecha}
          onChange={(e) => {
            setFecha(e.target.value);
            setErrores((antes) => ({ ...antes, fecha: undefined }));
          }}
        />
      </div>
      <section className="flex flex-col gap-3">
        <h2 className="font-display text-xl font-bold text-navy-900">{T.bultosRecibidos}</h2>
        <div className="flex flex-wrap items-center gap-3">
          <p aria-live="polite" className="text-base font-bold text-ink">
            {T.conteo(recibidos, bultos.length)}
          </p>
          <Boton variante="fantasma" onClick={() => marcarTodos(true)}>
            {T.marcarTodos}
          </Boton>
          <Boton variante="fantasma" onClick={() => marcarTodos(false)}>
            {T.desmarcarTodos}
          </Boton>
        </div>
        <Tabla<Bulto>
          etiqueta={T.bultosRecibidos}
          columnas={columnas}
          filas={bultos.slice(desde, desde + POR_PAGINA)}
          claveFila={(b) => b.bulto_id}
        />
        {bultos.length > POR_PAGINA ? (
          <Paginador total={bultos.length} posicion={desde} limite={POR_PAGINA} alCambiar={setPosicion} />
        ) : null}
      </section>
      {primero && faltan > 0 ? <Aviso tipo="alerta">{T.quedanDiferencia(faltan)}</Aviso> : null}
      <div className="flex flex-col items-start gap-2">
        <Boton
          ocupado={ocupado}
          disabled={!enLinea || ocupado || recibidos === 0}
          aria-describedby={recibidos === 0 ? idSinMarcados : undefined}
          onClick={revisar}
        >
          {T.confirmar}
        </Boton>
        {recibidos === 0 ? (
          <p id={idSinMarcados} className="text-sm text-ink">
            {T.sinMarcados}
          </p>
        ) : null}
        <LineaSinConexion />
      </div>
      {fallo !== null ? <Aviso tipo="error">{textoErrorDevolucion(fallo, T.fallo)}</Aviso> : null}
      <DialogoConfirmacion
        abierto={confirmando}
        alCambiarAbierto={setConfirmando}
        titulo={T.titulo}
        cuerpo={T.confirmacion(recibidos, faltan)}
        textoVolver={T.revisar}
        textoConfirmar={T.confirmar}
        variante="principal"
        alConfirmar={() => void confirmar()}
      />
    </fieldset>
  );
}

/** Hoy en Bogotá, en la forma de un `<input type="date">`. */
const hoyEnBogota = () => fechaHora(new Date().toISOString()).slice(0, 10);

/** El archivo elegido y su versión lista para subir; se prepara una vez, al elegirlo. */
function useActa() {
  const [elegida, setElegida] = useState<{ archivo: File; lista: Promise<File> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const vigente = useRef<File | null>(null);

  // La zona de carga y «Cambiar archivo» son el único botón de la sección.
  const zona = useRef<HTMLDivElement>(null);
  const enfocar = () => zona.current?.querySelector("button")?.focus();

  function elegir(archivo: File) {
    vigente.current = archivo;
    const lista = prepararActa(archivo);
    setElegida({ archivo, lista });
    setError(null);
    lista.catch(() => {
      if (vigente.current !== archivo) return;
      setElegida(null);
      setError(T.archivoInvalido);
    });
  }

  return { elegida, error, elegir, rechazar: setError, zona, enfocar };
}

function CampoActa({ acta }: { acta: ReturnType<typeof useActa> }) {
  const entrada = useRef<HTMLInputElement>(null);
  const idTitulo = useId();
  const idError = useId();
  const { elegida, error, elegir, zona } = acta;
  const aceptar = "image/*,application/pdf";

  return (
    <section
      ref={zona}
      aria-labelledby={idTitulo}
      aria-describedby={error ? idError : undefined}
      className="flex flex-col gap-2"
    >
      <h2 id={idTitulo} className="font-display text-xl font-bold text-navy-900">
        {T.actaFirmada}
      </h2>
      {elegida ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-tarjeta border border-line bg-white p-4">
          <div>
            <p className="text-base font-bold break-all text-ink">{elegida.archivo.name}</p>
            <p className="text-sm text-muted">{tamanoTexto(elegida.archivo.size)}</p>
          </div>
          <input
            ref={entrada}
            type="file"
            accept={aceptar}
            className="sr-only"
            tabIndex={-1}
            aria-label={T.actaFirmada}
            onChange={(e) => {
              const archivo = e.target.files?.[0];
              if (archivo) elegir(archivo);
              e.target.value = "";
            }}
          />
          <Boton variante="secundario" onClick={() => entrada.current?.click()}>
            {T.cambiarArchivo}
          </Boton>
        </div>
      ) : (
        <CargaArchivo
          alElegir={elegir}
          aceptar={aceptar}
          texto={T.textoCarga}
          etiquetaArchivo={T.actaFirmada}
          icono={FileCheck}
        />
      )}
      {error ? (
        <p id={idError} role="alert" className="flex items-center gap-1 text-sm text-estado-error">
          <CircleAlert className="size-4 shrink-0" aria-hidden="true" />
          {error}
        </p>
      ) : null}
    </section>
  );
}
