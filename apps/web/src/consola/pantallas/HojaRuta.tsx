import { Aviso, Boton, Campo, DialogoConfirmacion, EstadoLista, Pestanas, Tabla, Tarjeta, type ColumnaTabla } from "@lucg/ui";
import { Camera, CameraOff, TriangleAlert } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Camara } from "../lib/Camara";
import { BotonImprimir, EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import {
  useAsignar,
  useDesasignar,
  useHoja,
  useLeerParaAsignar,
  useMotivosBloqueo,
  useResumenConflictos,
  useYo,
  type EstadoHoja,
} from "../lib/consultas";
import { fechaCorta, fechaHora, pesos } from "../lib/formato";
import { senalLectura } from "../lib/senal";
import { ENLACE } from "../lib/textos";
import { TEXTOS_CONFLICTOS } from "../lib/textosConflictos";
import { textoEstadoOperativo } from "../lib/textosBodega";
import {
  TEXTO_AVISO_ASIGNACION,
  TEXTO_RESULTADO_ASIGNACION,
  textoErrorRutas,
  textoIntentosAgotados,
} from "../lib/textosRutas";
import { TEXTOS_PLAZO } from "../lib/textosOperacion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { CierreRuta } from "./CierreRuta";
import { AvisosHoja, DialogoCambiarVehiculo, DialogoMover, DialogoSalida } from "./DialogosRutas";
import { PlazoEntrega } from "./Envio";

// Detalle de la hoja de ruta (R40, D-06, D-07, D-09..D-14, D-17). Se arma solo por escaneo: la API identifica el bulto,
// dice si se puede asignar, calcula los avisos (zona, vencimiento, capacidad, otra hoja) y las cifras «N de M»; la
// pantalla muestra y, si la lectura es ASIGNABLE, asigna sola con la clave fijada al leer (reglas 4 y 5).

type Hoja = NonNullable<ReturnType<typeof useHoja>["data"]>;
type BultoHoja = Hoja["asignados"][number];
type LecturaOut = Awaited<ReturnType<ReturnType<typeof useLeerParaAsignar>["mutateAsync"]>>;
type Asignado = Awaited<ReturnType<ReturnType<typeof useAsignar>["mutateAsync"]>>;
/** Lo leído con su `Idempotency-Key` y la hora del dispositivo: se fijan al leer y se reusan al reintentar (reglas 4 y 7). */
type Lectura = { codigo: string; clave: string; hora: string };

const TEXTO_ESTADO: Record<EstadoHoja, string> = { ABIERTA: "Abierta", EN_CURSO: "En curso", CERRADA: "Cerrada" };

const SIN_RED = "Asignar bultos necesita conexión. Las lecturas no se guardan sin red: espera a que vuelva.";
const FALLO_LECTURA = "No pudimos consultar el código. Revisa la conexión y toca «Reintentar».";
const FALLO_ASIGNAR = "No pudimos asignar el bulto. Revisa la conexión y toca «Reintentar».";
const FALLO_DESASIGNAR = "No pudimos desasignar el bulto. Revisa la conexión e inténtalo de nuevo.";

// Mapa estático para Tailwind: el color va solo en el borde izquierdo de 4 px (lucg-ui).
const BORDE: Record<LecturaOut["resultado"], string> = {
  ASIGNABLE: "border-l-estado-info",
  EN_ESTA_HOJA: "border-l-estado-info",
  EN_OTRA_HOJA: "border-l-estado-alerta",
  RETENIDO: "border-l-estado-alerta",
  AMBIGUO: "border-l-estado-alerta",
  LEER_CODIGO_BULTO: "border-l-estado-alerta",
  AGOTADO: "border-l-estado-alerta",
  POR_DEVOLVER: "border-l-estado-alerta",
  INTENTOS_AGOTADOS: "border-l-estado-error",
  EN_PODER_REPARTIDOR: "border-l-estado-error",
  NO_ASIGNABLE: "border-l-estado-error",
  NO_ENCONTRADO: "border-l-estado-error",
};

export function HojaRuta() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = useHoja(id);
  // «Volver» abre la lista en la fecha de la hoja, no en la de hoy.
  const fecha = consulta.data?.fecha;
  const query = [conCuenta.slice(1), fecha ? `fecha=${fecha}` : ""].filter(Boolean).join("&");
  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/rutas/hojas${query ? `?${query}` : ""}`} className={ENLACE}>
        Volver a las hojas de ruta
      </Link>
      <EstadoConsulta consulta={consulta} queCargar="la hoja de ruta" forma="tarjetas">
        {(hoja) => <FichaHoja hoja={hoja} />}
      </EstadoConsulta>
    </div>
  );
}

function FichaHoja({ hoja }: { hoja: Hoja }) {
  const permisos = useYo().data?.permisos ?? [];
  // Con la hoja EN_CURSO se sigue asignando (recarga, D-17); una hoja cerrada ya no admite bultos.
  const conLector = permisos.includes("hojas_ruta.asignar") && hoja.estado !== "CERRADA";
  // El cierre (D-09..D-14) empieza con la salida; con la hoja CERRADA queda para retornar faltantes y legalizar.
  const conCierre = permisos.includes("hojas_ruta.cierre") && hoja.estado !== "ABIERTA";
  return (
    <div className="flex flex-col gap-4">
      <Cabecera hoja={hoja} permisos={permisos} />
      {conLector ? <AsignarPorEscaneo hoja={hoja} puedeImprimir={permisos.includes("etiquetas.imprimir")} /> : null}
      {hoja.estado === "CERRADA" ? <Aviso tipo="info">La hoja de ruta está cerrada: no admite más bultos.</Aviso> : null}
      {conCierre ? <CierreRuta hoja={hoja} permisos={permisos} /> : null}
      <BultosHoja hoja={hoja} puedeDesasignar={permisos.includes("hojas_ruta.asignar")} />
    </div>
  );
}

// --- cabecera ---

function Cabecera({ hoja, permisos }: { hoja: Hoja; permisos: string[] }) {
  const enLinea = useEnLinea();
  const [dialogo, setDialogo] = useState<"vehiculo" | "salida" | null>(null);
  // Cambiar vehículo y registrar salida solo con la hoja ABIERTA (D-06, D-17); la API lo vuelve a comprobar.
  const abierta = hoja.estado === "ABIERTA";
  const puedeVehiculo = abierta && permisos.includes("hojas_ruta.crear");
  const puedeSalida = abierta && permisos.includes("hojas_ruta.salida");
  const cerrar = () => setDialogo(null);

  return (
    <div className="flex flex-col gap-3">
      <h1 className="font-display text-2xl font-bold text-navy-900">Hoja de ruta N.º {hoja.numero}</h1>
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Dato etiqueta="Repartidor" valor={hoja.repartidor_nombre} />
        <Dato etiqueta="Fecha" valor={fechaCorta(hoja.fecha)} />
        <Dato etiqueta="Vehículo" valor={`${hoja.vehiculo_placa} · capacidad ${hoja.capacidad} bultos`} />
        <Dato etiqueta="Estado" valor={TEXTO_ESTADO[hoja.estado] ?? hoja.estado} />
        <Dato
          etiqueta="Salida"
          valor={
            hoja.salida_en
              ? `${fechaHora(hoja.salida_en)}${hoja.salida_km != null ? ` · ${hoja.salida_km} km` : ""}`
              : "Sin salida registrada"
          }
        />
        {hoja.regreso_en ? <Dato etiqueta="Regreso" valor={textoRegreso(hoja)} /> : null}
        {/* Efectivo cobrado que el repartidor aún no legaliza (D-16, D-24): lo suma la API; null = sin permiso. */}
        {hoja.recaudo_en_poder != null ? (
          <Dato etiqueta="Recaudo en efectivo en poder" valor={pesos(hoja.recaudo_en_poder)} />
        ) : null}
        {/* D-14: lo pendiente de todas sus hojas, también de días anteriores; lo calcula la API (regla 5). */}
        {permisos.includes("recaudo.ver") && hoja.recaudo_en_poder_repartidor != null ? (
          <Dato
            etiqueta="En poder del repartidor (todas sus hojas)"
            valor={pesos(hoja.recaudo_en_poder_repartidor)}
          />
        ) : null}
      </dl>
      <AvisosHoja avisos={hoja.avisos} />
      <ConflictosHoja hojaId={hoja.id} habilitado={permisos.includes("conflictos.ver")} />
      {puedeVehiculo || puedeSalida ? (
        <div className="flex flex-wrap gap-3">
          {puedeSalida ? (
            <Boton disabled={!enLinea} onClick={() => setDialogo("salida")}>
              Registrar salida
            </Boton>
          ) : null}
          {puedeVehiculo ? (
            <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("vehiculo")}>
              Cambiar vehículo
            </Boton>
          ) : null}
        </div>
      ) : null}
      <DialogoCambiarVehiculo hoja={hoja} abierto={dialogo === "vehiculo"} alCerrar={cerrar} />
      <DialogoSalida hoja={hoja} abierto={dialogo === "salida"} alCerrar={cerrar} />
    </div>
  );
}

/**
 * «N conflictos» abiertos de la hoja con enlace a la bandeja filtrada (D-04). Sin `conflictos.ver` no se pide el resumen
 * (la API respondería 403, T-3.5-41); con 0 no se muestra nada. El cierre de ruta no cambia (ADR-034 §12).
 */
function ConflictosHoja({ hojaId, habilitado }: { hojaId: string; habilitado: boolean }) {
  const { conCuenta } = useParamsUrl();
  const abiertos = useResumenConflictos({ hoja_ruta_id: hojaId }, habilitado).data?.abiertos ?? 0;
  if (!habilitado || abiertos === 0) return null;
  const cuenta = conCuenta ? `&${conCuenta.slice(1)}` : "";
  return (
    <Link
      to={`/consola/rutas/conflictos?hoja=${hojaId}${cuenta}`}
      className={`${ENLACE} inline-flex min-h-tactil items-center gap-2 self-start`}
    >
      <TriangleAlert className="size-4 text-estado-alerta" aria-hidden="true" />
      {TEXTOS_CONFLICTOS.conflictosAbiertos(abiertos)}
    </Link>
  );
}

/** Regreso del vehículo (R34): hora, km y quién recibió, tal como los guarda la API. */
function textoRegreso(hoja: Hoja): string {
  return [
    hoja.regreso_en ? fechaHora(hoja.regreso_en) : null,
    hoja.regreso_km != null ? `${hoja.regreso_km} km` : null,
    hoja.regreso_recibido_por_nombre ? `recibió ${hoja.regreso_recibido_por_nombre}` : null,
  ]
    .filter(Boolean)
    .join(" · ");
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

// --- asignación por escaneo ---

function AsignarPorEscaneo({ hoja, puedeImprimir }: { hoja: Hoja; puedeImprimir: boolean }) {
  const enLinea = useEnLinea();
  const leerApi = useLeerParaAsignar(hoja.id);
  const asignarApi = useAsignar(hoja.id);
  const campo = useRef<HTMLInputElement>(null);
  // Clave de la lectura en pantalla: una respuesta tardía de una lectura anterior no pisa la nueva.
  const actual = useRef<string | null>(null);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  const [lectura, setLectura] = useState<Lectura | null>(null);
  const [leido, setLeido] = useState<LecturaOut | null>(null);
  const [falloLectura, setFalloLectura] = useState(false);
  const [asignado, setAsignado] = useState<Asignado | null>(null);
  const [falloAsignar, setFalloAsignar] = useState<string | null>(null);
  const [moviendo, setMoviendo] = useState(false);
  const [movido, setMovido] = useState<string | null>(null);
  // Códigos de lecturas anteriores (ya tapadas por otra) que no quedaron asignados: se avisan para volver a leerlos.
  const [sinAsignar, setSinAsignar] = useState<string[]>([]);

  const enfocar = () => setTimeout(() => campo.current?.focus(), 0);
  const vigente = (l: Lectura) => actual.current === l.clave;
  const anotarSinAsignar = (codigo: string) => setSinAsignar((t) => (t.includes(codigo) ? t : [...t, codigo]));

  async function asignar(l: Lectura, bultoId: string) {
    if (vigente(l)) setFalloAsignar(null);
    try {
      const r = await asignarApi.mutateAsync({ bulto_id: bultoId, hora_dispositivo: l.hora, clave: l.clave });
      if (vigente(l)) setAsignado(r);
      senalLectura(true);
    } catch (e) {
      senalLectura(false);
      if (vigente(l)) setFalloAsignar(textoErrorRutas(e, FALLO_ASIGNAR));
      else anotarSinAsignar(l.codigo);
    } finally {
      enfocar();
    }
  }

  async function consultar(l: Lectura) {
    actual.current = l.clave;
    setLectura(l);
    setLeido(null);
    setFalloLectura(false);
    setAsignado(null);
    setFalloAsignar(null);
    setMovido(null);
    try {
      const r = await leerApi.mutateAsync({ codigo: l.codigo, hora_dispositivo: l.hora });
      // Una respuesta tardía no pisa la pantalla de la lectura nueva, pero su asignación sí se hace (lector en ráfaga).
      if (vigente(l)) setLeido(r);
      // D-09: como Enter en Clasificar, lo asignable se asigna solo; los avisos no bloquean (D-10, D-11).
      if (r.resultado === "ASIGNABLE" && r.bulto_id) await asignar(l, r.bulto_id);
      else senalLectura(false);
    } catch {
      senalLectura(false);
      if (vigente(l)) setFalloLectura(true);
      else anotarSinAsignar(l.codigo);
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || !enLinea) return;
    setSinAsignar((t) => t.filter((c) => c !== limpio));
    void consultar({ codigo: limpio, clave: crypto.randomUUID(), hora: new Date().toISOString() });
  }

  // La cámara llama con el último `leer`; con el diálogo de mover abierto se ignoran sus lecturas.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = (codigo) => {
      if (!moviendo) leer(codigo);
    };
  });

  return (
    <section className="flex flex-col gap-4">
      {!enLinea ? <Aviso tipo="alerta">{SIN_RED}</Aviso> : null}

      <form
        className="flex flex-col gap-3 md:flex-row md:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          leer(texto);
          setTexto("");
          enfocar();
        }}
      >
        <div className="flex-1">
          <Campo
            ref={campo}
            etiqueta="Código del bulto o guía"
            ayuda="Escanea cada bulto con el lector o escribe el código y pulsa Enter: se asigna a esta hoja."
            autoFocus
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={!enLinea}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <div className="flex gap-3 md:pb-7">
          <Boton type="submit" variante="secundario" disabled={!enLinea || texto.trim() === ""}>
            Leer
          </Boton>
          <Boton variante="secundario" disabled={!enLinea} onClick={() => setCamara((c) => !c)}>
            {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
            {camara ? "Cerrar cámara" : "Usar cámara"}
          </Boton>
        </div>
      </form>

      {camara && enLinea ? <Camara alLeer={(codigo) => leerDesdeCamara.current(codigo)} /> : null}

      <div aria-live="polite" className="flex flex-col gap-2">
        {sinAsignar.map((codigo) => (
          <Aviso key={codigo} tipo="error">{`${codigo}: no se asignó. Escanéelo de nuevo.`}</Aviso>
        ))}
        {falloLectura && lectura ? (
          <Aviso
            tipo="error"
            accion={
              <Boton variante="secundario" disabled={!enLinea} onClick={() => void consultar(lectura)}>
                Reintentar
              </Boton>
            }
          >
            {lectura.codigo}: {FALLO_LECTURA}
          </Aviso>
        ) : null}
        {movido ? <Aviso tipo="ok">{movido}</Aviso> : null}
        {leido && lectura ? (
          <TarjetaLectura
            leido={leido}
            codigo={lectura.codigo}
            asignado={asignado}
            fallo={falloAsignar}
            ocupado={asignarApi.isPending}
            puedeImprimir={puedeImprimir}
            alReintentar={() => leido.bulto_id && void asignar(lectura, leido.bulto_id)}
            alMover={() => setMoviendo(true)}
          />
        ) : null}
      </div>

      {leido?.bulto_id && leido.otra_hoja ? (
        <DialogoMover
          hojaId={hoja.id}
          bultoId={leido.bulto_id}
          otraHoja={leido.otra_hoja}
          abierto={moviendo}
          alCerrar={() => {
            setMoviendo(false);
            enfocar();
          }}
          alMover={() => {
            setMoviendo(false);
            setLeido(null);
            setMovido(`Bulto ${leido.codigo_mostrado ?? leido.guia_lucg ?? ""} movido a esta hoja.`);
            senalLectura(true);
            enfocar();
          }}
        />
      ) : null}
    </section>
  );
}

function TarjetaLectura({
  leido,
  codigo,
  asignado,
  fallo,
  ocupado,
  puedeImprimir,
  alReintentar,
  alMover,
}: {
  leido: LecturaOut;
  codigo: string;
  asignado: Asignado | null;
  fallo: string | null;
  ocupado: boolean;
  puedeImprimir: boolean;
  alReintentar: () => void;
  alMover: () => void;
}) {
  const enLinea = useEnLinea();
  const r = leido;
  const asignable = r.resultado === "ASIGNABLE";
  const borde = asignable && asignado ? "border-l-estado-ok" : asignable && fallo ? "border-l-estado-error" : BORDE[r.resultado];

  return (
    <Tarjeta className={`flex flex-col gap-3 border-l-4 ${borde}`}>
      <p className="text-base font-bold text-ink">{tituloLectura(r, asignado, fallo)}</p>
      {r.bulto_id ? <DatosBulto leido={r} /> : null}
      {r.fecha_acordada ? (
        <p className="text-base text-ink">{`Fecha acordada: ${fechaCorta(r.fecha_acordada)}`}</p>
      ) : null}

      {asignable ? (
        <>
          {avisosVisibles(r).map((a) => (
            <Aviso key={a} tipo="alerta">
              {textoAviso(a, r)}
            </Aviso>
          ))}
          {fallo ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" ocupado={ocupado} disabled={!enLinea || ocupado} onClick={alReintentar}>
                  Reintentar
                </Boton>
              }
            >
              {fallo}
            </Aviso>
          ) : null}
        </>
      ) : null}

      {r.resultado === "EN_OTRA_HOJA" && r.otra_hoja ? (
        <div className="flex flex-col gap-2">
          <p className="text-base text-ink">
            {`Está en la hoja de ${r.otra_hoja.repartidor_nombre} (hoja ${r.otra_hoja.numero}, ${fechaCorta(r.otra_hoja.fecha)}).`}
          </p>
          {r.movible ? (
            <div>
              <Boton variante="secundario" disabled={!enLinea} onClick={alMover}>
                Mover a esta hoja
              </Boton>
            </div>
          ) : null}
        </div>
      ) : null}

      {r.resultado === "RETENIDO" ? <MotivoRetenido motivo={r.motivo_retenido ?? null} /> : null}

      {r.resultado === "LEER_CODIGO_BULTO" ? <p className="text-base text-ink">Lea el rótulo de la caja.</p> : null}

      {r.resultado === "NO_ENCONTRADO" ? <p className="text-sm text-muted">Código leído: {codigo}</p> : null}

      {r.resultado === "AMBIGUO" ? <Candidatos candidatos={r.candidatos} puedeImprimir={puedeImprimir} /> : null}
    </Tarjeta>
  );
}

function tituloLectura(r: LecturaOut, asignado: Asignado | null, fallo: string | null): string {
  // D-06: las cifras de intentos vienen de la API; aquí solo se muestran.
  if (r.resultado === "INTENTOS_AGOTADOS" && r.intentos_usados != null && r.intentos_maximo != null) {
    return textoIntentosAgotados(r.intentos_usados, r.intentos_maximo);
  }
  if (r.resultado !== "ASIGNABLE") return TEXTO_RESULTADO_ASIGNACION[r.resultado] ?? r.resultado;
  if (asignado) return asignado.resultado === "ASIGNADO" ? "Bulto asignado a esta hoja." : TEXTO_RESULTADO_ASIGNACION.EN_ESTA_HOJA;
  return fallo ? "El bulto no se asignó." : "Asignando el bulto…";
}

/**
 * Los avisos que el semáforo no dice ya (4.3, D-14): «Envío vencido» sale siempre que haya semáforo y «vence hoy» solo
 * con «Por vencer»; en verde se conserva, porque con pocas horas de amarillo vence esta noche y aún sale en verde.
 */
function avisosVisibles(r: LecturaOut): LecturaOut["avisos"] {
  return r.avisos.filter((a) => !(a === "VENCIDO" && r.nivel) && !(a === "VENCE_HOY" && r.nivel === "alerta"));
}

/** Texto de un aviso de la lectura con las cifras o la hoja que manda la API (no se calcula nada aquí). */
function textoAviso(a: LecturaOut["avisos"][number], r: LecturaOut): string {
  const base = TEXTO_AVISO_ASIGNACION[a] ?? a;
  if (a === "CAPACIDAD_SUPERADA" && r.ocupacion) return `${base} (${r.ocupacion})`;
  if (a === "OTRA_HOJA" && r.otra_hoja) return `${base} (${r.otra_hoja.repartidor_nombre})`;
  return base;
}

/**
 * El plazo de un bulto, contra el `calculado_en` de la respuesta que lo trae (nunca el reloj del equipo): `SemaforoPlazo`
 * con nivel; si no, «Sin plazo» o «—».
 */
function PlazoBulto({
  bulto,
  calculadoEn,
  compacto,
}: {
  bulto: Pick<BultoHoja, "fecha_limite" | "nivel">;
  calculadoEn: string | null | undefined;
  compacto?: boolean;
}) {
  return (
    <PlazoEntrega
      envio={{ fecha_limite: bulto.fecha_limite ?? null, nivel: bulto.nivel, calculado_en: calculadoEn }}
      compacto={compacto}
    />
  );
}

function DatosBulto({ leido }: { leido: LecturaOut }) {
  return (
    <>
      <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <Dato etiqueta="Guía" valor={leido.guia_lucg ?? "—"} />
        <Dato etiqueta="Bulto" valor={leido.posicion ? `Bulto ${leido.posicion}` : (leido.codigo_mostrado ?? "—")} />
        <Dato etiqueta="Cuenta" valor={leido.cuenta ?? "—"} />
        <Dato etiqueta="Municipio" valor={leido.municipio ?? leido.municipio_codigo ?? "—"} />
        <Dato etiqueta="Estado del bulto" valor={leido.estado_bulto ? textoEstadoOperativo(leido.estado_bulto) : "—"} />
      </dl>
      {leido.nivel ? (
        <PlazoBulto bulto={leido} calculadoEn={leido.calculado_en} />
      ) : (
        <p className="text-base text-ink">
          {TEXTOS_PLAZO.etiqueta}: <PlazoBulto bulto={leido} calculadoEn={leido.calculado_en} />
        </p>
      )}
      {leido.en_esta_hoja ? (
        <p className="text-base font-bold text-ink">{`${leido.en_esta_hoja} bultos del envío en esta hoja`}</p>
      ) : null}
    </>
  );
}

/** RETENIDO no tiene acción aquí: se libera desde «Retenidos». El nombre del motivo sale del catálogo (regla 8). */
function MotivoRetenido({ motivo }: { motivo: string | null }) {
  const motivos = useMotivosBloqueo({ todos: true });
  const nombre = motivos.data?.find((m) => m.codigo === motivo)?.nombre ?? motivo ?? "sin motivo registrado";
  return <p className="text-base text-ink">{`Retenido: ${nombre}`}</p>;
}

/**
 * AMBIGUO (D-12): la pantalla nunca elige el bulto. Solo si la API dice que un candidato admite la etiqueta LUCG (nunca
 * en IMILE, T-3.1-65) se ofrece imprimirla; si no, hay que leer el rótulo de la caja.
 */
function Candidatos({ candidatos, puedeImprimir }: { candidatos: LecturaOut["candidatos"]; puedeImprimir: boolean }) {
  const conEtiqueta = puedeImprimir && candidatos.some((c) => c.admite_etiqueta);
  return (
    <div className="flex flex-col gap-2">
      <p className="text-base text-ink">{conEtiqueta ? "Imprima la etiqueta LUCG y léala." : "Lea el rótulo de la caja."}</p>
      <ul className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
        {candidatos.map((c) => (
          <li key={c.bulto_id} className="flex flex-col gap-2 px-3 py-2 md:flex-row md:items-center md:justify-between">
            <span className="text-base text-ink">
              <span className="font-bold">{c.guia_lucg}</span> · {c.cuenta}
              {c.posicion ? ` · bulto ${c.posicion}` : ""}
            </span>
            {puedeImprimir && c.admite_etiqueta ? (
              <BotonImprimir pedido={{ envio_id: c.envio_id, bulto_ids: [c.bulto_id], a_pedido: true }}>
                Imprimir etiqueta LUCG
                <span className="sr-only">
                  {" "}
                  {c.guia_lucg}
                  {c.posicion ? `, bulto ${c.posicion}` : ""}
                </span>
              </BotonImprimir>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

// --- bultos de la hoja ---

/** Desasignación pendiente: clave y hora fijas por bulto hasta que la API la acepte (reglas 4 y 7). */
type Pendiente = { bulto: BultoHoja; clave: string; hora: string };

function BultosHoja({ hoja, puedeDesasignar }: { hoja: Hoja; puedeDesasignar: boolean }) {
  const enLinea = useEnLinea();
  const desasignar = useDesasignar(hoja.id);
  const [pestana, setPestana] = useState("asignados");
  const [confirmando, setConfirmando] = useState<Pendiente | null>(null);
  const [fallo, setFallo] = useState<string | null>(null);
  const [hecho, setHecho] = useState<string | null>(null);
  const [pendientes, setPendientes] = useState<Record<string, Pendiente>>({});

  // La clave es de una asignación concreta: si el bulto sale de la hoja (la desasignación pasó aunque se perdiera la
  // respuesta), se olvida; una desasignación posterior tras reasignarlo es otra intención y lleva otra clave (regla 4).
  // Se ajusta al renderizar cuando cambia la lista (sin efecto: react.dev «You might not need an effect»).
  const [asignadosVistos, setAsignadosVistos] = useState(hoja.asignados);
  if (asignadosVistos !== hoja.asignados) {
    setAsignadosVistos(hoja.asignados);
    const vivos = new Set(hoja.asignados.map((b) => b.bulto_id));
    if (Object.keys(pendientes).some((id) => !vivos.has(id))) {
      setPendientes(Object.fromEntries(Object.entries(pendientes).filter(([id]) => vivos.has(id))));
    }
  }

  function pedirConfirmacion(bulto: BultoHoja) {
    const p = pendientes[bulto.bulto_id] ?? { bulto, clave: crypto.randomUUID(), hora: new Date().toISOString() };
    setPendientes((t) => ({ ...t, [bulto.bulto_id]: p }));
    setConfirmando(p);
  }

  async function confirmar(p: Pendiente) {
    setFallo(null);
    setHecho(null);
    try {
      await desasignar.mutateAsync({ bulto_id: p.bulto.bulto_id, hora_dispositivo: p.hora, clave: p.clave });
      setPendientes((t) => Object.fromEntries(Object.entries(t).filter(([id]) => id !== p.bulto.bulto_id)));
      setHecho(`Bulto ${p.bulto.codigo_mostrado} desasignado: vuelve a quedar disponible en bodega.`);
    } catch (e) {
      setFallo(textoErrorRutas(e, FALLO_DESASIGNAR));
    }
  }

  const columnas = (conAccion: boolean): ColumnaTabla<BultoHoja>[] => [
    { clave: "guia", titulo: "Guía", celda: (b) => b.guia },
    { clave: "bulto", titulo: "Bulto", celda: (b) => `${b.codigo_mostrado} · ${b.posicion}` },
    { clave: "cuenta", titulo: "Cuenta", celda: (b) => b.cuenta },
    { clave: "municipio", titulo: "Municipio", celda: (b) => b.municipio ?? "—" },
    { clave: "estado", titulo: "Estado", celda: (b) => textoEstadoOperativo(b.estado) },
    {
      clave: "plazo",
      titulo: TEXTOS_PLAZO.etiqueta,
      celda: (b) => <PlazoBulto bulto={b} calculadoEn={hoja.calculado_en} compacto />,
    },
    ...(conAccion
      ? [
          {
            clave: "accion",
            titulo: "Acción",
            // Solo un bulto ASIGNADO se desasigna; el que ya recibió el repartidor vuelve con el retorno (D-07).
            celda: (b: BultoHoja) =>
              b.estado === "ASIGNADO" ? (
                <Boton variante="secundario" disabled={!enLinea || desasignar.isPending} onClick={() => pedirConfirmacion(b)}>
                  Desasignar
                  <span className="sr-only"> {b.codigo_mostrado}</span>
                </Boton>
              ) : null,
          },
        ]
      : []),
  ];

  return (
    <section className="flex flex-col gap-3">
      <h2 className="font-display text-xl font-bold text-navy-900">Bultos de la hoja</h2>
      {fallo ? <Aviso tipo="error">{fallo}</Aviso> : null}
      {hecho ? <Aviso tipo="ok">{hecho}</Aviso> : null}
      <LineaSinConexion />
      <Pestanas
        valor={pestana}
        alCambiar={setPestana}
        pestanas={[
          {
            valor: "asignados",
            titulo: `Asignados (${hoja.asignados.length})`,
            contenido:
              hoja.asignados.length === 0 ? (
                <EstadoLista
                  estado="vacio"
                  titulo="Aún no hay bultos asignados"
                  instruccion="Escanee los bultos para asignarlos a esta hoja."
                />
              ) : (
                <Tabla
                  etiqueta="Bultos asignados"
                  columnas={columnas(puedeDesasignar)}
                  filas={hoja.asignados}
                  claveFila={(b) => b.bulto_id}
                  desplazable
                />
              ),
          },
          {
            valor: "recibidos",
            titulo: `Recibidos por el repartidor (${hoja.recibidos.length})`,
            contenido:
              hoja.recibidos.length === 0 ? (
                <EstadoLista
                  estado="vacio"
                  titulo="El repartidor aún no ha recibido bultos"
                  instruccion="Los bultos aparecen aquí cuando el repartidor los recibe en su aplicación."
                />
              ) : (
                <Tabla
                  etiqueta="Bultos recibidos por el repartidor"
                  columnas={columnas(false)}
                  filas={hoja.recibidos}
                  claveFila={(b) => b.bulto_id}
                  desplazable
                />
              ),
          },
        ]}
      />
      <DialogoConfirmacion
        abierto={confirmando !== null}
        alCambiarAbierto={(a) => (a ? undefined : setConfirmando(null))}
        titulo="¿Desasignar el bulto?"
        cuerpo={
          confirmando
            ? `El bulto ${confirmando.bulto.codigo_mostrado} sale de esta hoja y vuelve a quedar disponible en bodega.`
            : ""
        }
        textoVolver="Volver"
        textoConfirmar="Desasignar"
        variante="peligro"
        alConfirmar={() => confirmando && void confirmar(confirmando)}
      />
    </section>
  );
}
