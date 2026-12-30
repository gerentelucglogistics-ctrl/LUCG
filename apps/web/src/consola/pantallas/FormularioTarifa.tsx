import type { components } from "@lucg/api-client";
import { AreaTexto, Aviso, Boton, Campo, EstadoLista, Selector, Tarjeta } from "@lucg/ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { EstadoConsulta, LineaSinConexion, PieFormulario, SinPermiso } from "../lib/componentes";
import { useIntencion } from "../lib/clave";
import {
  useCorregirTarifaCuenta,
  useCrearTarifaCuenta,
  useCuenta,
  useDestinosTarifa,
  useEditarTarifaCuenta,
  useEfectoCorreccion,
  useTarifa,
  useTarifaGeneral,
  useTarifasCuenta,
  useYo,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { MIN_MOTIVO } from "../lib/etiquetas";
import { conMiles, diaAnterior, leerPesos } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { codigoError } from "../lib/textosBodega";
import {
  FALLOS_TARIFAS,
  nombreDestino,
  TEXTOS_FORMULARIO as F,
  TEXTOS_TARIFAS as T,
  textoAyudaVigencia,
  textoErrorTarifas,
  textoVigencia,
} from "../lib/textosTarifas";
import { useParamsUrl } from "../lib/useParamsUrl";
import type { EstadoDetalleTarifa } from "./DetalleTarifa";
import RevisionTarifa, { type CasoRevision } from "./RevisionTarifa";

// El navegador revisa faltas y formato (regla 5): la fecha mínima, los destinos y lo que se puede hacer son de la API.

type Esquemas = components["schemas"];
type Valores = Esquemas["ValoresTarifaOut"];
type Excepcion = Esquemas["ExcepcionTarifaOut"];
type Detalle = Esquemas["TarifaDetalleOut"];
type DestinoCatalogo = Esquemas["DestinoTarifaOut"];
type FechaMinima = Esquemas["FechaMinimaOut"];

/** Los cinco campos en el orden de la pantalla: el foco va al primero que falte. */
const CAMPOS = ["base", "bultoAdicional", "kiloAdicional", "kilosIncluidos", "devolucion"] as const;
type NombreCampo = (typeof CAMPOS)[number];
/** Cómo se llama cada campo en los cambios y en la tarifa de la API. */
const EN_API: Record<NombreCampo, [Esquemas["CambioValorOut"]["campo"], keyof Valores]> = {
  base: ["BASE", "base"],
  bultoAdicional: ["BULTO_ADICIONAL", "bulto_adicional"],
  kiloAdicional: ["KILO_ADICIONAL", "kilo_adicional"],
  kilosIncluidos: ["KILOS_INCLUIDOS", "kilos_incluidos"],
  devolucion: ["DEVOLUCION", "devolucion"],
};
type Textos = Record<NombreCampo, string>;
type Fila = { id: string; destino: string; municipio: string | null; zona: string | null; campos: Textos };
type Errores = Partial<Record<string, string>>;

/** Lo que tiene guardado la tarifa de la que se parte. */
type Referencia = { valores: Valores; excepciones: Excepcion[] };

/** El valor del selector sin destino elegido (Radix no admite el vacío). */
const SIN_ELEGIR = "ELIGE";
const claveDestino = (municipio: string, zona: string | null) => `${municipio}:${zona ?? ""}`;

const miles = (valor: number | null) => (valor ? conMiles(valor) : "");

function textosDe(v: Valores | null): Textos {
  return {
    base: miles(v?.base ?? null),
    bultoAdicional: miles(v?.bulto_adicional ?? null),
    kiloAdicional: miles(v?.kilo_adicional ?? null),
    kilosIncluidos: v?.kilos_incluidos == null ? "" : String(v.kilos_incluidos),
    devolucion: miles(v?.devolucion ?? null),
  };
}

const filaDe = (e: Excepcion): Fila => ({
  id: claveDestino(e.municipio_codigo, e.zona_id),
  destino: claveDestino(e.municipio_codigo, e.zona_id),
  municipio: e.municipio,
  zona: e.zona,
  campos: textosDe(e),
});

/** Vacío es «No se cobra» (0); cualquier otra cosa que no sean pesos enteros, null. */
const monto = (texto: string) => (texto.trim() === "" ? 0 : leerPesos(texto));

function faltasDe(c: Textos, prefijo: string): Errores {
  const faltas: Errores = {};
  const falta = (campo: NombreCampo, texto: string) => {
    faltas[`${prefijo}${campo}`] ??= texto;
  };
  const base = leerPesos(c.base);
  if (c.base.trim() === "") falta("base", F.faltas.base);
  else if (base === null) falta("base", F.faltas.pesos);
  else if (base === 0) falta("base", F.faltas.baseEnCero);
  for (const campo of ["bultoAdicional", "kiloAdicional", "devolucion"] as const) {
    if (monto(c[campo]) === null) falta(campo, F.faltas.pesos);
  }
  const kilos = c.kilosIncluidos.trim();
  const cobraKilo = (monto(c.kiloAdicional) ?? 0) > 0;
  if (kilos !== "" && !/^\d+$/.test(kilos)) falta("kilosIncluidos", F.faltas.kilosIncluidos);
  else if (cobraKilo && kilos === "") falta("kilosIncluidos", F.faltas.kilosIncluidos);
  else if (!cobraKilo && kilos !== "" && monto(c.kiloAdicional) !== null) falta("kiloAdicional", F.faltas.kiloAdicional);
  return faltas;
}

// --- Lo que viaja y lo que cambió ---------------------------------------------------------------------------

/** Con las faltas ya revisadas: lo vacío no se cobra. */
function valoresDe(c: Textos): Valores {
  return {
    base: leerPesos(c.base)!,
    kilos_incluidos: c.kilosIncluidos.trim() === "" ? null : Number(c.kilosIncluidos),
    kilo_adicional: monto(c.kiloAdicional)!,
    bulto_adicional: monto(c.bultoAdicional)!,
    devolucion: monto(c.devolucion) || null,
  };
}

function cuerpoDe(todos: Textos, filas: Fila[]): Esquemas["EfectoCorreccionIn"] {
  return {
    valores: valoresDe(todos),
    excepciones: filas.map((f) => {
      const [municipio_codigo = "", zona = ""] = f.destino.split(":");
      return { municipio_codigo, zona_id: zona || null, ...valoresDe(f.campos) };
    }),
  };
}

const distintos = (antes: Valores | null, despues: Valores | null) =>
  CAMPOS.flatMap((nombre) => {
    const [campo, columna] = EN_API[nombre];
    const par = { campo, antes: antes?.[columna] ?? null, despues: despues?.[columna] ?? null };
    return par.antes === par.despues && antes && despues ? [] : [par];
  });

/** Para la revisión de una tarifa nueva o programada: lo escrito frente a lo cargado (el efecto lo da la API). */
function comparar(previa: Referencia, todos: Textos, filas: Fila[]): Esquemas["CambioDestinoOut"][] {
  const anteriores = new Map(previa.excepciones.map((e) => [claveDestino(e.municipio_codigo, e.zona_id), e]));
  type Cambio = Esquemas["CambioDestinoOut"];
  const cambiado = (municipio: string | null, zona: string | null, antes: Valores, despues: Valores): Cambio[] => {
    const valores = distintos(antes, despues);
    return valores.length === 0 ? [] : [{ municipio, zona, tipo: "CAMBIADO", valores }];
  };
  const quedan = new Set(filas.map((f) => f.destino));
  return [
    ...cambiado(null, null, previa.valores, valoresDe(todos)),
    ...filas.flatMap((f): Cambio[] => {
      const antes = anteriores.get(f.destino);
      const despues = valoresDe(f.campos);
      if (antes) return cambiado(f.municipio, f.zona, antes, despues);
      return [{ municipio: f.municipio, zona: f.zona, tipo: "NUEVO", valores: distintos(null, despues) }];
    }),
    ...previa.excepciones
      .filter((e) => !quedan.has(claveDestino(e.municipio_codigo, e.zona_id)))
      .map((e): Cambio => ({ municipio: e.municipio, zona: e.zona, tipo: "QUITADO", valores: distintos(e, null) })),
  ];
}

/** El nombre de cada campo en la API → el del formulario. */
const CAMPO_DE_API: Record<string, NombreCampo | "destino"> = {
  ...Object.fromEntries(CAMPOS.map((nombre) => [EN_API[nombre][1], nombre])),
  municipio_codigo: "destino",
  zona_id: "destino",
};

/** Un rechazo de la API que se puede señalar en un campo; el texto es siempre el nuestro, en español. */
function faltaDeApi(e: unknown, filas: Fila[]): { clave: string; texto: string } | null {
  const campo = e instanceof ErrorApi ? Object.keys(e.campos)[0] : undefined;
  if (campo === undefined) return null;
  if (campo === "vigente_desde") return { clave: "fecha", texto: textoErrorTarifas(e, F.faltas.fecha) };
  if (campo === "excepciones") return { clave: campo, texto: textoErrorTarifas(e, F.faltas.destino) };
  if (campo === "motivo") return { clave: campo, texto: F.faltas.motivo };
  const partes = /^(?:valores|excepciones\.(\d+))\.(\w+)$/.exec(campo);
  const nombre = partes ? CAMPO_DE_API[partes[2]!] : undefined;
  const fila = partes?.[1] === undefined ? undefined : filas[Number(partes[1])];
  if (!nombre || (partes![1] !== undefined && !fila)) return null;
  const texto =
    nombre === "destino"
      ? F.faltas.destino
      : nombre === "kilosIncluidos"
        ? F.faltas.kilosIncluidos
        : F.faltas.pesos;
  return { clave: fila ? `${fila.id}.${nombre}` : nombre, texto };
}

// --- El formulario ----------------------------------------------------------------------------------------

type Guardar<T> = (tarifa: T & { clave: string }) => Promise<{ id: string }>;
type Modo =
  /** `programada`: desde cuándo rige la última del historial, para cuando la nueva la cierra. */
  | { tipo: "crear"; minima: FechaMinima; programada?: string; guardar: Guardar<Esquemas["TarifaCuentaIn"]> }
  | { tipo: "editar"; minima: FechaMinima; revisionVista: number; guardar: Guardar<Esquemas["TarifaEdicionIn"]> }
  | {
      tipo: "corregir";
      vigencia: string;
      revisionVista: number;
      calcular: (valores: Esquemas["EfectoCorreccionIn"]) => Promise<Esquemas["EfectoCorreccionOut"]>;
      guardar: Guardar<Esquemas["CorreccionTarifaIn"]>;
    };

/** A qué pantalla se vuelve; `cuenta` nula es la general. */
type Volver = { cuenta: string | null; cuentaId: string | null };

function Formulario({
  titulo,
  modo,
  volver,
  alCancelar,
  inicial,
  fechaInicial = "",
}: {
  titulo: string;
  modo: Modo;
  volver: Volver;
  alCancelar: string;
  inicial: Referencia | null;
  fechaInicial?: string;
}) {
  const navegar = useNavigate();
  const { conCuenta, enlace } = useParamsUrl();
  const destinos = useDestinosTarifa();
  const pagina = useRef<HTMLDivElement>(null);
  const porEnfocar = useRef<string | null>(null);

  const [fecha, setFecha] = useState(fechaInicial);
  const [todos, setTodos] = useState<Textos>(() => textosDe(inicial?.valores ?? null));
  const [filas, setFilas] = useState<Fila[]>(() => inicial?.excepciones.map(filaDe) ?? []);
  const [motivo, setMotivo] = useState("");
  const [errores, setErrores] = useState<Errores>({});
  const [fallo, setFallo] = useState<{ tipo: "alerta" | "error"; texto: string } | null>(null);
  const [caso, setCaso] = useState<CasoRevision | null>(null);
  const [falloDialogo, setFalloDialogo] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const enVuelo = useRef(false);
  const intencion = useIntencion();

  const corrige = modo.tipo === "corregir";

  // Después de pintar: la falta ya está junto a su campo, y la fila nueva ya existe.
  useEffect(() => {
    const selector = porEnfocar.current;
    // Con la pantalla ocupada los controles aún no admiten el foco.
    if (selector === null || ocupado) return;
    porEnfocar.current = null;
    setTimeout(() => pagina.current?.querySelector<HTMLElement>(selector)?.focus(), 0);
  });

  const enfocar = (campo: string) => {
    porEnfocar.current = `[data-campo="${campo}"] :is(input, textarea, button)`;
  };

  function sinFalta(clave: string) {
    setFallo(null);
    setErrores((antes) => ({ ...antes, [clave]: undefined }));
  }

  function ponerTodos(campo: NombreCampo, texto: string) {
    setTodos((antes) => ({ ...antes, [campo]: texto }));
    sinFalta(campo);
  }

  function ponerFila(id: string, cambios: Partial<Fila>) {
    setFilas((antes) => antes.map((f) => (f.id === id ? { ...f, ...cambios } : f)));
  }

  function agregar() {
    sinFalta("excepciones");
    const id = crypto.randomUUID();
    setFallo(null);
    setFilas((antes) => [...antes, { id, destino: SIN_ELEGIR, municipio: null, zona: null, campos: { ...todos } }]);
    enfocar(`${id}.destino`);
  }

  function quitar(id: string) {
    setFallo(null);
    setFilas((antes) => antes.filter((f) => f.id !== id));
    enfocar("agregar");
  }

  /** En el orden de la pantalla. */
  function revisarFaltas(): [string, string][] {
    const faltas: Errores = {
      ...(!corrige && fecha === "" ? { fecha: F.faltas.fecha } : {}),
      ...faltasDe(todos, ""),
    };
    const orden = ["fecha", ...CAMPOS];
    for (const fila of filas) {
      if (fila.destino === SIN_ELEGIR) faltas[`${fila.id}.destino`] = F.faltas.destino;
      Object.assign(faltas, faltasDe(fila.campos, `${fila.id}.`));
      orden.push(`${fila.id}.destino`, ...CAMPOS.map((c) => `${fila.id}.${c}`));
    }
    if (corrige && motivo.trim().length < MIN_MOTIVO) faltas.motivo = F.faltas.motivo;
    orden.push("motivo");
    return orden.flatMap((clave) => (faltas[clave] ? [[clave, faltas[clave]]] : []));
  }

  /** Una escritura o un cálculo a la vez: un segundo clic no repite la petición (T-5.1-49). */
  async function aLaVez(tarea: () => Promise<void>) {
    if (enVuelo.current) return;
    enVuelo.current = true;
    setOcupado(true);
    try {
      await tarea();
    } finally {
      enVuelo.current = false;
      setOcupado(false);
    }
  }

  /** Lo que tiene campo cierra el diálogo y va a él; lo demás se dice donde está la persona. */
  function rechazado(e: unknown, porDefecto: string, enDialogo: boolean) {
    const falta = faltaDeApi(e, filas);
    if (falta) {
      setCaso(null);
      setErrores({ [falta.clave]: falta.texto });
      enfocar(falta.clave === "excepciones" ? "agregar" : falta.clave);
    } else if (enDialogo) setFalloDialogo(textoErrorTarifas(e, porDefecto));
    else setFallo({ tipo: "error", texto: textoErrorTarifas(e, porDefecto) });
  }

  function revisar() {
    const faltas = revisarFaltas();
    setErrores(Object.fromEntries(faltas));
    setFallo(null);
    setFalloDialogo(null);
    if (faltas[0]) return enfocar(faltas[0][0]);

    const cambios = inicial ? comparar(inicial, todos, filas) : [];
    const primera = modo.tipo === "crear" && modo.minima.razon === "PRIMERA";
    const mismaFecha = modo.tipo !== "editar" || fecha === fechaInicial;
    if (!primera && inicial && cambios.length === 0 && mismaFecha) {
      return setFallo({ tipo: "alerta", texto: F.sinCambios });
    }

    if (modo.tipo === "corregir") {
      void aLaVez(async () => {
        try {
          setCaso({ tipo: "corregir", efecto: await modo.calcular(cuerpoDe(todos, filas)) });
        } catch (e) {
          rechazado(e, FALLOS_TARIFAS.calcular, false);
        }
      });
    } else if (modo.tipo === "editar") {
      setCaso({
        tipo: "editar",
        fecha: mismaFecha ? null : { antes: fechaInicial, despues: fecha },
        hayAnterior: modo.minima.razon !== "PRIMERA",
        cambios,
      });
    } else if (primera) {
      const destinos = [
        { clave: "todos", nombre: F.todosLosDestinos, valores: valoresDe(todos) },
        ...filas.map((f) => ({ clave: f.id, nombre: nombreDestino(f.municipio, f.zona), valores: valoresDe(f.campos) })),
      ];
      setCaso({ tipo: "primera", desde: fecha, destinos });
    } else if (modo.minima.razon === "CON_PROGRAMADA") {
      const programada = modo.programada ?? diaAnterior(modo.minima.fecha);
      setCaso({ tipo: "conProgramada", programada, desde: fecha, cambios });
    } else {
      setCaso({ tipo: "siguiente", desde: fecha, cambios });
    }
  }

  function volverDelDialogo() {
    setCaso(null);
    setFalloDialogo(null);
    porEnfocar.current = '[data-campo="pie"] button:last-of-type';
  }

  /** Reintentar lo mismo conserva la clave; otro cuerpo u otra huella, clave nueva (regla 4). */
  const conClave = <C,>(cuerpo: C) => ({ ...cuerpo, clave: intencion(cuerpo).clave });

  async function guardar(revisado: CasoRevision) {
    const cuerpo = cuerpoDe(todos, filas);
    setFalloDialogo(null);
    try {
      let tarifa: { id: string };
      let aviso: string;
      if (modo.tipo === "corregir") {
        if (revisado.tipo !== "corregir") return;
        const { envios, huella } = revisado.efecto;
        const correccion = { ...cuerpo, motivo: motivo.trim(), huella, revision_vista: modo.revisionVista };
        tarifa = await modo.guardar(conClave(correccion));
        aviso = T.corregidaExito(envios);
      } else {
        const nueva = { vigente_desde: fecha, ...cuerpo };
        tarifa =
          modo.tipo === "editar"
            ? await modo.guardar(conClave({ ...nueva, revision_vista: modo.revisionVista }))
            : await modo.guardar(conClave(nueva));
        aviso = T.guardadaExito(fecha);
      }
      const state: EstadoDetalleTarifa = { aviso };
      navegar(`/consola/tarifas/${tarifa.id}${conCuenta}`, { state });
    } catch (e) {
      const porDefecto = corrige ? FALLOS_TARIFAS.corregir : FALLOS_TARIFAS.guardar;
      rechazado(e, porDefecto, true);
      if (modo.tipo !== "corregir" || codigoError(e) !== "EFECTO_CAMBIO") return;
      // No se aplica solo: se vuelven a pedir las cifras para que alguien las revise.
      try {
        setCaso({ tipo: "corregir", efecto: await modo.calcular(cuerpo) });
      } catch (otro) {
        setCaso(null);
        rechazado(otro, FALLOS_TARIFAS.calcular, false);
      }
    }
  }

  const enlaceVolver =
    volver.cuentaId === null
      ? `/consola/tarifas/general${conCuenta}`
      : enlace(`/consola/cuentas/${volver.cuentaId}`, { pestana: "tarifas" });
  const usados = new Set(filas.map((f) => f.destino));
  const quedanDestinos = destinos.data?.some((d) => !usados.has(claveDestino(d.municipio_codigo, d.zona_id))) ?? false;

  return (
    <div ref={pagina} className="flex max-w-3xl flex-col gap-6">
      <div className="flex flex-col items-start gap-2">
        <Link to={enlaceVolver} className={`${ENLACE} wrap-anywhere`}>
          {volver.cuenta === null ? T.volverAGeneral : T.volverACuenta(volver.cuenta)}
        </Link>
        <h1 className="font-display text-2xl font-bold wrap-anywhere text-navy-900">{titulo}</h1>
      </div>

      {/* Mientras se calcula o se guarda no se cambia nada. */}
      <fieldset disabled={ocupado} className="flex min-w-0 flex-col gap-6">
        <Grupo titulo={F.vigencia}>
          {modo.tipo === "corregir" ? (
            <p className="text-base text-ink">{modo.vigencia}</p>
          ) : (
            <div data-campo="fecha">
              <Campo
                etiqueta={F.vigenteDesde}
                type="date"
                min={modo.minima.fecha}
                ayuda={textoAyudaVigencia(modo.minima)}
                value={fecha}
                error={errores.fecha}
                onChange={(e) => {
                  setFecha(e.target.value);
                  sinFalta("fecha");
                }}
              />
            </div>
          )}
        </Grupo>

        <Grupo titulo={F.todosLosDestinos}>
          <Tarjeta>
            <CamposValores valores={todos} errores={errores} prefijo="" alCambiar={ponerTodos} />
          </Tarjeta>
        </Grupo>

        <Grupo titulo={F.excepciones}>
          <p className="text-sm text-muted">{F.ayudaExcepciones}</p>
          {destinos.isError && !destinos.data ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" onClick={() => void destinos.refetch()}>
                  Reintentar
                </Boton>
              }
            >
              No pudimos cargar los destinos.
            </Aviso>
          ) : null}
          {filas.map((fila, i) => (
            <TarjetaExcepcion
              key={fila.id}
              fila={fila}
              numero={i + 1}
              destinos={destinos.data ?? []}
              usados={usados}
              errores={errores}
              alElegir={(cambios) => {
                ponerFila(fila.id, cambios);
                sinFalta(`${fila.id}.destino`);
              }}
              alCambiar={(campo, texto) => {
                ponerFila(fila.id, { campos: { ...fila.campos, [campo]: texto } });
                sinFalta(`${fila.id}.${campo}`);
              }}
              alQuitar={() => quitar(fila.id)}
            />
          ))}
          {errores.excepciones ? <Aviso tipo="error">{errores.excepciones}</Aviso> : null}
          <div data-campo="agregar">
            <Boton variante="secundario" disabled={!quedanDestinos} onClick={agregar}>
              {F.agregarExcepcion}
            </Boton>
          </div>
        </Grupo>

        {corrige ? (
          <div data-campo="motivo">
            <AreaTexto
              etiqueta={F.motivo}
              ayuda={F.ayudaMotivo}
              maxLength={1000}
              value={motivo}
              error={errores.motivo}
              onChange={(e) => {
                setMotivo(e.target.value);
                sinFalta("motivo");
              }}
            />
          </div>
        ) : null}
      </fieldset>

      {fallo ? <Aviso tipo={fallo.tipo}>{fallo.texto}</Aviso> : null}
      <div className="flex flex-col gap-2">
        <div data-campo="pie" className="flex flex-wrap gap-3">
          <PieFormulario
            alCerrar={() => navegar(alCancelar)}
            alGuardar={revisar}
            habilitado
            ocupado={ocupado && caso === null}
            textoGuardar={corrige ? F.revisarCorreccion : F.revisar}
            esperarAlGuardar
          />
        </div>
        <LineaSinConexion />
      </div>

      {caso ? (
        <RevisionTarifa
          caso={caso}
          general={volver.cuentaId === null}
          ocupado={ocupado}
          error={falloDialogo}
          alVolver={volverDelDialogo}
          alConfirmar={() => void aLaVez(() => guardar(caso))}
        />
      ) : null}
    </div>
  );
}

