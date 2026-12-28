import { AreaTexto, Aviso, Boton, Campo, Dialogo, Selector } from "@lucg/ui";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useIntencion } from "../lib/clave";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  useAnotarCausa,
  useCausasCruce,
  useCorregirCausa,
  useMarcarErrorCorregido,
  useRegistrarInicio,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { hoyEnBogota } from "../lib/formato";
import {
  CAUSA_ERROR_PLATAFORMA,
  TEXTOS_DIALOGOS_CRUCE as D,
  textoErrorCruce,
  type DiferenciaCruce,
  type SituacionCruce,
} from "../lib/textosCruce";

// Anotar y corregir causas, marcar el error corregido y registrar el inicio (D-07, D-08, D-10). Se montan al abrir y
// trabajan sobre lo que se veía entonces; qué acción se ofrece lo decide la API con `acciones_permitidas` (regla 5) y
// la clave sale del cuerpo (regla 4). Las notas no van a registros ni a Sentry (T-4.4-43).

type PropsDialogoCruce = {
  cuenta: string;
  /**
   * Cerrar sin guardar. `aviso` llega cuando la API rechazó porque lo visto ya no vale (otra medición, otra persona):
   * la pantalla lo sigue mostrando; el cruce ya se está recargando.
   */
  alCerrar: (aviso?: string) => void;
  /** Guardado: el texto de éxito para la pantalla. */
  alHecho: (texto: string) => void;
};

/** Lo que se veía ya no vale: repetir daría el mismo rechazo. */
const YA_NO_VALE = [
  "DIA_MEDIDO_DE_NUEVO",
  "CAUSA_YA_ANOTADA",
  "CAUSA_YA_CORREGIDA",
  "SIN_ERROR_POR_CORREGIR",
  "DIFERENCIA_NO_ENCONTRADA",
  "CAUSA_NO_ENCONTRADA",
];

type NombreCampo = "causa" | "nota" | "motivo" | "dia";
type Faltas = Partial<Record<NombreCampo, string>>;

/** Rechazos de la API que van junto a su campo. */
const CAMPO_DE_CODIGO: Record<string, NombreCampo> = {
  CAUSA_INVALIDA: "causa",
  MOTIVO_REQUERIDO: "motivo",
  FECHA_FUTURA: "dia",
  FECHA_ANTERIOR: "dia",
  INICIO_SALTA_ERROR: "dia",
};

/** `Selector` no tiene texto para el valor vacío: este valor nunca viaja a la API. */
const ELIGE = "ELIGE";
const MINIMO = 10;
const MAXIMO = 1000;

const faltaDeTexto = (texto: string) => (texto.trim().length < MINIMO ? D.faltas.texto : undefined);

/** Faltas, rechazos de la API, foco en la primera falta y aviso de «ya no vale» de un diálogo. */
function useFormulario(
  mutacion: { error: unknown; isError: boolean; reset: () => void },
  fallo: string,
  visibles: readonly NombreCampo[],
) {
  const contenedor = useRef<HTMLFieldSetElement>(null);
  const porEnfocar = useRef<NombreCampo | null>(null);
  const [faltas, setFaltas] = useState<Faltas>({});
  useEffect(() => {
    if (porEnfocar.current === null) return;
    const control = `[data-campo="${porEnfocar.current}"] :is(input, textarea, button)`;
    contenedor.current?.querySelector<HTMLElement>(control)?.focus();
    porEnfocar.current = null;
  });

  const codigo = mutacion.error instanceof ErrorApi ? mutacion.error.message : "";
  const texto = mutacion.isError ? textoErrorCruce(mutacion.error, fallo) : undefined;
  const campo = CAMPO_DE_CODIGO[codigo];
  const delCampo = campo !== undefined && visibles.includes(campo) ? campo : undefined;

  // La referencia va aparte del resto: un objeto que la lleve no se puede leer al pintar.
  const formulario = {
    errores: { ...faltas, ...(delCampo ? { [delCampo]: texto } : {}) } as Faltas,
    /** Lo que no cae en un campo va sobre los botones. */
    general: delCampo ? undefined : texto,
    conflicto: YA_NO_VALE.includes(codigo) ? texto : undefined,
    /** `true` si no falta nada; las faltas van en el orden de los campos. */
    validar(nuevas: Faltas) {
      setFaltas(nuevas);
      mutacion.reset();
      porEnfocar.current = visibles.find((c) => nuevas[c]) ?? null;
      return porEnfocar.current === null;
    },
    tocar(tocado: NombreCampo) {
      setFaltas((antes) => ({ ...antes, [tocado]: undefined }));
      // Un rechazo de la API deja de decirse al corregir su campo.
      if (tocado === delCampo) mutacion.reset();
    },
  };
  return [formulario, contenedor] as const;
}

