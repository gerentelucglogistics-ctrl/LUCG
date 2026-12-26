import { AreaTexto, Aviso, Boton, Campo, Selector } from "@lucg/ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, SinPermiso } from "../lib/componentes";
import {
  useCuentasAdmin,
  useEnvio,
  useRegistrarPqr,
  useResponsablesPqr,
  useYo,
  type CanalPqr,
  type ClasePqr,
  type MotivoReclamo,
  type RelacionPqr,
} from "../lib/consultas";
import { useIntencion } from "../lib/clave";
import { ELIGE, hoyEnBogota, llevaValor, NINGUNA, opciones, useBuscadorEnvio } from "../lib/datosPqr";
import { ErrorApi } from "../lib/errores";
import { valorParaCampo, valorPesosValido } from "../lib/formato";
import { CamposClase, SeccionEnvio, SelectorCuenta } from "../lib/CamposPqr";
import {
  CANAL_PQR,
  FALTAS_PQR,
  RELACION_PQR,
  TEXTO_ERROR,
  TEXTOS_NUEVA_PQR as T,
  TEXTOS_PQR,
  textoErrorPqr,
} from "../lib/textosPqr";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

// El navegador revisa faltas y formato (regla 5): las reglas, la cuenta del envío y el plazo son de la API.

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
  const conValor = llevaValor(datos.clase, datos.quePaso);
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
          <CamposClase
            clase={datos.clase}
            quePaso={datos.quePaso}
            valor={valor.texto}
            errores={errores}
            alClase={(v) => poner("clase", v)}
            alQuePaso={(v) => poner("quePaso", v)}
            alValor={(texto) => {
              setValor((antes) => ({ ...antes, texto }));
              setErrores((antes) => ({ ...antes, valor: undefined }));
            }}
          />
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
              <SelectorCuenta
                cuentas={cuentas.data}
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