function Grupo({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <fieldset className="flex min-w-0 flex-col gap-3">
      <legend className="mb-3">
        <h2 className="font-display text-xl font-bold text-navy-900">{titulo}</h2>
      </legend>
      {children}
    </fieldset>
  );
}

const ETIQUETAS: Record<NombreCampo, { etiqueta: string; ayuda?: string }> = {
  base: { etiqueta: F.campos.base },
  bultoAdicional: { etiqueta: F.campos.bultoAdicional, ayuda: F.ayudas.bultoAdicional },
  kiloAdicional: { etiqueta: F.campos.kiloAdicional, ayuda: F.ayudas.kiloAdicional },
  kilosIncluidos: { etiqueta: F.campos.kilosIncluidos, ayuda: F.ayudas.kilosIncluidos },
  devolucion: { etiqueta: F.campos.devolucion, ayuda: F.ayudas.devolucion },
};

/** Los cinco valores de un destino. `de` completa el nombre accesible de los de una excepción. */
function CamposValores({
  valores,
  errores,
  prefijo,
  de,
  alCambiar,
}: {
  valores: Textos;
  errores: Errores;
  prefijo: string;
  de?: string;
  alCambiar: (campo: NombreCampo, texto: string) => void;
}) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {CAMPOS.map((campo) => {
        const { etiqueta, ayuda } = ETIQUETAS[campo];
        return (
          <div key={campo} data-campo={`${prefijo}${campo}`}>
            <Campo
              etiqueta={etiqueta}
              aria-label={de ? `${etiqueta} de ${de}` : undefined}
              ayuda={ayuda}
              inputMode="numeric"
              autoComplete="off"
              maxLength={13}
              value={valores[campo]}
              error={errores[`${prefijo}${campo}`]}
              onChange={(e) => alCambiar(campo, e.target.value)}
              onBlur={() => {
                const valor = leerPesos(valores[campo]);
                if (campo !== "kilosIncluidos" && valor !== null) alCambiar(campo, conMiles(valor));
              }}
            />
          </div>
        );
      })}
    </div>
  );
}