type Formulario = ReturnType<typeof useFormulario>[0];

function Marco({
  titulo,
  descripcion,
  textoGuardar,
  formulario,
  contenedor,
  ocupado,
  alGuardar,
  alCerrar,
  children,
}: {
  titulo: string;
  descripcion: string | undefined;
  textoGuardar: string;
  formulario: Formulario;
  contenedor: ReturnType<typeof useFormulario>[1];
  ocupado: boolean;
  alGuardar: () => void;
  alCerrar: PropsDialogoCruce["alCerrar"];
  children: ReactNode;
}) {
  const cerrar = () => alCerrar(formulario.conflicto);
  return (
    <Dialogo
      abierto
      alCambiarAbierto={(abierto) => (abierto ? undefined : cerrar())}
      titulo={titulo}
      descripcion={descripcion}
      pie={
        <PieFormulario
          alCerrar={cerrar}
          alGuardar={alGuardar}
          habilitado={formulario.conflicto === undefined}
          ocupado={ocupado}
          textoGuardar={textoGuardar}
          textoVolver={D.volver}
        />
      }
    >
      <fieldset ref={contenedor} disabled={ocupado} className="flex min-w-0 flex-col gap-4">
        {children}
      </fieldset>
      {formulario.general ? <Aviso tipo="error">{formulario.general}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}

function CampoTexto({
  nombre,
  etiqueta,
  valor,
  alCambiar,
  formulario,
}: {
  nombre: "nota" | "motivo";
  etiqueta: string;
  valor: string;
  alCambiar: (valor: string) => void;
  formulario: Formulario;
}) {
  return (
    <div data-campo={nombre}>
      <AreaTexto
        etiqueta={etiqueta}
        ayuda={D.ayuda}
        maxLength={MAXIMO}
        value={valor}
        error={formulario.errores[nombre]}
        onChange={(e) => {
          alCambiar(e.target.value);
          formulario.tocar(nombre);
        }}
      />
    </div>
  );
}

/** «Causa» y «Qué pasó»; las causas las da la API (regla 8). */
function CamposCausa({
  causa,
  nota,
  alCausa,
  alNota,
  formulario,
}: {
  causa: string;
  nota: string;
  alCausa: (causa: string) => void;
  alNota: (nota: string) => void;
  formulario: Formulario;
}) {
  const causas = useCausasCruce();
  return (
    <>
      <div data-campo="causa">
        <Selector
          etiqueta={D.causa}
          opciones={[
            { valor: ELIGE, texto: D.elige },
            ...(causas.data ?? []).map((c) => ({ valor: c.codigo, texto: c.nombre })),
          ]}
          valor={causa}
          error={formulario.errores.causa}
          alCambiar={(v) => {
            alCausa(v);
            formulario.tocar("causa");
          }}
        />
      </div>
      {causas.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void causas.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar las causas. Revisa la conexión y toca «Reintentar».
        </Aviso>
      ) : null}
      <CampoTexto nombre="nota" etiqueta={D.quePaso} valor={nota} alCambiar={alNota} formulario={formulario} />
      {causa === CAUSA_ERROR_PLATAFORMA ? <Aviso tipo="alerta">{D.avisoError}</Aviso> : null}
    </>
  );
}

/** Una diferencia o todas las sin causa del filtro que se está viendo. */
type ObjetivoAnotar =
  | { diferencia: DiferenciaCruce; lote?: never }
  | { lote: { cantidad: number; situacion?: SituacionCruce }; diferencia?: never };

export function DialogoAnotarCausa({
  cuenta,
  dia,
  medicionId,
  diferencia,
  lote,
  alCerrar,
  alHecho,
}: PropsDialogoCruce & { dia: string; medicionId: string } & ObjetivoAnotar) {
  const anotar = useAnotarCausa(cuenta, dia);
  const intencion = useIntencion();
  // La medición y el objetivo son los de cuando se abrió: si el día se mide de nuevo, la API no anota nada.
  const [visto] = useState(() => ({ medicionId, diferencia, lote }));
  const [causa, setCausa] = useState(ELIGE);
  const [nota, setNota] = useState("");
  const [formulario, contenedor] = useFormulario(anotar, D.anotar.fallo, ["causa", "nota"]);

  function guardar() {
    const falta = { causa: causa === ELIGE ? D.faltas.causa : undefined, nota: faltaDeTexto(nota) };
    if (!formulario.validar(falta)) return;
    const { diferencia: una, lote: varias } = visto;
    const cuerpo = {
      medicion_id: visto.medicionId,
      causa,
      nota: nota.trim(),
      ...(una
        ? { diferencia: { guia: una.guia, concepto: una.concepto, situacion: una.situacion } }
        : { filtro: { situacion: varias!.situacion } }),
    };
    // Con `mutateAsync`: el éxito se entrega aunque la recarga cambie lo que hay detrás del diálogo.
    anotar.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave }).then(
      (r) => alHecho(D.anotar.exito(r.cantidad)),
      () => undefined,
    );
  }

  return (
    <Marco
      titulo={D.anotar.titulo}
      descripcion={
        visto.diferencia
          ? D.anotar.deUna(visto.diferencia.guia, visto.diferencia.situacion)
          : D.anotar.aVarias(visto.lote!.cantidad)
      }
      textoGuardar={D.anotar.guardar}
      formulario={formulario}
      contenedor={contenedor}
      ocupado={anotar.isPending}
      alGuardar={guardar}
      alCerrar={alCerrar}
    >
      <CamposCausa causa={causa} nota={nota} alCausa={setCausa} alNota={setNota} formulario={formulario} />
    </Marco>
  );
}

