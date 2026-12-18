import { AreaTexto, Aviso, Boton, Campo, Dialogo, DialogoConfirmacion, Selector } from "@lucg/ui";
import { useRef, useState } from "react";
import {
  useCambiarVehiculo,
  useConfirmarFaltante,
  useCrearHoja,
  useMover,
  useRegistrarRegreso,
  useRegistrarSalida,
  useRepartidores,
  useVehiculos,
  type Vehiculo,
} from "../lib/consultas";
import { useIntencion } from "../lib/clave";
import { ErrorApi } from "../lib/errores";
import { fechaCorta } from "../lib/formato";
import { TEXTO_MOTIVO_APTITUD, TEXTOS_CIERRE, textoErrorRutas, textoRuta } from "../lib/textosRutas";
import { useEnLinea } from "../lib/useEnLinea";

// Diálogos de la hoja de ruta (D-05, D-06, D-12, D-14..D-17). Solo recogen datos y muestran lo que responde la API:
// aptitud del vehículo y del conductor, avisos, el vehículo por defecto y si la hoja admite salida los decide ella
// (regla 5). Cada apertura monta el contenido de nuevo; la `Idempotency-Key` es del cuerpo (`useIntencion`): fija al
// reintentar los mismos datos y nueva si el operador los cambia, que es otra intención (regla 4).

type HojaCreada = Awaited<ReturnType<ReturnType<typeof useCrearHoja>["mutateAsync"]>>;
type HojaDetalle = Awaited<ReturnType<ReturnType<typeof useRegistrarSalida>["mutateAsync"]>>;
type Movimiento = Awaited<ReturnType<ReturnType<typeof useMover>["mutateAsync"]>>;
type AvisoDeHoja = HojaDetalle["avisos"][number];

const SIN_RED = "Crear, despachar y mover hojas de ruta necesitan conexión.";

/** La hora del primer intento acompaña a la clave en los reintentos (regla 7). */
function useHoraFija() {
  const hora = useRef<string | null>(null);
  return () => (hora.current ??= new Date().toISOString());
}

function codigo(fallo: unknown): string | undefined {
  return fallo instanceof ErrorApi ? fallo.message : undefined;
}

/** Motivos de un 409 VEHICULO_NO_APTO tal como los manda la API en `extra.motivos`. */
function motivosNoApto(fallo: unknown): string[] {
  if (!(fallo instanceof ErrorApi) || fallo.message !== "VEHICULO_NO_APTO") return [];
  const motivos = fallo.extra?.motivos;
  return Array.isArray(motivos) ? motivos.map(String) : [];
}

/** Rechazo por aptitud: cada motivo en su propia línea, con «Requisito legal» cuando lo es (PR-11, sin juicios). */
function AvisoNoApto({ motivos }: { motivos: string[] }) {
  return (
    <Aviso tipo="error">
      <p>{textoRuta("VEHICULO_NO_APTO")} Elige otro vehículo o actualiza sus documentos.</p>
      <ul className="mt-1 list-disc pl-5">
        {motivos.map((m) => (
          <li key={m}>{TEXTO_MOTIVO_APTITUD[m] ?? textoRuta(m)}</li>
        ))}
      </ul>
    </Aviso>
  );
}

/** Texto de un aviso de la hoja; ASIGNADOS_SIN_RECIBIR lleva la cantidad que da la API. */
function textoAviso(a: AvisoDeHoja): string {
  if (a.codigo === "ASIGNADOS_SIN_RECIBIR" && typeof a.cantidad === "number") {
    return a.cantidad === 1 ? "1 bulto asignado sin recibir" : `${a.cantidad} bultos asignados sin recibir`;
  }
  return textoRuta(a.codigo);
}

/** Avisos de la hoja que da la API (no bloquean); el detalle de la hoja los muestra en su cabecera. */
export function AvisosHoja({ avisos }: { avisos: AvisoDeHoja[] }) {
  if (avisos.length === 0) return null;
  return (
    <Aviso tipo="alerta">
      <ul className="flex flex-col gap-1">
        {avisos.map((a) => (
          <li key={a.codigo}>{textoAviso(a)}</li>
        ))}
      </ul>
    </Aviso>
  );
}

