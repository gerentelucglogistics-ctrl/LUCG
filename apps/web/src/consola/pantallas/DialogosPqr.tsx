import { AreaTexto, Aviso, Boton, Campo, Dialogo, Selector } from "@lucg/ui";
import { useState } from "react";
import { CamposClase, SeccionEnvio, SelectorCuenta } from "../lib/CamposPqr";
import { useIntencion } from "../lib/clave";
import { ErrorCuentas, LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  useCorregirPqr,
  useCuentasAdmin,
  useResponsablePqr,
  useResponsablesPqr,
  type ClasePqr,
  type MotivoReclamo,
  type PqrDetalle,
} from "../lib/consultas";
import { ELIGE, hoyEnBogota, llevaValor, NINGUNA, useBuscadorEnvio } from "../lib/datosPqr";
import { ErrorApi } from "../lib/errores";
import { valorParaCampo, valorPesosValido } from "../lib/formato";
import {
  FALTAS_PQR,
  TEXTO_ERROR,
  TEXTOS_CORRECCION_PQR as C,
  TEXTOS_NUEVA_PQR,
  TEXTOS_REAPERTURA_PQR,
  TEXTOS_RESPONSABLE_PQR as R,
  textoErrorPqr,
} from "../lib/textosPqr";

// Cambiar responsable y corregir datos (D-02, D-05). Se montan al abrir; cada uno manda la `version` que se está viendo
// y, si otra persona se adelantó, la ficha se recarga sola: lo que no se tocó la sigue y lo escrito se conserva. Las
// reglas, el plazo y los permisos son de la API (regla 5); la clave sale del cuerpo (regla 4).

type PropsDialogoPqr = {
  pqr: PqrDetalle;
  alCerrar: () => void;
  /** Con el texto de éxito para el detalle. */
  alHecho: (texto: string) => void;
};

