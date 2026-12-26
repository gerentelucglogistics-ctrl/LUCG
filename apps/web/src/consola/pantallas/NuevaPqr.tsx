import {
  AreaTexto,
  Aviso,
  Boton,
  Campo,
  Esqueleto,
  GrupoOpciones,
  InsigniaEstado,
  Selector,
} from "@lucg/ui";
import { useEffect,useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, SinPermiso } from "../lib/componentes";
import {
  useCuentasAdmin,
  useEnvio,
  usePqrs,
  useRegistrarPqr,
  useResolver,
  useResponsablesPqr,
  useYo,
  type CanalPqr,
  type ClasePqr,
  type MotivoReclamo,
  type RelacionPqr,
} from "../lib/consultas";
import { useIntencion } from "../lib/clave";
import { ErrorApi } from "../lib/errores";
import { fechaHora, valorParaCampo, valorPesosValido } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  CANAL_PQR,
  CLASE_PQR,
  FALTAS_PQR,
  MOTIVO_RECLAMO,
  RELACION_PQR,
  TEXTO_ERROR,
  TEXTOS_NUEVA_PQR as T,
  TEXTOS_PQR,
  textoErrorPqr,
} from "../lib/textosPqr";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

// El navegador revisa faltas y formato (regla 5): las reglas, la cuenta del envío y el plazo son de la API.

/** Opción «Elige…» y «No es de ninguna cuenta»: valores de pantalla que nunca viajan. */
const ELIGE = "elige";
const NINGUNA = "ninguna";

/** Campos en el orden de la pantalla: el foco va al primero que falte. */
const CAMPOS = [
  "clase",
  "quePaso",
  "valor",
  "descripcion",
  "envio",
  "cuenta",
  "nombre",
  "quienEs",
  "telefono",
  "correo",
  "fecha",
  "canal",
  "responsable",
] as const;
type NombreCampo = (typeof CAMPOS)[number];
type Errores = Partial<Record<NombreCampo, string>>;

/** En qué campo cae un rechazo de la API, por el nombre que ella da o por el código. */
const CAMPO_DE_API: Record<string, NombreCampo> = {
  clase: "clase",
  motivo_reclamo: "quePaso",
  valor_declarado: "valor",
  descripcion: "descripcion",
  envio_id: "envio",
  cuenta_id: "cuenta",
  nombre: "nombre",
  relacion: "quienEs",
  telefono: "telefono",
  correo: "correo",
  recibida_en: "fecha",
  canal: "canal",
  responsable_id: "responsable",
  RECLAMO_SIN_ENVIO: "envio",
  ENVIO_INVALIDO: "envio",
  CUENTA_INVALIDA: "cuenta",
  RESPONSABLE_INVALIDO: "responsable",
};

const VACIO = {
  clase: "",
  quePaso: ELIGE,
  descripcion: "",
  cuenta: ELIGE,
  nombre: "",
  quienEs: ELIGE,
  telefono: "",
  correo: "",
  fecha: "",
  canal: ELIGE,
};

const opciones = (mapa: Record<string, string>) => [
  { valor: ELIGE, texto: T.elige },
  ...Object.entries(mapa).map(([valor, texto]) => ({ valor, texto })),
];
const OPCIONES_CLASE = Object.entries(CLASE_PQR).map(([valor, c]) => ({ valor, ...c }));

/** Hoy en Bogotá, en la forma de un `<input type="date">`. */
const hoyEnBogota = () => fechaHora(new Date().toISOString()).slice(0, 10);