function TarjetaExcepcion({
  fila,
  numero,
  destinos,
  usados,
  errores,
  alElegir,
  alCambiar,
  alQuitar,
}: {
  fila: Fila;
  numero: number;
  destinos: DestinoCatalogo[];
  usados: Set<string>;
  errores: Errores;
  alElegir: (cambios: Pick<Fila, "destino" | "municipio" | "zona">) => void;
  alCambiar: (campo: NombreCampo, texto: string) => void;
  alQuitar: () => void;
}) {
  const elegido = fila.destino === SIN_ELEGIR ? null : nombreDestino(fila.municipio, fila.zona);
  const nombre = elegido ?? `la excepción ${numero}`;
  const libres = destinos
    .map((d) => ({ valor: claveDestino(d.municipio_codigo, d.zona_id), ...d }))
    .filter((d) => d.valor === fila.destino || !usados.has(d.valor));
  const opciones = libres.map((d) => ({ valor: d.valor, texto: nombreDestino(d.municipio, d.zona) }));
  // Un destino que ya no está en el catálogo se sigue nombrando.
  if (elegido !== null && !opciones.some((o) => o.valor === fila.destino)) {
    opciones.push({ valor: fila.destino, texto: elegido });
  }
  return (
    <fieldset className="min-w-0">
      <legend className="sr-only">{elegido ?? `Excepción ${numero}`}</legend>
      <Tarjeta className="flex flex-col gap-3">
        <div data-campo={`${fila.id}.destino`}>
          <Selector
            etiqueta={F.destino}
            opciones={elegido === null ? [{ valor: SIN_ELEGIR, texto: F.eligeElDestino }, ...opciones] : opciones}
            valor={fila.destino}
            error={errores[`${fila.id}.destino`]}
            alCambiar={(valor) => {
              const d = libres.find((o) => o.valor === valor);
              if (d) alElegir({ destino: valor, municipio: d.municipio, zona: d.zona });
            }}
          />
        </div>
        <CamposValores
          valores={fila.campos}
          errores={errores}
          prefijo={`${fila.id}.`}
          de={nombre}
          alCambiar={alCambiar}
        />
        <div>
          <Boton
            variante="secundario"
            aria-label={elegido === null ? undefined : F.quitarExcepcionDe(elegido)}
            onClick={alQuitar}
          >
            {F.quitarExcepcion}
          </Boton>
        </div>
      </Tarjeta>
    </fieldset>
  );
}

