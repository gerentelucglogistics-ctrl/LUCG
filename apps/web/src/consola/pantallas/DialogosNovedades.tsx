import type { components } from "@lucg/api-client";
import { AreaTexto, Aviso, Boton, Campo, Dialogo } from "@lucg/ui";
import { useState, type ReactNode } from "react";
import { useIntencion } from "../lib/clave";
import { useDecidirNovedad, type DecisionNovedad } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { TEXTOS_NOVEDADES as T, textoErrorNovedades, ventanaDelRechazo } from "../lib/textosNovedades";
import { useEnLinea } from "../lib/useEnLinea";

// Decisiones del coordinador sobre una novedad (D-06, D-08, D-15). Los diálogos solo recogen datos y muestran lo que
// responde la API: si la decisión procede, el rango de la fecha acordada y el agotado los valida ella (regla 5). Cada
// apertura monta el contenido de nuevo; la `Idempotency-Key` sale del cuerpo (`useIntencion`): fija al reintentar los
// mismos datos y nueva si el coordinador los cambia (regla 4).

export type NovedadDialogo = Pick<components["schemas"]["NovedadOut"], "envio_id" | "guia">;

export type PropsDialogoNovedad = {
  novedad: NovedadDialogo;
  abierto: boolean;
  alCerrar: () => void;
  /** Con el texto de éxito para la lista. */
  alDecidir: (texto: string) => void;
};

type Cuerpo = { motivo?: string; fecha_acordada?: string };

type PropsContenido = PropsDialogoNovedad & {
  decision: DecisionNovedad;
  descripcion: string;
  /** El cuerpo que va a la API, o el error local de un campo vacío (formato, no regla de negocio). */
  cuerpo: () => Cuerpo | { falta: string };
  /**
   * Los campos del diálogo con el error de la API o el local ya resuelto para cada uno, y el último día de la ventana
   * que dio la API al rechazar una fecha (FECHA_FUERA_DE_VENTANA), para limitar el selector de fecha.
   */
  campos?: (errores: { motivo?: string; fecha?: string; ventanaVence?: string }) => ReactNode;
  listo: boolean;
};

function ContenidoDecision({ novedad, alCerrar, alDecidir, decision, descripcion, cuerpo, campos, listo }: PropsContenido) {
  const intencion = useIntencion();
  const decidir = useDecidirNovedad();
  const enLinea = useEnLinea();
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [falta, setFalta] = useState<string | null>(null);
  // Se conserva después de un rechazo: el selector sigue limitado aunque el siguiente intento borre el error.
  const [ventanaVence, setVentanaVence] = useState<string | undefined>(undefined);

  async function guardar() {
    const c = cuerpo();
    if ("falta" in c) {
      setFalta(c.falta);
      return;
    }
    setFalta(null);
    setOcupado(true);
    setFallo(null);
    try {
      const datos = { envio_id: novedad.envio_id, decision, ...c };
      await decidir.mutateAsync({ ...datos, clave: intencion(datos).clave });
      alDecidir(T.exito[decision](novedad.guia));
    } catch (e) {
      setFallo(e);
      const vence = ventanaDelRechazo(e);
      if (vence) setVentanaVence(vence);
    } finally {
      setOcupado(false);
    }
  }

  const api = fallo instanceof ErrorApi ? fallo : undefined;
  const errorFecha =
    api?.message === "FECHA_ACORDADA_INVALIDA" || api?.message === "FECHA_FUERA_DE_VENTANA"
      ? textoErrorNovedades(api)
      : api?.campos.fecha_acordada;
  const errorMotivo = falta ?? api?.campos.motivo;
  const errorGeneral = fallo !== null && !errorFecha && !errorMotivo ? textoErrorNovedades(fallo) : null;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={T.acciones[decision]}
      descripcion={descripcion}
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={ocupado} disabled={!listo || !enLinea || ocupado} onClick={() => void guardar()}>
            {T.acciones[decision]}
          </Boton>
        </>
      }
    >
      {campos?.({ motivo: errorMotivo, fecha: errorFecha, ventanaVence })}
      {enLinea ? null : <Aviso tipo="alerta">{T.sinRed}</Aviso>}
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- reintentar ---

export function DialogoReintentar(props: PropsDialogoNovedad) {
  return props.abierto ? (
    <ContenidoDecision
      {...props}
      decision="REINTENTAR"
      descripcion={T.dialogos.reintentarDescripcion(props.novedad.guia)}
      cuerpo={() => ({})}
      listo
    />
  ) : null;
}

// --- intento extra ---

export function DialogoIntentoExtra(props: PropsDialogoNovedad) {
  return props.abierto ? <ContenidoIntentoExtra {...props} /> : null;
}

function ContenidoIntentoExtra(props: PropsDialogoNovedad) {
  const [motivo, setMotivo] = useState("");
  return (
    <ContenidoDecision
      {...props}
      decision="INTENTO_EXTRA"
      descripcion={T.dialogos.extraDescripcion(props.novedad.guia)}
      cuerpo={() => (motivo.trim() === "" ? { falta: T.dialogos.motivoFalta } : { motivo: motivo.trim() })}
      listo
      campos={({ motivo: error }) => (
        <AreaTexto
          etiqueta={T.dialogos.motivo}
          ayuda={T.dialogos.motivoAyuda}
          maxLength={500}
          value={motivo}
          error={error}
          onChange={(e) => setMotivo(e.target.value)}
        />
      )}
    />
  );
}

// --- reprogramar ---

export function DialogoReprogramar(props: PropsDialogoNovedad) {
  return props.abierto ? <ContenidoReprogramar {...props} /> : null;
}

function ContenidoReprogramar(props: PropsDialogoNovedad) {
  const [fecha, setFecha] = useState("");
  return (
    <ContenidoDecision
      {...props}
      decision="REPROGRAMAR"
      descripcion={T.dialogos.reprogramarDescripcion(props.novedad.guia)}
      cuerpo={() => ({ fecha_acordada: fecha })}
      listo={fecha !== ""}
      campos={({ fecha: error, ventanaVence }) => (
        <Campo
          etiqueta={T.dialogos.fecha}
          type="date"
          ayuda={T.dialogos.fechaAyuda}
          // Solo con el dato del rechazo (WR-03): el último día que la API dijo que admite. No se usa el `ventana_vence`
          // de la fila: con un intento extra sin usar la API admite fechas después de la ventana (regla 5).
          max={ventanaVence}
          value={fecha}
          error={error}
          onChange={(e) => setFecha(e.target.value)}
        />
      )}
    />
  );
}