/** Registrar una PQR (D-01, D-02). Los datos de la persona solo viajan en el cuerpo del POST (T-4.3-49). */
export default function NuevaPqr() {
  const navegar = useNavigate();
  const { params, conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const intencion = useIntencion();
  const registrar = useRegistrarPqr();
  const yo = useYo();
  const responsables = useResponsablesPqr();
  const cuentas = useCuentasAdmin(undefined, undefined);
  const pagina = useRef<HTMLDivElement>(null);

  const [datos, setDatos] = useState(VACIO);
  const [responsableElegido, setResponsable] = useState<string | null>(null);
  // `precarga` es lo que puso el envío `de`; solo eso se borra al quitarlo.
  const [valor, setValor] = useState<{ texto: string; precarga: string | null; de: string | null }>({
    texto: "",
    precarga: null,
    de: null,
  });
  const [errores, setErrores] = useState<Errores>({});
  const [fallo, setFallo] = useState<unknown>(null);
  const porEnfocar = useRef<NombreCampo | null>(null);

  const buscador = useBuscadorEnvio(params.get("envio") || null, () =>
    setErrores((antes) => ({ ...antes, envio: undefined })),
  );
  const { envioId } = buscador;
  const envio = useEnvio(envioId ?? undefined);
  const reclamo = datos.clase === "RECLAMO";
  const conValor = reclamo && (datos.quePaso === "PERDIDA" || datos.quePaso === "DANO");
  const responsable = responsableElegido ?? yo.data?.usuario ?? "";

  // Una vez por envío elegido: ni un refresco lo repite ni reemplaza lo que la persona escribió. Se ajusta al pintar.
  const d = envio.data;
  if (d && valor.de !== d.id) {
    if (valor.texto !== "") setValor({ ...valor, de: d.id });
    else {
      const precarga = valorParaCampo(d.valor_declarado ?? null);
      setValor({ texto: precarga, precarga, de: d.id });
    }
  }
  if (envioId === null && valor.de !== null) {
    setValor({ texto: valor.texto === valor.precarga ? "" : valor.texto, precarga: null, de: null });
  }

  // Después de pintar las faltas: con la pantalla ocupada los controles aún no admiten el foco.
  useEffect(() => {
    if (porEnfocar.current === null || registrar.isPending) return;
    const control = `[data-campo="${porEnfocar.current}"] :is(input, textarea, button)`;
    pagina.current?.querySelector<HTMLElement>(control)?.focus();
    porEnfocar.current = null;
  });

  function poner(campo: keyof typeof VACIO, texto: string) {
    setDatos((antes) => ({ ...antes, [campo]: texto }));
    setErrores((antes) => ({ ...antes, [campo]: undefined }));
  }

  function senalar(faltas: Errores) {
    setErrores(faltas);
    const primero = CAMPOS.find((c) => faltas[c]);
    porEnfocar.current = primero ?? null;
    return primero !== undefined;
  }

  function revisar(): Errores {
    const falta = (si: boolean, texto: string) => (si ? texto : undefined);
    return {
      clase: falta(datos.clase === "", FALTAS_PQR.clase),
      quePaso: falta(reclamo && datos.quePaso === ELIGE, FALTAS_PQR.quePaso),
      valor: falta(conValor && !valorPesosValido(valor.texto, valor.precarga ?? ""), FALTAS_PQR.valor),
      descripcion: falta(!datos.descripcion.trim(), FALTAS_PQR.descripcion),
      envio: falta(reclamo && envioId === null, FALTAS_PQR.envio),
      cuenta: falta(!reclamo && envioId === null && datos.cuenta === ELIGE, FALTAS_PQR.cuenta),
      nombre: falta(!datos.nombre.trim(), FALTAS_PQR.nombre),
      quienEs: falta(datos.quienEs === ELIGE, FALTAS_PQR.quienEs),
      telefono: falta(!datos.telefono.trim() && !datos.correo.trim(), FALTAS_PQR.contacto),
      fecha: !datos.fecha ? FALTAS_PQR.fecha : falta(datos.fecha > hoyEnBogota(), FALTAS_PQR.fechaFutura),
      canal: falta(datos.canal === ELIGE, FALTAS_PQR.canal),
    };
  }

  function enviar() {
    setFallo(null);
    if (senalar(revisar())) return;
    const cuerpo = {
      clase: datos.clase as ClasePqr,
      motivo_reclamo: reclamo ? (datos.quePaso as MotivoReclamo) : null,
      descripcion: datos.descripcion.trim(),
      valor_declarado: conValor && valor.texto !== "" ? valor.texto : null,
      envio_id: envioId,
      cuenta_id: envioId !== null || datos.cuenta === ELIGE || datos.cuenta === NINGUNA ? null : datos.cuenta,
      nombre: datos.nombre.trim(),
      relacion: datos.quienEs as RelacionPqr,
      telefono: datos.telefono.trim() || null,
      correo: datos.correo.trim() || null,
      recibida_en: datos.fecha,
      canal: datos.canal as CanalPqr,
      responsable_id: responsable,
    };
    registrar.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      {
        onSuccess: (pqr) =>
          navegar(`/consola/pqr/${pqr.id}${conCuenta}`, {
            replace: true,
            // El detalle arma con esto su aviso (`TEXTOS_NUEVA_PQR.exito`).
            state: { pqrRegistrada: { numero: pqr.numero, venceEn: pqr.plazo.vence_en } },
          }),
        onError: rechazado,
      },
    );
  }

  /** Cada rechazo junto a lo que hay que corregir; lo demás, sobre los botones. */
  function rechazado(e: unknown) {
    const api = e instanceof ErrorApi ? e : undefined;
    const deApi = api ? [api.message, ...Object.keys(api.campos)] : [];
    const nombre = deApi.find((n) => CAMPO_DE_API[n]);
    if (!api || !nombre) return setFallo(e);
    const texto = TEXTO_ERROR[api.message] ?? api.campos[nombre] ?? TEXTOS_PQR.falloRegistrar;
    senalar({ [CAMPO_DE_API[nombre]!]: texto });
  }

  if (responsables.error instanceof ErrorApi && responsables.error.status === 403) return <SinPermiso />;

  return (
    <div ref={pagina} className="flex max-w-2xl flex-col gap-6">
      <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
      {/* Mientras se envía no se cambia nada. */}
      <fieldset disabled={registrar.isPending} className="flex min-w-0 flex-col gap-6">
        <Seccion titulo={T.seccionQue}>
          <div data-campo="clase">
            <GrupoOpciones
              etiqueta={T.clase}
              opciones={OPCIONES_CLASE}
              valor={datos.clase}
              alCambiar={(v) => poner("clase", v)}
              error={errores.clase}
            />
          </div>
          {reclamo ? (
            <div data-campo="quePaso">
              <Selector
                etiqueta={T.quePaso}
                opciones={opciones(MOTIVO_RECLAMO)}
                valor={datos.quePaso}
                alCambiar={(v) => poner("quePaso", v)}
                error={errores.quePaso}
              />
            </div>
          ) : null}
          {conValor ? (
            <div data-campo="valor">
              <Campo
                etiqueta={T.valorDeclarado}
                ayuda={T.ayudaValorDeclarado}
                inputMode="numeric"
                autoComplete="off"
                value={valor.texto}
                error={errores.valor}
                onChange={(e) => {
                  setValor((antes) => ({ ...antes, texto: e.target.value }));
                  setErrores((antes) => ({ ...antes, valor: undefined }));
                }}
              />
            </div>
          ) : null}
          <div data-campo="descripcion">
            <AreaTexto
              etiqueta={T.descripcion}
              ayuda={T.ayudaDescripcion}
              maxLength={4000}
              value={datos.descripcion}
              error={errores.descripcion}
              onChange={(e) => poner("descripcion", e.target.value)}
            />
          </div>
        </Seccion>

        <Seccion titulo={reclamo ? T.seccionEnvio : T.envioOpcional}>
          <div data-campo="envio">
            <SeccionEnvio buscador={buscador} error={errores.envio} />
          </div>
          {envioId === null && !reclamo ? (
            <div data-campo="cuenta">
              <Selector
                etiqueta={T.cuenta}
                opciones={[
                  { valor: ELIGE, texto: T.elige },
                  { valor: NINGUNA, texto: T.ningunaCuenta },
                  ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
                ]}
                valor={datos.cuenta}
                alCambiar={(v) => poner("cuenta", v)}
                error={errores.cuenta}
              />
            </div>
          ) : null}
          {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
        </Seccion>

        <Seccion titulo={T.seccionQuien}>
          <div data-campo="nombre">
            <Campo
              etiqueta={T.nombre}
              maxLength={160}
              autoComplete="off"
              value={datos.nombre}
              error={errores.nombre}
              onChange={(e) => poner("nombre", e.target.value)}
            />
          </div>
          <div data-campo="quienEs">
            <Selector
              etiqueta={T.quienEs}
              opciones={opciones(RELACION_PQR)}
              valor={datos.quienEs}
              alCambiar={(v) => poner("quienEs", v)}
              error={errores.quienEs}
            />
          </div>
          <div data-campo="telefono">
            <Campo
              etiqueta={T.telefono}
              type="tel"
              ayuda={T.ayudaContacto}
              maxLength={40}
              autoComplete="off"
              value={datos.telefono}
              error={errores.telefono}
              onChange={(e) => poner("telefono", e.target.value)}
            />
          </div>
          <div data-campo="correo">
            <Campo
              etiqueta={T.correo}
              type="email"
              maxLength={254}
              autoComplete="off"
              value={datos.correo}
              error={errores.correo}
              onChange={(e) => {
                poner("correo", e.target.value);
                // La falta de contacto se señala en el teléfono y el correo también la resuelve.
                setErrores((antes) => ({ ...antes, telefono: undefined }));
              }}
            />
          </div>
        </Seccion>

        <Seccion titulo={T.seccionCuando}>
          <div data-campo="fecha">
            <Campo
              etiqueta={T.fecha}
              ayuda={T.ayudaFecha}
              type="date"
              max={hoyEnBogota()}
              value={datos.fecha}
              error={errores.fecha}
              onChange={(e) => poner("fecha", e.target.value)}
            />
          </div>
          <div data-campo="canal">
            <Selector
              etiqueta={T.canal}
              opciones={opciones(CANAL_PQR)}
              valor={datos.canal}
              alCambiar={(v) => poner("canal", v)}
              error={errores.canal}
            />
          </div>
          <div data-campo="responsable">
            <Selector
              etiqueta={T.responsable}
              opciones={(responsables.data ?? []).map((r) => ({ valor: r.id, texto: r.nombre }))}
              valor={responsable}
              alCambiar={(v) => {
                setResponsable(v);
                setErrores((antes) => ({ ...antes, responsable: undefined }));
              }}
              error={errores.responsable}
            />
          </div>
          {responsables.isError ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" onClick={() => void responsables.refetch()}>
                  Reintentar
                </Boton>
              }
            >
              No pudimos cargar los responsables.
            </Aviso>
          ) : null}
        </Seccion>
      </fieldset>

      {fallo !== null ? <Aviso tipo="error">{textoErrorPqr(fallo, TEXTOS_PQR.falloRegistrar)}</Aviso> : null}
      <div className="flex flex-col gap-2">
        <div className="flex flex-wrap gap-3">
          <Boton variante="secundario" onClick={() => navegar(`/consola/pqr${conCuenta}`)}>
            {T.volver}
          </Boton>
          <Boton
            ocupado={registrar.isPending}
            disabled={!enLinea || registrar.isPending || responsable === ""}
            onClick={enviar}
          >
            {T.registrar}
          </Boton>
        </div>
        <LineaSinConexion />
      </div>
    </div>
  );
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-4">
      <h2 className="font-display text-xl font-bold text-navy-900">{titulo}</h2>
      {children}
    </section>
  );
}