// --- De dónde parte cada modo --------------------------------------------------------------------------------

type Consulta = { data?: unknown; error: unknown; isError: boolean; refetch: () => unknown };

/** Sin conexión, error o esqueleto mientras no estén los datos de los que parte el formulario. */
function Cargando({ consultas, queCargar }: { consultas: Consulta[]; queCargar: string }) {
  const falta = consultas.find((c) => c.data === undefined) ?? consultas[0]!;
  if (falta.error instanceof ErrorApi && falta.error.status === 404) {
    return <EstadoLista estado="vacio" titulo={T.noEncontrada} />;
  }
  return (
    <EstadoConsulta consulta={falta} queCargar={queCargar} forma="tarjetas">
      {() => <EstadoLista estado="cargando" forma="tarjetas" />}
    </EstadoConsulta>
  );
}

/** Lo que se fija al abrir: un refresco, también el que sigue a un fallo al guardar, no cambia lo escrito. */
function useAlCargar<T>(valor: T | null): T | null {
  const [fijado, setFijado] = useState<T | null>(null);
  if (fijado === null && valor !== null) setFijado(valor);
  return fijado;
}

type ConsultaPanel = ReturnType<typeof useTarifasCuenta>;

/** La tarifa nueva parte de la última del historial; la primera, en blanco (D-08). */
function Nueva({ panel, cuenta, cuentaId }: { panel: ConsultaPanel; cuenta: string | null; cuentaId: string | null }) {
  const { conCuenta, enlace } = useParamsUrl();
  const crear = useCrearTarifaCuenta(cuentaId === null ? "GENERAL" : { cuentaId });
  const listo = panel.data !== undefined && !panel.isFetching;
  const ultima = panel.data?.historial[0];
  const esVigente = ultima !== undefined && panel.data?.vigente?.id === ultima.id;
  const detalle = useTarifa(listo && ultima && !esVigente ? ultima.id : undefined);
  const valores = ultima === undefined ? null : esVigente ? panel.data?.vigente : detalle.data;
  const inicial = useAlCargar<{ referencia: Referencia | null }>(
    listo && (ultima === undefined || (valores && !detalle.isFetching)) ? { referencia: valores ?? null } : null,
  );

  if (inicial === null || panel.data === undefined) {
    return <Cargando consultas={ultima && !esVigente ? [detalle] : [panel]} queCargar={T.queCargarCuenta} />;
  }
  return (
    <Formulario
      titulo={F.tituloNueva(cuenta)}
      modo={{
        tipo: "crear",
        minima: panel.data.fecha_minima,
        programada: panel.data.historial[0]?.vigente_desde,
        guardar: crear.mutateAsync,
      }}
      volver={{ cuenta, cuentaId }}
      alCancelar={
        cuentaId === null
          ? `/consola/tarifas/general${conCuenta}`
          : enlace(`/consola/cuentas/${cuentaId}`, { pestana: "tarifas" })
      }
      inicial={inicial.referencia}
    />
  );
}