export function DialogoResponsable({ pqr, alCerrar, alHecho }: PropsDialogoPqr) {
  const responsables = useResponsablesPqr();
  const cambiar = useResponsablePqr(pqr.id);
  const intencion = useIntencion();
  const [elegido, setElegido] = useState<string | null>(null);
  const responsable = elegido ?? pqr.responsable?.id ?? "";

  function guardar() {
    const cuerpo = { responsable_id: responsable, version: pqr.version };
    cambiar.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      { onSuccess: (p) => alHecho(R.exito(p.responsable?.nombre ?? "")) },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={R.titulo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={responsable !== ""}
          ocupado={cambiar.isPending}
          textoGuardar={R.confirmar}
          textoVolver={TEXTOS_NUEVA_PQR.volver}
        />
      }
    >
      <Selector
        etiqueta={R.responsable}
        opciones={(responsables.data ?? []).map((r) => ({ valor: r.id, texto: r.nombre }))}
        valor={responsable}
        alCambiar={setElegido}
        disabled={cambiar.isPending}
      />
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
      {cambiar.isError ? <Aviso tipo="error">{textoErrorPqr(cambiar.error, R.fallo)}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}

type Campos = "clase" | "quePaso" | "valor" | "envio" | "cuenta" | "fecha" | "motivo";
type Errores = Partial<Record<Campos, string>>;

/** En qué campo cae un rechazo de la API, por el nombre que ella da o por el código. */
const CAMPO_DE_API: Record<string, Campos> = {
  clase: "clase",
  motivo_reclamo: "quePaso",
  valor_declarado: "valor",
  envio_id: "envio",
  cuenta_id: "cuenta",
  fecha: "fecha",
  motivo: "motivo",
  RECLAMO_SIN_ENVIO: "envio",
  ENVIO_INVALIDO: "envio",
  CUENTA_INVALIDA: "cuenta",
  FECHA_FUTURA: "fecha",
  FECHA_ANTERIOR: "fecha",
};

/** El rechazo junto a su campo; `null` si no es de ninguno y va sobre los botones. */
function errorDeCampo(e: unknown): Errores | null {
  if (!(e instanceof ErrorApi)) return null;
  const nombre = [e.message, ...Object.keys(e.campos)].find((n) => CAMPO_DE_API[n]);
  if (!nombre) return null;
  return { [CAMPO_DE_API[nombre]!]: TEXTO_ERROR[e.message] ?? e.campos[nombre] };
}

export function DialogoCorregir({ pqr, alCerrar, alHecho }: PropsDialogoPqr) {
  const corregir = useCorregirPqr(pqr.id);
  const cuentas = useCuentasAdmin(undefined, undefined);
  const intencion = useIntencion();
  const reabierta = pqr.estado === "REABIERTA";
  const actual = {
    clase: pqr.clase as string,
    quePaso: pqr.motivo_reclamo ?? ELIGE,
    valor: valorParaCampo(pqr.valor_declarado),
    cuenta: pqr.cuenta_id ?? NINGUNA,
    // En una reabierta la fecha que manda el plazo, y la que se corrige, es la del recurso.
    fecha: reabierta ? pqr.inicio_plazo : pqr.recibida_en,
  };
  // Solo lo que la persona tocó; el resto se lee de la ficha, también cuando se recarga.
  const [editado, setEditado] = useState<Partial<typeof actual>>({});
  const datos = { ...actual, ...editado };
  const [motivo, setMotivo] = useState("");
  const [faltas, setFaltas] = useState<Errores>({});
  const buscador = useBuscadorEnvio(pqr.envio?.id ?? null, () => setFaltas((f) => ({ ...f, envio: undefined })));
  const { envioId } = buscador;
  const reclamo = datos.clase === "RECLAMO";
  const conValor = llevaValor(datos.clase, datos.quePaso);
  const deApi = corregir.isError ? errorDeCampo(corregir.error) : null;
  const errores: Errores = { ...faltas, ...deApi };

  function poner(campo: keyof typeof actual, texto: string) {
    setEditado((antes) => ({ ...antes, [campo]: texto }));
    setFaltas((antes) => ({ ...antes, [campo]: undefined }));
    // Un rechazo de la API deja de decirse al corregir su campo.
    if (deApi && campo in deApi) corregir.reset();
  }

  function guardar() {
    const falta = (si: boolean, texto: string) => (si ? texto : undefined);
    const nuevas: Errores = {
      quePaso: falta(reclamo && datos.quePaso === ELIGE, FALTAS_PQR.quePaso),
      valor: falta(conValor && !valorPesosValido(datos.valor, actual.valor), FALTAS_PQR.valor),
      envio: falta(reclamo && envioId === null, FALTAS_PQR.envio),
      fecha: !datos.fecha ? FALTAS_PQR.fecha : falta(datos.fecha > hoyEnBogota(), FALTAS_PQR.fechaFutura),
      motivo: falta(motivo.trim().length < 10, FALTAS_PQR.motivoCorto),
    };
    setFaltas(nuevas);
    corregir.reset();
    if (Object.values(nuevas).some(Boolean)) return;
    const cuerpo = {
      version: pqr.version,
      motivo: motivo.trim(),
      clase: datos.clase as ClasePqr,
      motivo_reclamo: reclamo ? (datos.quePaso as MotivoReclamo) : null,
      valor_declarado: conValor && datos.valor !== "" ? datos.valor : null,
      envio_id: envioId,
      cuenta_id: envioId !== null || datos.cuenta === NINGUNA ? null : datos.cuenta,
      fecha: datos.fecha,
    };
    corregir.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      { onSuccess: (p) => alHecho(C.exito(p.plazo.vence_en)) },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={C.titulo}
      descripcion={C.cuerpo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado
          ocupado={corregir.isPending}
          textoGuardar={C.confirmar}
          textoVolver={TEXTOS_NUEVA_PQR.volver}
        />
      }
    >
      <fieldset disabled={corregir.isPending} className="flex min-w-0 flex-col gap-4">
        <CamposClase
          clase={datos.clase}
          quePaso={datos.quePaso}
          valor={datos.valor}
          errores={errores}
          alClase={(v) => poner("clase", v)}
          alQuePaso={(v) => poner("quePaso", v)}
          alValor={(v) => poner("valor", v)}
        />
        <div className="flex flex-col gap-2">
          <p className="text-sm font-bold text-ink">
            {reclamo ? TEXTOS_NUEVA_PQR.seccionEnvio : TEXTOS_NUEVA_PQR.envioOpcional}
          </p>
          <SeccionEnvio buscador={buscador} error={errores.envio} excepto={pqr.id} />
        </div>
        {envioId === null && !reclamo ? (
          <SelectorCuenta
            cuentas={cuentas.data}
            valor={datos.cuenta}
            alCambiar={(v) => poner("cuenta", v)}
            error={errores.cuenta}
            conElige={false}
          />
        ) : null}
        {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
        <Campo
          etiqueta={reabierta ? TEXTOS_REAPERTURA_PQR.fecha : C.fecha}
          type="date"
          max={hoyEnBogota()}
          value={datos.fecha}
          error={errores.fecha}
          onChange={(e) => poner("fecha", e.target.value)}
        />
        <AreaTexto
          etiqueta={C.motivo}
          maxLength={1000}
          value={motivo}
          error={errores.motivo}
          onChange={(e) => {
            setMotivo(e.target.value);
            setFaltas((antes) => ({ ...antes, motivo: undefined }));
          }}
        />
      </fieldset>
      {corregir.isError && !deApi ? <Aviso tipo="error">{textoErrorPqr(corregir.error, C.fallo)}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}