export function DialogoCorregirCausa({
  cuenta,
  diferencia,
  alCerrar,
  alHecho,
}: PropsDialogoCruce & { diferencia: DiferenciaCruce }) {
  const corregir = useCorregirCausa(cuenta);
  const intencion = useIntencion();
  // La causa que se veía al abrir: si otra persona la corrigió, la API lo rechaza.
  const [anterior] = useState(() => diferencia.causa!);
  const [causa, setCausa] = useState(anterior.codigo);
  const [nota, setNota] = useState(anterior.nota);
  const [motivo, setMotivo] = useState("");
  const [formulario, contenedor] = useFormulario(corregir, D.corregir.fallo, ["causa", "nota", "motivo"]);

  function guardar() {
    const falta = {
      causa: causa === ELIGE ? D.faltas.causa : undefined,
      nota: faltaDeTexto(nota),
      motivo: faltaDeTexto(motivo),
    };
    if (!formulario.validar(falta)) return;
    const cuerpo = { causa, nota: nota.trim(), motivo: motivo.trim() };
    corregir.mutateAsync({ ...cuerpo, causaId: anterior.id, clave: intencion(cuerpo).clave }).then(
      () => alHecho(D.corregir.exito),
      () => undefined,
    );
  }

  return (
    <Marco
      titulo={D.corregir.titulo}
      descripcion={D.corregir.descripcion}
      textoGuardar={D.corregir.guardar}
      formulario={formulario}
      contenedor={contenedor}
      ocupado={corregir.isPending}
      alGuardar={guardar}
      alCerrar={alCerrar}
    >
      <CamposCausa causa={causa} nota={nota} alCausa={setCausa} alNota={setNota} formulario={formulario} />
      <CampoTexto
        nombre="motivo"
        etiqueta={D.corregir.motivo}
        valor={motivo}
        alCambiar={setMotivo}
        formulario={formulario}
      />
    </Marco>
  );
}