function AltaCuenta({ cuentaId }: { cuentaId: string }) {
  const panel = useTarifasCuenta(cuentaId);
  const cuenta = useCuenta(cuentaId);
  if (cuenta.data === undefined) return <Cargando consultas={[cuenta]} queCargar={T.queCargarCuenta} />;
  return <Nueva panel={panel} cuenta={cuenta.data.nombre} cuentaId={cuentaId} />;
}

function AltaGeneral() {
  const panel: ConsultaPanel = useTarifaGeneral();
  return <Nueva panel={panel} cuenta={null} cuentaId={null} />;
}

/** Editar la programada o corregir una que ya empezó: solo lo que la API ofrece en `acciones_permitidas`. */
function Cambio({ id, accion }: { id: string; accion: "EDITAR" | "CORREGIR" }) {
  const { conCuenta } = useParamsUrl();
  const detalle = useTarifa(id);
  const editar = useEditarTarifaCuenta(id);
  const efecto = useEfectoCorreccion(id);
  const corregir = useCorregirTarifaCuenta(id);
  const inicial = useAlCargar<Detalle>(detalle.data && !detalle.isFetching ? detalle.data : null);
  if (inicial === null) return <Cargando consultas={[detalle]} queCargar={T.queCargarDetalle} />;

  const ficha = `/consola/tarifas/${inicial.id}${conCuenta}`;
  if (!inicial.acciones_permitidas.includes(accion)) {
    const codigo = accion === "EDITAR" ? "TARIFA_NO_EDITABLE" : "TARIFA_PROGRAMADA";
    return (
      <div className="flex flex-col items-start gap-3">
        <Aviso tipo="alerta">{textoErrorTarifas(new ErrorApi(409, codigo), "")}</Aviso>
        <Link to={ficha} className={ENLACE}>
          {T.tituloDetalle(inicial.cuenta_nombre)}
        </Link>
      </div>
    );
  }
  const comun = {
    volver: { cuenta: inicial.cuenta_nombre, cuentaId: inicial.cuenta_id },
    alCancelar: ficha,
    inicial,
  };
  if (accion === "CORREGIR") {
    return (
      <Formulario
        {...comun}
        titulo={F.tituloCorregir(inicial.cuenta_nombre)}
        modo={{
          tipo: "corregir",
          vigencia: textoVigencia(inicial.vigente_desde, inicial.vigente_hasta),
          revisionVista: inicial.revision_actual,
          calcular: efecto.mutateAsync,
          guardar: corregir.mutateAsync,
        }}
      />
    );
  }
  return (
    <Formulario
      {...comun}
      titulo={F.tituloEditar(inicial.cuenta_nombre)}
      // La mínima de una programada es la de su detalle, no la del panel de la cuenta.
      modo={{
        tipo: "editar",
        minima: inicial.fecha_minima!,
        revisionVista: inicial.revision_actual,
        guardar: editar.mutateAsync,
      }}
      fechaInicial={inicial.vigente_desde}
    />
  );
}

/** La pantalla es de `tarifas.editar` (la API lo exige por su cuenta). */
function ConPermiso({ children }: { children: ReactNode }) {
  const permisos = useYo().data?.permisos;
  if (permisos && !permisos.includes("tarifas.editar")) return <SinPermiso />;
  return children;
}

export function NuevaTarifaCuenta() {
  const { id = "" } = useParams();
  return (
    <ConPermiso>
      <AltaCuenta key={id} cuentaId={id} />
    </ConPermiso>
  );
}

export function NuevaTarifaGeneral() {
  return (
    <ConPermiso>
      <AltaGeneral />
    </ConPermiso>
  );
}

export function EditarTarifa() {
  const { id = "" } = useParams();
  return (
    <ConPermiso>
      <Cambio key={id} id={id} accion="EDITAR" />
    </ConPermiso>
  );
}

export function CorregirTarifa() {
  const { id = "" } = useParams();
  return (
    <ConPermiso>
      <Cambio key={id} id={id} accion="CORREGIR" />
    </ConPermiso>
  );
}