function opcionesVehiculo(vehiculos: Vehiculo[] | undefined) {
  return (vehiculos ?? []).map((v) => ({ valor: v.id, texto: `${v.placa} · ${v.tipo}` }));
}

function PieAccion({
  texto,
  listo,
  ocupado,
  alCancelar,
  alAceptar,
}: {
  texto: string;
  listo: boolean;
  ocupado: boolean;
  alCancelar: () => void;
  alAceptar: () => void;
}) {
  const enLinea = useEnLinea();
  return (
    <>
      <Boton variante="secundario" onClick={alCancelar}>
        Cancelar
      </Boton>
      <Boton ocupado={ocupado} disabled={!listo || !enLinea || ocupado} onClick={alAceptar}>
        {texto}
      </Boton>
    </>
  );
}

function SinRed() {
  return useEnLinea() ? null : <Aviso tipo="alerta">{SIN_RED}</Aviso>;
}

// --- nueva hoja ---

export type PropsDialogoNuevaHoja = {
  /** Fecha propuesta (AAAA-MM-DD): la de la lista, hoy en Bogotá por defecto. */
  fecha: string;
  abierto: boolean;
  alCerrar: () => void;
  /** Con el id de la hoja creada, o de la que ya existía si se elige abrirla. */
  alCrear: (id: string) => void;
};

export function DialogoNuevaHoja(props: PropsDialogoNuevaHoja) {
  return props.abierto ? <ContenidoNuevaHoja {...props} /> : null;
}

function ContenidoNuevaHoja({ fecha: fechaInicial, alCerrar, alCrear }: PropsDialogoNuevaHoja) {
  const intencion = useIntencion();
  const repartidores = useRepartidores();
  const vehiculos = useVehiculos({ estado: "activo" });
  const crear = useCrearHoja();
  const [repartidor, setRepartidor] = useState("");
  const [fecha, setFecha] = useState(fechaInicial);
  // `null` = sin tocar: se muestra el vehículo por defecto del repartidor y la API lo toma por su cuenta.
  const [vehiculoElegido, setVehiculoElegido] = useState<string | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecha, setHecha] = useState<HojaCreada | null>(null);

  const porDefecto = vehiculos.data?.find((v) =>
    v.conductores.some((c) => c.repartidor_id === repartidor && c.por_defecto),
  );
  const vehiculo = vehiculoElegido ?? porDefecto?.id ?? "";
  const listo = repartidor !== "" && fecha !== "";

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      const cuerpo = { repartidor_id: repartidor, fecha, vehiculo_id: vehiculoElegido };
      const r = await crear.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave });
      if (r.avisos.length > 0) setHecha(r);
      else alCrear(r.id);
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  function cambiarRepartidor(v: string) {
    setRepartidor(v);
    setVehiculoElegido(null);
    setFallo(null);
  }

  function cambiarVehiculo(v: string) {
    setVehiculoElegido(v);
    setFallo(null);
  }

  if (hecha) {
    return (
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCrear(hecha.id))}
        titulo={`Hoja ${hecha.numero} creada`}
        pie={<Boton onClick={() => alCrear(hecha.id)}>Abrir la hoja</Boton>}
      >
        <AvisosHoja avisos={hecha.avisos} />
      </Dialogo>
    );
  }

  const motivos = motivosNoApto(fallo);
  const idExistente = codigo(fallo) === "HOJA_YA_EXISTE" ? (fallo as ErrorApi).extra?.hoja_ruta_id : undefined;
  const existente = typeof idExistente === "string" ? idExistente : undefined;
  const errorRepartidor =
    codigo(fallo) === "REPARTIDOR_SIN_USUARIO" ? textoErrorRutas(fallo, "") : undefined;
  const errorVehiculo = codigo(fallo) === "SIN_VEHICULO_POR_DEFECTO" ? textoErrorRutas(fallo, "") : undefined;
  const errorFecha =
    codigo(fallo) === "FECHA_INVALIDA" ? textoErrorRutas(fallo, "") : fallo instanceof ErrorApi ? fallo.campos.fecha : undefined;
  const errorGeneral =
    fallo !== null && motivos.length === 0 && !existente && !errorRepartidor && !errorVehiculo && !errorFecha
      ? textoErrorRutas(fallo, "No pudimos crear la hoja. Revisa la conexión e inténtalo de nuevo.")
      : null;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Nueva hoja de ruta"
      descripcion="Una hoja por repartidor y fecha. Sin elegir vehículo se usa el vehículo por defecto del repartidor."
      pie={<PieAccion texto="Crear hoja" listo={listo} ocupado={ocupado} alCancelar={alCerrar} alAceptar={() => void guardar()} />}
    >
      {repartidores.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void repartidores.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar los repartidores.
        </Aviso>
      ) : (
        <Selector
          etiqueta="Repartidor"
          valor={repartidor}
          alCambiar={cambiarRepartidor}
          disabled={repartidores.isPending}
          ayuda={repartidores.isPending ? "Cargando repartidores…" : undefined}
          error={errorRepartidor}
          opciones={(repartidores.data ?? []).filter((r) => r.activo).map((r) => ({ valor: r.id, texto: r.nombre }))}
        />
      )}
      <Campo etiqueta="Fecha" type="date" value={fecha} error={errorFecha} onChange={(e) => setFecha(e.target.value)} />
      <Selector
        etiqueta="Vehículo"
        valor={vehiculo}
        alCambiar={cambiarVehiculo}
        disabled={vehiculos.isPending}
        ayuda={
          vehiculos.isPending
            ? "Cargando vehículos…"
            : vehiculoElegido === null && porDefecto
              ? "Vehículo por defecto del repartidor."
              : undefined
        }
        error={errorVehiculo}
        opciones={opcionesVehiculo(vehiculos.data)}
      />
      {motivos.length > 0 ? <AvisoNoApto motivos={motivos} /> : null}
      {existente ? (
        <Aviso
          tipo="info"
          accion={
            <Boton variante="secundario" onClick={() => alCrear(existente)}>
              Abrir la hoja existente
            </Boton>
          }
        >
          {textoRuta("HOJA_YA_EXISTE")}
        </Aviso>
      ) : null}
      <SinRed />
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- cambiar vehículo ---