export function DialogoErrorCorregido({ cuenta, dia, alCerrar, alHecho }: PropsDialogoCruce & { dia: string }) {
  const marcar = useMarcarErrorCorregido(cuenta, dia);
  const intencion = useIntencion();
  const [nota, setNota] = useState("");
  const [formulario, contenedor] = useFormulario(marcar, D.errorCorregido.fallo, ["nota"]);

  function guardar() {
    if (!formulario.validar({ nota: faltaDeTexto(nota) })) return;
    const cuerpo = { nota: nota.trim() };
    marcar.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave }).then(
      () => alHecho(D.errorCorregido.exito),
      () => undefined,
    );
  }

  return (
    <Marco
      titulo={D.errorCorregido.titulo}
      descripcion={D.errorCorregido.descripcion}
      textoGuardar={D.errorCorregido.guardar}
      formulario={formulario}
      contenedor={contenedor}
      ocupado={marcar.isPending}
      alGuardar={guardar}
      alCerrar={alCerrar}
    >
      <CampoTexto
        nombre="nota"
        etiqueta={D.errorCorregido.queSeCorrigio}
        valor={nota}
        alCambiar={setNota}
        formulario={formulario}
      />
    </Marco>
  );
}

export function DialogoInicioCruce({
  cuenta,
  accion,
  inicio,
  alCerrar,
  alHecho,
}: PropsDialogoCruce & {
  /** La de `acciones_permitidas` del avance. */
  accion: "REGISTRAR_INICIO" | "CAMBIAR_INICIO";
  /** El inicio vigente del avance; `null` si no hay. */
  inicio: string | null;
}) {
  const registrar = useRegistrarInicio(cuenta);
  const intencion = useIntencion();
  const cambiar = accion === "CAMBIAR_INICIO";
  const [dia, setDia] = useState(cambiar ? (inicio ?? "") : "");
  const [motivo, setMotivo] = useState("");
  const [formulario, contenedor] = useFormulario(registrar, D.inicio.fallo, cambiar ? ["dia", "motivo"] : ["dia"]);
  const titulo = cambiar ? D.inicio.cambiar : D.inicio.registrar;

  function guardar() {
    const falta = {
      dia: !dia ? D.faltas.dia : dia > hoyEnBogota() ? D.faltas.diaFuturo : undefined,
      motivo: cambiar ? faltaDeTexto(motivo) : undefined,
    };
    if (!formulario.validar(falta)) return;
    const cuerpo = { dia, ...(cambiar ? { motivo: motivo.trim() } : {}) };
    registrar.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave }).then(
      (r) => alHecho(D.inicio.exito(r.dia)),
      () => undefined,
    );
  }

  return (
    <Marco
      titulo={titulo}
      descripcion={D.inicio.descripcion}
      textoGuardar={titulo}
      formulario={formulario}
      contenedor={contenedor}
      ocupado={registrar.isPending}
      alGuardar={guardar}
      alCerrar={alCerrar}
    >
      <div data-campo="dia">
        <Campo
          etiqueta={D.inicio.dia}
          type="date"
          max={hoyEnBogota()}
          value={dia}
          error={formulario.errores.dia}
          onChange={(e) => {
            setDia(e.target.value);
            formulario.tocar("dia");
          }}
        />
      </div>
      {cambiar ? (
        <CampoTexto
          nombre="motivo"
          etiqueta={D.inicio.motivo}
          valor={motivo}
          alCambiar={setMotivo}
          formulario={formulario}
        />
      ) : null}
    </Marco>
  );
}
