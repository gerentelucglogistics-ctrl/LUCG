import { Aviso, Boton, Campo, Esqueleto, GrupoOpciones, InsigniaEstado, Selector } from "@lucg/ui";
import { useEffect, useRef, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { useCuentasAdmin, useEnvio, usePqrs } from "./consultas";
import { ELIGE, llevaValor, NINGUNA, opciones, type useBuscadorEnvio } from "./datosPqr";
import { ErrorApi } from "./errores";
import { ENLACE } from "./textos";
import { CLASE_PQR, MOTIVO_RECLAMO, TEXTOS_NUEVA_PQR as T, TEXTOS_PQR } from "./textosPqr";
import { useEnLinea } from "./useEnLinea";
import { useParamsUrl } from "./useParamsUrl";

// Campos que comparten el registro y la corrección de una PQR. Cada control va en su `data-campo` para que la
// pantalla pueda llevar el foco a lo que falta.

const OPCIONES_CLASE = Object.entries(CLASE_PQR).map(([valor, c]) => ({ valor, ...c }));

/** Clase y, en un reclamo, qué pasó y el valor declarado. */
export function CamposClase({
  clase,
  quePaso,
  valor,
  errores,
  alClase,
  alQuePaso,
  alValor,
}: {
  clase: string;
  quePaso: string;
  valor: string;
  errores: { clase?: string; quePaso?: string; valor?: string };
  alClase: (clase: string) => void;
  alQuePaso: (quePaso: string) => void;
  alValor: (valor: string) => void;
}) {
  return (
    <>
      <div data-campo="clase">
        <GrupoOpciones
          etiqueta={T.clase}
          opciones={OPCIONES_CLASE}
          valor={clase}
          alCambiar={alClase}
          error={errores.clase}
        />
      </div>
      {clase === "RECLAMO" ? (
        <div data-campo="quePaso">
          <Selector
            etiqueta={T.quePaso}
            opciones={opciones(MOTIVO_RECLAMO)}
            valor={quePaso}
            alCambiar={alQuePaso}
            error={errores.quePaso}
          />
        </div>
      ) : null}
      {llevaValor(clase, quePaso) ? (
        <div data-campo="valor">
          <Campo
            etiqueta={T.valorDeclarado}
            ayuda={T.ayudaValorDeclarado}
            inputMode="numeric"
            autoComplete="off"
            value={valor}
            error={errores.valor}
            onChange={(e) => alValor(e.target.value)}
          />
        </div>
      ) : null}
    </>
  );
}

/** La cuenta de una PQR sin envío. Sin `ELIGE` entre las opciones cuando ya hay una respuesta. */
export function SelectorCuenta({
  cuentas,
  valor,
  alCambiar,
  error,
  conElige = true,
}: {
  cuentas: { id: string; nombre: string }[] | undefined;
  valor: string;
  alCambiar: (valor: string) => void;
  error?: string;
  conElige?: boolean;
}) {
  return (
    <Selector
      etiqueta={T.cuenta}
      opciones={[
        ...(conElige ? [{ valor: ELIGE, texto: T.elige }] : []),
        { valor: NINGUNA, texto: T.ningunaCuenta },
        ...(cuentas ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
      ]}
      valor={valor}
      alCambiar={alCambiar}
      error={error}
    />
  );
}

/** El envío de la PQR: elegido, avisa quién responde y qué PQR ya tiene; sin elegir, se busca. */
export function SeccionEnvio({
  buscador,
  error,
  excepto,
}: {
  buscador: ReturnType<typeof useBuscadorEnvio>;
  error?: string;
  /** La PQR que se está corrigiendo: no se avisa de sí misma. */
  excepto?: string;
}) {
  const { envioId, texto, setTexto, resolucion, buscar, elegir } = buscador;
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const envio = useEnvio(envioId ?? undefined);
  const cuentas = useCuentasAdmin(undefined, undefined);
  const pqrs = usePqrs({ envio_id: envioId ?? undefined, estado: "sin_cerrar" }, { activo: envioId !== null });
  const cuentaDe = (id: string) => cuentas.data?.find((c) => c.id === id);

  // Elegir y quitar desmontan lo que tenía el foco: pasa al control que lo reemplaza. Solo tras una acción de la
  // persona: un envío precargado o una ficha recargada no lo mueven, y si ya escribe en otro campo, se queda ahí.
  const raiz = useRef<HTMLDivElement>(null);
  const moverFoco = useRef(false);
  useEffect(() => {
    // Se espera a la ficha: el nombre de «Quitar el envío…» lleva la guía.
    if (!moverFoco.current || (envioId !== null && !envio.data && !envio.isError)) return;
    moverFoco.current = false;
    // Perdido es en `body` o, dentro de un diálogo, en su contenedor: cualquiera que envuelva la sección.
    const activo = document.activeElement;
    if (activo && !activo.contains(raiz.current) && !raiz.current?.contains(activo)) return;
    raiz.current?.querySelector<HTMLElement>(envioId === null ? "input" : "button")?.focus();
  }, [envioId, envio.data, envio.isError]);
  function elegirConFoco(id: string | null) {
    moverFoco.current = true;
    elegir(id);
  }
  function buscarConFoco(e: FormEvent) {
    moverFoco.current = true;
    buscar(e);
  }

  const noEncontrado = (e: unknown) => e instanceof ErrorApi && e.status === 404;
  const falloBusqueda = (e: unknown) => (
    <Aviso tipo={noEncontrado(e) ? "info" : "error"}>{noEncontrado(e) ? T.envioNoEncontrado : T.falloBuscar}</Aviso>
  );

  if (envioId !== null) {
    const elegido = envio.data;
    const cuenta = elegido ? cuentaDe(elegido.cuenta_id) : undefined;
    // Al cambiar de envío la consulta conserva lo anterior: eso no habla de este.
    const abierta = pqrs.isPlaceholderData ? undefined : pqrs.data?.filas.find((p) => p.id !== excepto);
    return (
      <div ref={raiz} className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3 text-base text-ink">
          {elegido ? (
            <>
              <span className="font-bold tabular-nums">{elegido.guia_lucg}</span>
              {cuenta ? <span>{cuenta.nombre}</span> : null}
              <InsigniaEstado nombre={elegido.estado_nombre} grupo={elegido.grupo_panel} />
            </>
          ) : envio.isError ? null : (
            <Esqueleto className="h-6 w-48" />
          )}
          <Boton
            variante="secundario"
            aria-label={elegido ? T.nombreQuitar(elegido.guia_lucg) : undefined}
            onClick={() => elegirConFoco(null)}
          >
            {T.quitar}
          </Boton>
        </div>
        {!elegido && envio.isError ? falloBusqueda(envio.error) : null}
        {error ? <Aviso tipo="error">{error}</Aviso> : null}
        {cuenta?.tipo === "ALIADO" ? <Aviso tipo="info">{T.avisoAliado(cuenta.nombre)}</Aviso> : null}
        {abierta ? (
          <Aviso tipo="alerta">
            {T.avisoYaTiene(abierta.numero)}{" "}
            <Link to={`/consola/pqr/${abierta.id}${conCuenta}`} className={ENLACE}>
              {TEXTOS_PQR.numero(abierta.numero)}
            </Link>
          </Aviso>
        ) : null}
      </div>
    );
  }

  return (
    <div ref={raiz} className="flex flex-col gap-3">
      <form onSubmit={buscarConFoco} className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:flex-1">
          <Campo
            etiqueta={T.guiaOReferencia}
            autoComplete="off"
            value={texto}
            error={error}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <Boton
          type="submit"
          variante="secundario"
          aria-label={T.nombreBuscar}
          ocupado={resolucion.isFetching}
          disabled={!enLinea || resolucion.isFetching}
        >
          {T.buscar}
        </Boton>
      </form>
      {resolucion.isError && !resolucion.isFetching ? falloBusqueda(resolucion.error) : null}
      {resolucion.data?.resultado === "AMBIGUO" ? (
        <ul className="flex flex-col gap-2">
          {resolucion.data.candidatos.map((c) => (
            <li key={`${c.envio_id}-${c.bulto_id ?? ""}`} className="flex flex-wrap items-center gap-3 text-base text-ink">
              <span className="font-bold tabular-nums">{c.guia_lucg}</span>
              <span>{cuentaDe(c.cuenta_id)?.nombre}</span>
              <Boton
                variante="secundario"
                aria-label={T.nombreElegir(c.guia_lucg)}
                onClick={() => elegirConFoco(c.envio_id)}
              >
                {T.elegir}
              </Boton>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