/** Lo que estos diálogos leen de la hoja (`HojaOut` de la ficha). */
export type HojaDialogo = Pick<HojaDetalle, "id" | "numero" | "estado" | "vehiculo_id" | "vehiculo_placa" | "avisos">;

export type PropsDialogoCambiarVehiculo = { hoja: HojaDialogo; abierto: boolean; alCerrar: () => void };

export function DialogoCambiarVehiculo(props: PropsDialogoCambiarVehiculo) {
  return props.abierto ? <ContenidoCambiarVehiculo {...props} /> : null;
}

function ContenidoCambiarVehiculo({ hoja, alCerrar }: PropsDialogoCambiarVehiculo) {
  const intencion = useIntencion();
  const vehiculos = useVehiculos({ estado: "activo" });
  const cambiar = useCambiarVehiculo(hoja.id);
  const [vehiculo, setVehiculo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecha, setHecha] = useState<HojaDetalle | null>(null);
  // La hoja solo cambia de vehículo mientras está ABIERTA (D-06); la API lo vuelve a comprobar.
  const abierta = hoja.estado === "ABIERTA";
  const listo = abierta && vehiculo !== "" && vehiculo !== hoja.vehiculo_id;

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      const r = await cambiar.mutateAsync({ vehiculo_id: vehiculo, clave: intencion({ vehiculo_id: vehiculo }).clave });
      if (r.avisos.length > 0) setHecha(r);
      else alCerrar();
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  if (hecha) {
    return (
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
        titulo="Vehículo cambiado"
        pie={<Boton onClick={alCerrar}>Listo</Boton>}
      >
        <Aviso tipo="ok">{`La hoja ${hecha.numero} sale con el vehículo ${hecha.vehiculo_placa}.`}</Aviso>
        <AvisosHoja avisos={hecha.avisos} />
      </Dialogo>
    );
  }

  const motivos = motivosNoApto(fallo);
  const errorGeneral =
    fallo !== null && motivos.length === 0
      ? textoErrorRutas(fallo, "No pudimos cambiar el vehículo. Revisa la conexión e inténtalo de nuevo.")
      : null;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Cambiar vehículo"
      descripcion={`Vehículo actual: ${hoja.vehiculo_placa}.`}
      pie={<PieAccion texto="Cambiar vehículo" listo={listo} ocupado={ocupado} alCancelar={alCerrar} alAceptar={() => void guardar()} />}
    >
      {abierta ? (
        <Selector
          etiqueta="Vehículo nuevo"
          valor={vehiculo}
          alCambiar={(v) => {
            setVehiculo(v);
            setFallo(null);
          }}
          disabled={vehiculos.isPending}
          ayuda={vehiculos.isPending ? "Cargando vehículos…" : undefined}
          opciones={opcionesVehiculo(vehiculos.data?.filter((v) => v.id !== hoja.vehiculo_id))}
        />
      ) : (
        <Aviso tipo="info">{textoRuta("HOJA_NO_ABIERTA")} El vehículo ya no se puede cambiar.</Aviso>
      )}
      {motivos.length > 0 ? <AvisoNoApto motivos={motivos} /> : null}
      <SinRed />
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- registrar salida ---

export type PropsDialogoSalida = { hoja: HojaDialogo; abierto: boolean; alCerrar: () => void };

export function DialogoSalida(props: PropsDialogoSalida) {
  return props.abierto ? <ContenidoSalida {...props} /> : null;
}

/** Kilometraje escrito: vacío = no se manda; si no es un entero ≥ 0, `undefined` (formato del campo, no regla de negocio). */
function leerKm(texto: string): number | null | undefined {
  const limpio = texto.trim();
  if (limpio === "") return null;
  return /^\d+$/.test(limpio) ? Number(limpio) : undefined;
}

function ContenidoSalida({ hoja, alCerrar }: PropsDialogoSalida) {
  const intencion = useIntencion();
  const salida = useRegistrarSalida(hoja.id);
  const [km, setKm] = useState("");
  const [confirmando, setConfirmando] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecha, setHecha] = useState<HojaDetalle | null>(null);
  const kmLeido = leerKm(km);
  const listo = kmLeido !== undefined;

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      const cuerpo = kmLeido === null ? {} : { km: kmLeido };
      const { clave, hora } = intencion(cuerpo);
      setHecha(await salida.mutateAsync({ ...cuerpo, hora_dispositivo: hora, clave }));
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  if (hecha) {
    return (
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
        titulo="Salida registrada"
        pie={<Boton onClick={alCerrar}>Listo</Boton>}
      >
        <Aviso tipo="ok">{`La hoja ${hecha.numero} quedó en curso.`}</Aviso>
        <AvisosHoja avisos={hecha.avisos} />
      </Dialogo>
    );
  }

  const motivos = motivosNoApto(fallo);
  const errorKm = kmLeido === undefined ? "Escribe el kilometraje en números enteros, sin puntos." : fallo instanceof ErrorApi ? fallo.campos.km : undefined;
  const errorGeneral =
    fallo !== null && motivos.length === 0 && !errorKm
      ? textoErrorRutas(fallo, "No pudimos registrar la salida. Revisa la conexión e inténtalo de nuevo.")
      : null;

  return (
    <>
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
        titulo="Registrar salida"
        descripcion={`Hoja ${hoja.numero} · vehículo ${hoja.vehiculo_placa}. La hoja pasa a «En curso».`}
        pie={
          <PieAccion
            texto="Registrar salida"
            listo={listo}
            ocupado={ocupado}
            alCancelar={alCerrar}
            alAceptar={() => setConfirmando(true)}
          />
        }
      >
        <Campo
          etiqueta="Kilometraje (opcional)"
          inputMode="numeric"
          value={km}
          error={errorKm}
          onChange={(e) => setKm(e.target.value)}
        />
        <AvisosHoja avisos={hoja.avisos.filter((a) => a.codigo === "ASIGNADOS_SIN_RECIBIR")} />
        {motivos.length > 0 ? <AvisoNoApto motivos={motivos} /> : null}
        <SinRed />
        {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
      </Dialogo>
      <DialogoConfirmacion
        abierto={confirmando}
        alCambiarAbierto={setConfirmando}
        titulo="¿Registrar la salida?"
        cuerpo="Después de la salida no se puede cambiar el vehículo de la hoja."
        textoVolver="Volver"
        textoConfirmar="Registrar salida"
        variante="principal"
        alConfirmar={() => void guardar()}
      />
    </>
  );
}

// --- faltante (3.4, D-11) ---

const MAX_OBSERVACION = 500;
const SIN_OBSERVACION = "Escribe la observación: qué se buscó y con quién se habló. Es obligatoria.";

export type PropsDialogoFaltante = {
  hojaId: string;
  /** El bulto sin resolver tal como lo lista el cierre. */
  bulto: { bulto_id: string; guia: string; codigo_mostrado: string };
  abierto: boolean;
  alCerrar: () => void;
};

export function DialogoFaltante(props: PropsDialogoFaltante) {
  return props.abierto ? <ContenidoFaltante {...props} /> : null;
}

/**
 * El coordinador confirma el FALTANTE con observación obligatoria (T-3.4-57). Nada pasa a FALTANTE solo: la API exige
 * que el bulto siga en esta hoja y guarda al responsable (último custodio).
 */
function ContenidoFaltante({ hojaId, bulto, alCerrar }: PropsDialogoFaltante) {
  const intencion = useIntencion();
  const faltante = useConfirmarFaltante(hojaId);
  const [observacion, setObservacion] = useState("");
  const [sinObservacion, setSinObservacion] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecho, setHecho] = useState(false);

  async function guardar() {
    const texto = observacion.trim();
    if (texto === "") {
      setSinObservacion(true);
      return;
    }
    setOcupado(true);
    setFallo(null);
    try {
      const cuerpo = { bulto_id: bulto.bulto_id, observacion: texto };
      await faltante.mutateAsync({ ...cuerpo, clave: intencion(cuerpo).clave });
      setHecho(true);
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  if (hecho) {
    return (
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
        titulo="Faltante confirmado"
        pie={<Boton onClick={alCerrar}>Listo</Boton>}
      >
        <Aviso tipo="ok">{`El bulto ${bulto.codigo_mostrado} quedó como faltante.`}</Aviso>
      </Dialogo>
    );
  }

  const errorObservacion = sinObservacion
    ? SIN_OBSERVACION
    : fallo instanceof ErrorApi
      ? fallo.campos.observacion
      : undefined;
  const errorGeneral =
    fallo !== null && !errorObservacion
      ? textoErrorRutas(fallo, "No pudimos confirmar el faltante. Revisa la conexión e inténtalo de nuevo.")
      : null;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Marcar faltante"
      descripcion={`Bulto ${bulto.codigo_mostrado} de la guía ${bulto.guia}. El responsable es quien lo tuvo por última vez.`}
      pie={
        <PieAccion
          texto="Confirmar faltante"
          listo
          ocupado={ocupado}
          alCancelar={alCerrar}
          alAceptar={() => void guardar()}
        />
      }
    >
      <AreaTexto
        etiqueta="Observación"
        ayuda="Obligatoria: qué se buscó y con quién se habló."
        value={observacion}
        maxLength={MAX_OBSERVACION}
        error={errorObservacion}
        onChange={(e) => {
          setObservacion(e.target.value);
          setSinObservacion(false);
        }}
      />
      <SinRed />
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- regreso del vehículo (3.4, D-12, R34) ---

export type PropsDialogoRegreso = {
  hoja: Pick<HojaDetalle, "id" | "numero" | "vehiculo_placa">;
  /** Bultos asignados que el repartidor nunca recogió: la API los desasigna al registrar el regreso. */
  sinRecoger: number;
  abierto: boolean;
  alCerrar: () => void;
};

export function DialogoRegreso(props: PropsDialogoRegreso) {
  return props.abierto ? <ContenidoRegreso {...props} /> : null;
}

/** Espejo de la salida: kilometraje opcional; la API exige la hoja EN_CURSO, nada sin resolver y km ≥ el de la salida. */
function ContenidoRegreso({ hoja, sinRecoger, alCerrar }: PropsDialogoRegreso) {
  const intencion = useIntencion();
  const regreso = useRegistrarRegreso(hoja.id);
  const [km, setKm] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecha, setHecha] = useState<HojaDetalle | null>(null);
  const kmLeido = leerKm(km);

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      const cuerpo = kmLeido === null ? {} : { km: kmLeido };
      const { clave, hora } = intencion(cuerpo);
      setHecha(await regreso.mutateAsync({ ...cuerpo, hora_dispositivo: hora, clave }));
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  if (hecha) {
    return (
      <Dialogo
        abierto
        alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
        titulo="Regreso registrado"
        pie={<Boton onClick={alCerrar}>Listo</Boton>}
      >
        <Aviso tipo="ok">{TEXTOS_CIERRE.regresoRegistrado}</Aviso>
      </Dialogo>
    );
  }

  const errorKm =
    kmLeido === undefined
      ? "Escribe el kilometraje en números enteros, sin puntos."
      : codigo(fallo) === "KM_REGRESO_INVALIDO"
        ? textoErrorRutas(fallo, "")
        : fallo instanceof ErrorApi
          ? fallo.campos.km
          : undefined;
  const errorGeneral =
    fallo !== null && !errorKm
      ? textoErrorRutas(fallo, "No pudimos registrar el regreso. Revisa la conexión e inténtalo de nuevo.")
      : null;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Registrar regreso"
      descripcion={`Hoja ${hoja.numero} · vehículo ${hoja.vehiculo_placa}. La hoja pasa a «Cerrada».`}
      pie={
        <PieAccion
          texto="Registrar regreso"
          listo={kmLeido !== undefined}
          ocupado={ocupado}
          alCancelar={alCerrar}
          alAceptar={() => void guardar()}
        />
      }
    >
      <Campo
        etiqueta="Kilometraje (opcional)"
        inputMode="numeric"
        value={km}
        error={errorKm}
        onChange={(e) => setKm(e.target.value)}
      />
      {sinRecoger > 0 ? (
        <Aviso tipo="info">
          {sinRecoger === 1
            ? "1 bulto asignado sin recoger se desasigna y queda disponible en bodega."
            : `${sinRecoger} bultos asignados sin recoger se desasignan y quedan disponibles en bodega.`}
        </Aviso>
      ) : null}
      <SinRed />
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

// --- mover ---

export type PropsDialogoMover = {
  /** Hoja a la que llega el bulto. */
  hojaId: string;
  bultoId: string;
  /** La hoja en la que está hoy, según la API. */
  otraHoja: { repartidor_nombre: string; fecha: string };
  abierto: boolean;
  alCerrar: () => void;
  alMover: (r: Movimiento) => void;
};

export function DialogoMover(props: PropsDialogoMover) {
  return props.abierto ? <ContenidoMover {...props} /> : null;
}

function ContenidoMover({ hojaId, bultoId, otraHoja, alCerrar, alMover }: PropsDialogoMover) {
  const [clave] = useState(() => crypto.randomUUID());
  const hora = useHoraFija();
  const mover = useMover(hojaId);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    try {
      alMover(await mover.mutateAsync({ bulto_id: bultoId, confirma: true, hora_dispositivo: hora(), clave }));
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Mover bulto"
      descripcion={`Está en la hoja de ${otraHoja.repartidor_nombre} del ${fechaCorta(otraHoja.fecha)}. ¿Moverlo a esta hoja?`}
      pie={<PieAccion texto="Mover a esta hoja" listo ocupado={ocupado} alCancelar={alCerrar} alAceptar={() => void guardar()} />}
    >
      <SinRed />
      {fallo !== null ? (
        <Aviso tipo="error">{textoErrorRutas(fallo, "No pudimos mover el bulto. Revisa la conexión e inténtalo de nuevo.")}</Aviso>
      ) : null}
    </Dialogo>
  );
}
