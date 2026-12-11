import { AreaTexto, Aviso, Boton, Campo, Dialogo, DialogoConfirmacion, Selector } from "@lucg/ui";
import { useRef, useState } from "react";
import { CampoFoto } from "../lib/CampoFoto";
import {
  useCorregirZona,
  useDesbloquear,
  useMotivosBloqueo,
  useRetener,
  useSubirFotoBloqueo,
  useZonaEnvio,
  useZonasBodega,
  type Zona,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { subirFotoComprimida } from "../lib/subirFoto";
import { codigoError, textoErrorBodega } from "../lib/textosBodega";
import { useEnLinea } from "../lib/useEnLinea";

// Diálogos de bodega (D-06, D-14, D-16, D-17), compartidos por clasificar, la ficha del envío, retenidos y el reporte
// del conteo. Solo recogen datos y muestran lo que responde la API: motivos, zona propuesta, si desbloquear exige zona y
// el alcance vienen de ella (regla 5). Cada apertura monta el contenido de nuevo: una `Idempotency-Key` por apertura,
// fija en los reintentos (regla 4).

type Retencion = Awaited<ReturnType<ReturnType<typeof useRetener>["mutateAsync"]>>;
type Desbloqueo = Awaited<ReturnType<ReturnType<typeof useDesbloquear>["mutateAsync"]>>;
type Correccion = Awaited<ReturnType<ReturnType<typeof useCorregirZona>["mutateAsync"]>>;

/** Código del catálogo `motivos_bloqueo` para un bulto que un conteo cerrado no encontró (D-10, regla 8). */
const MOTIVO_NO_UBICADO = "NO_UBICADO";
const MAX_TEXTO = 500;
const SIN_RED = "Retener, liberar y corregir la zona necesitan conexión.";

type PropsBase = { envioId: string; abierto: boolean; alCerrar: () => void };

/** Mensaje junto a un campo: el que la API puso en ese campo (422 de validación) o el de los códigos que le tocan. */
function errorDeCampo(fallo: unknown, campo: string, codigos: string[], texto: string): string | undefined {
  if (!(fallo instanceof ErrorApi)) return undefined;
  if (codigos.includes(fallo.message)) return texto;
  return fallo.campos[campo];
}

/** La hora del primer intento acompaña a la clave en los reintentos (regla 7, HI-01). */
function useHoraFija() {
  const hora = useRef<string | null>(null);
  return () => (hora.current ??= new Date().toISOString());
}

function opcionesZona(zonas: Zona[] | undefined) {
  return (zonas ?? []).map((z) => ({ valor: z.id, texto: z.nombre }));
}

function PieResultado({ alListo }: { alListo: () => void }) {
  return <Boton onClick={alListo}>Listo</Boton>;
}

// --- retener ---

export type PropsDialogoRetener = PropsBase & {
  /** Modo «No ubicado en conteo»: retiene solo ese bulto, con el conteo cerrado que no lo encontró (D-10). */
  bultoNoUbicado?: { bultoId: string; conteoId: string };
  /** Al tocar «Listo» tras retener, con el alcance que devolvió la API. */
  alRetenido: (r: Retencion) => void;
};

export function DialogoRetener(props: PropsDialogoRetener) {
  return props.abierto ? <ContenidoRetener {...props} /> : null;
}

function ContenidoRetener({ envioId, bultoNoUbicado, alCerrar, alRetenido }: PropsDialogoRetener) {
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  const hora = useHoraFija();
  const motivos = useMotivosBloqueo();
  const subirFoto = useSubirFotoBloqueo(envioId);
  const retener = useRetener();
  const [motivo, setMotivo] = useState("");
  const [observacion, setObservacion] = useState("");
  const [foto, setFoto] = useState<File | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecho, setHecho] = useState<Retencion | null>(null);
  const noUbicado = bultoNoUbicado !== undefined;
  const listo = noUbicado || motivo !== "";

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      const foto_id = await subirFotoComprimida(subirFoto, foto);
      const comun = { observacion: observacion.trim() || null, foto_id, hora_dispositivo: hora(), clave };
      const r = await retener.mutateAsync(
        noUbicado
          ? { ...comun, bulto_id: bultoNoUbicado.bultoId, conteo_id: bultoNoUbicado.conteoId, motivo: MOTIVO_NO_UBICADO }
          : { ...comun, envio_id: envioId, motivo },
      );
      setHecho(r);
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  // La API exige observación con ciertos motivos (422 junto al campo); el motivo inválido va junto al selector.
  const errorObservacion = errorDeCampo(fallo, "observacion", ["PAYLOAD_INVALIDO"], textoErrorBodega(fallo, ""));
  const errorMotivo = errorDeCampo(fallo, "motivo", ["MOTIVO_INVALIDO"], textoErrorBodega(fallo, ""));
  const errorGeneral =
    fallo !== null && !errorObservacion && !errorMotivo
      ? textoErrorBodega(fallo, "No pudimos retener. Revisa la conexión e inténtalo de nuevo.")
      : null;
  const terminar = () => (hecho ? alRetenido(hecho) : alCerrar());

  if (hecho) {
    return (
      <Dialogo abierto alCambiarAbierto={(a) => (a ? undefined : terminar())} titulo="Retenido" pie={<PieResultado alListo={terminar} />}>
        <Aviso tipo="ok">
          {noUbicado
            ? "El bulto quedó retenido como no ubicado en conteo."
            : `Se retuvieron ${hecho.retenidos} de ${hecho.total_bultos} bultos del envío.`}
        </Aviso>
      </Dialogo>
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={noUbicado ? "Retener bulto no ubicado" : "Retener envío"}
      descripcion={
        noUbicado
          ? "El bulto queda retenido en bodega hasta que el coordinador lo libere."
          : "Se retienen los bultos del envío que se pueden retener; no se asignan a ruta hasta liberarlos."
      }
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={ocupado} disabled={!listo || !enLinea || ocupado} onClick={() => void guardar()}>
            Retener
          </Boton>
        </>
      }
    >
      {noUbicado ? (
        <Campo etiqueta="Motivo" value="No ubicado en conteo" readOnly />
      ) : motivos.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void motivos.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar los motivos de retención.
        </Aviso>
      ) : (
        <Selector
          etiqueta="Motivo"
          valor={motivo}
          alCambiar={setMotivo}
          disabled={motivos.isPending}
          ayuda={motivos.isPending ? "Cargando motivos…" : undefined}
          error={errorMotivo}
          opciones={(motivos.data ?? []).map((m) => ({ valor: m.codigo, texto: m.nombre }))}
        />
      )}
      <AreaTexto
        etiqueta="Observación"
        value={observacion}
        maxLength={MAX_TEXTO}
        error={errorObservacion}
        onChange={(e) => setObservacion(e.target.value)}
      />
      <CampoFoto etiqueta="Foto (opcional)" foto={foto} alElegir={setFoto} />
      {!enLinea ? <Aviso tipo="alerta">{SIN_RED}</Aviso> : null}
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- desbloquear ---

export type PropsDialogoDesbloquear = PropsBase & {
  /** Liberar solo este bulto; sin él, todos los bultos retenidos del envío (D-17). */
  bultoId?: string;
  /** Al tocar «Listo» tras liberar, con lo que devolvió la API. */
  alDesbloqueado: (r: Desbloqueo) => void;
};

export function DialogoDesbloquear(props: PropsDialogoDesbloquear) {
  return props.abierto ? <ContenidoDesbloquear {...props} /> : null;
}

function ContenidoDesbloquear({ envioId, bultoId, alCerrar, alDesbloqueado }: PropsDialogoDesbloquear) {
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  const hora = useHoraFija();
  const zonaEnvio = useZonaEnvio(envioId);
  const zonas = useZonasBodega();
  const desbloquear = useDesbloquear();
  const [observacion, setObservacion] = useState("");
  // `null` = aún sin tocar: se muestra la zona propuesta por la API.
  const [zonaElegida, setZonaElegida] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecho, setHecho] = useState<Desbloqueo | null>(null);

  // La API dice si liberar exige zona; si respondió ZONA_REQUERIDA (el envío cambió entretanto), también se pide.
  const requiereZona = zonaEnvio.data?.requiere_zona === true || codigoError(fallo) === "ZONA_REQUERIDA";
  const zona = zonaElegida ?? zonaEnvio.data?.zona_propuesta?.id ?? "";
  const listo = observacion.trim() !== "" && (!requiereZona || zona !== "") && zonaEnvio.isSuccess;

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      setHecho(
        await desbloquear.mutateAsync({
          envio_id: envioId,
          bulto_id: bultoId ?? null,
          observacion: observacion.trim(),
          zona_id: requiereZona ? zona : null,
          hora_dispositivo: hora(),
          clave,
        }),
      );
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  const errorZona = errorDeCampo(fallo, "zona_id", ["ZONA_REQUERIDA", "ZONA_INVALIDA"], textoErrorBodega(fallo, ""));
  const errorObservacion = errorDeCampo(fallo, "observacion", [], "");
  const errorGeneral =
    fallo !== null && !errorZona && !errorObservacion
      ? textoErrorBodega(fallo, "No pudimos liberar. Revisa la conexión e inténtalo de nuevo.")
      : null;
  const terminar = () => (hecho ? alDesbloqueado(hecho) : alCerrar());

  if (hecho) {
    return (
      <Dialogo abierto alCambiarAbierto={(a) => (a ? undefined : terminar())} titulo="Liberado" pie={<PieResultado alListo={terminar} />}>
        <Aviso tipo="ok">
          {hecho.liberados === 1 ? "Se liberó 1 bulto." : `Se liberaron ${hecho.liberados} bultos.`}
          {hecho.zona ? ` Zona del envío: ${hecho.zona.nombre}.` : null}
        </Aviso>
        {hecho.omitidos_no_ubicado ? (
          <Aviso tipo="alerta">
            {hecho.omitidos_no_ubicado === 1
              ? "1 bulto sigue retenido como no ubicado en conteo: se libera desde Retenidos cuando aparezca."
              : `${hecho.omitidos_no_ubicado} bultos siguen retenidos como no ubicados en conteo: se liberan uno a uno desde Retenidos cuando aparezcan.`}
          </Aviso>
        ) : null}
      </Dialogo>
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={bultoId ? "Liberar bulto" : "Liberar envío"}
      descripcion="Los bultos retenidos vuelven a quedar disponibles para asignar a ruta."
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={ocupado} disabled={!listo || !enLinea || ocupado} onClick={() => void guardar()}>
            Liberar
          </Boton>
        </>
      }
    >
      {zonaEnvio.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void zonaEnvio.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos consultar la zona del envío.
        </Aviso>
      ) : null}
      {requiereZona ? (
        <Selector
          etiqueta="Zona"
          valor={zona}
          alCambiar={setZonaElegida}
          disabled={zonas.isPending}
          ayuda="El envío aún no tiene zona: confirma la propuesta o elige otra."
          error={errorZona}
          opciones={opcionesZona(zonas.data)}
        />
      ) : null}
      <AreaTexto
        etiqueta="Observación"
        ayuda="Obligatoria: qué se revisó antes de liberar."
        value={observacion}
        maxLength={MAX_TEXTO}
        error={errorObservacion}
        onChange={(e) => setObservacion(e.target.value)}
      />
      {!enLinea ? <Aviso tipo="alerta">{SIN_RED}</Aviso> : null}
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- corregir zona ---

export type PropsDialogoCorregirZona = PropsBase & {
  /** Basta el nombre: la ficha del envío trae la zona resumida (`ZonaRef`). */
  zonaActual: Pick<Zona, "nombre"> | null;
  /** Tras corregir, con la zona nueva que devolvió la API. */
  alCorregida: (r: Correccion) => void;
};

export function DialogoCorregirZona(props: PropsDialogoCorregirZona) {
  return props.abierto ? <ContenidoCorregirZona {...props} /> : null;
}

function ContenidoCorregirZona({ envioId, zonaActual, alCerrar, alCorregida }: PropsDialogoCorregirZona) {
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  const hora = useHoraFija();
  const zonas = useZonasBodega();
  const corregir = useCorregirZona();
  const [zona, setZona] = useState("");
  const [motivo, setMotivo] = useState("");
  const [confirmando, setConfirmando] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const listo = zona !== "" && motivo.trim() !== "";

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      alCorregida(
        await corregir.mutateAsync({ envio_id: envioId, zona_id: zona, motivo: motivo.trim(), hora_dispositivo: hora(), clave }),
      );
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  const errorZona = errorDeCampo(fallo, "zona_id", ["ZONA_INVALIDA", "ZONA_NO_CORREGIBLE"], textoErrorBodega(fallo, ""));
  const errorMotivo = errorDeCampo(fallo, "motivo", [], "");
  const errorGeneral =
    fallo !== null && !errorZona && !errorMotivo
      ? textoErrorBodega(fallo, "No pudimos corregir la zona. Revisa la conexión e inténtalo de nuevo.")
      : null;

  return (
    <>
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
        titulo="Corregir zona"
        descripcion={zonaActual ? `Zona actual: ${zonaActual.nombre}.` : "El envío aún no tiene zona."}
        pie={
          <>
            <Boton variante="secundario" onClick={alCerrar}>
              Cancelar
            </Boton>
            <Boton ocupado={ocupado} disabled={!listo || !enLinea || ocupado} onClick={() => setConfirmando(true)}>
              Corregir zona
            </Boton>
          </>
        }
      >
        <Selector
          etiqueta="Zona nueva"
          valor={zona}
          alCambiar={setZona}
          disabled={zonas.isPending}
          error={errorZona}
          opciones={opcionesZona(zonas.data)}
        />
        <AreaTexto
          etiqueta="Motivo"
          ayuda="Obligatorio: por qué cambia la zona."
          value={motivo}
          maxLength={MAX_TEXTO}
          error={errorMotivo}
          onChange={(e) => setMotivo(e.target.value)}
        />
        {!enLinea ? <Aviso tipo="alerta">{SIN_RED}</Aviso> : null}
        {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
      </Dialogo>
      <DialogoConfirmacion
        abierto={confirmando}
        alCambiarAbierto={setConfirmando}
        titulo="¿Cambiar la zona del envío?"
        cuerpo="Cambiar la zona del envío deja un registro de corrección."
        textoVolver="Volver"
        textoConfirmar="Cambiar zona"
        variante="principal"
        alConfirmar={() => void guardar()}
      />
    </>
  );
}