/** Envío elegido y su búsqueda, en todas las cuentas. Un único resultado queda elegido sin más pasos. */
function useBuscadorEnvio(inicial: string | null, alCambiar: () => void) {
  const [envioId, setEnvioId] = useState(inicial);
  const [texto, setTexto] = useState("");
  const [ref, setRef] = useState("");
  const resolucion = useResolver(ref, undefined, true);
  const unico = resolucion.data?.resultado === "ENCONTRADO" ? resolucion.data.candidatos[0]?.envio_id : undefined;

  function elegir(id: string | null) {
    setEnvioId(id);
    setRef("");
    setTexto("");
    alCambiar();
  }
  // Al pintar y no en un efecto: al vaciar `ref`, `unico` desaparece y no se repite.
  if (unico !== undefined) elegir(unico);

  function buscar(e: FormEvent) {
    e.preventDefault();
    const nueva = texto.trim();
    if (nueva === "") return;
    // La misma referencia otra vez (tras un fallo de red) vuelve a preguntar.
    if (nueva === ref) void resolucion.refetch();
    else setRef(nueva);
  }

  return { envioId, texto, setTexto, resolucion, buscar, elegir };
}

/** El envío de la PQR: elegido, avisa quién responde y qué PQR ya tiene; sin elegir, se busca. */
function SeccionEnvio({ buscador, error }: { buscador: ReturnType<typeof useBuscadorEnvio>; error?: string }) {
  const { envioId, texto, setTexto, resolucion, buscar, elegir } = buscador;
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const envio = useEnvio(envioId ?? undefined);
  const cuentas = useCuentasAdmin(undefined, undefined);
  const pqrs = usePqrs({ envio_id: envioId ?? undefined, estado: "sin_cerrar" }, { activo: envioId !== null });
  const cuentaDe = (id: string) => cuentas.data?.find((c) => c.id === id);

  const noEncontrado = (e: unknown) => e instanceof ErrorApi && e.status === 404;
  const falloBusqueda = (e: unknown) => (
    <Aviso tipo={noEncontrado(e) ? "info" : "error"}>{noEncontrado(e) ? T.envioNoEncontrado : T.falloBuscar}</Aviso>
  );

  if (envioId !== null) {
    const elegido = envio.data;
    const cuenta = elegido ? cuentaDe(elegido.cuenta_id) : undefined;
    // Al cambiar de envío la consulta conserva lo anterior: eso no habla de este.
    const abierta = pqrs.isPlaceholderData ? undefined : pqrs.data?.filas[0];
    return (
      <div className="flex flex-col gap-3">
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
            onClick={() => elegir(null)}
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
    <div className="flex flex-col gap-3">
      <form onSubmit={buscar} className="flex flex-col gap-3 md:flex-row md:items-end">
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
                onClick={() => elegir(c.envio_id)}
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
