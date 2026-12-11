import { AreaTexto, Aviso, Boton, Campo, Dialogo, DialogoConfirmacion, Selector, VisorEscaneo } from "@lucg/ui";
import { useQueryClient } from "@tanstack/react-query";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { aCuerpo, camposDeError, capturaCompleta, pideRemitente, valoresVacios, type ValoresCaptura } from "../lib/captura";
import { BotonImprimir, Cifra, EstadoConsulta } from "../lib/componentes";
import {
  claves,
  useAnularLectura,
  useCerrarRecepcion,
  useCrearEnvioDeSobrante,
  useEstadoRecepcion,
  useRegistrarLectura,
  useRegistrarSobrante,
  useSubirFoto,
  useYo,
} from "../lib/consultas";
import { iniciarEscaneo } from "../lib/escaner";
import { comprimirFoto } from "../lib/foto";
import { fechaCorta, fechaHora } from "../lib/formato";
import { ENLACE, textoFallo } from "../lib/textos";
import { CAUSAS_DANO, ORIGENES_DANO, textoEstadoRelacion, textoRechazo } from "../lib/textosRecepcion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { CamposCaptura, ResultadoCaptura } from "./FormularioCaptura";

type EstadoRecepcion = NonNullable<ReturnType<typeof useEstadoRecepcion>["data"]>;
type Avance = EstadoRecepcion["avance"];
type LecturaReciente = EstadoRecepcion["lecturas"][number];
type LecturaOut = Awaited<ReturnType<ReturnType<typeof useRegistrarLectura>["mutateAsync"]>>;
type SobranteCreado = Awaited<ReturnType<ReturnType<typeof useRegistrarSobrante>["mutateAsync"]>>;
type SobranteDeLista = EstadoRecepcion["sobrantes"][number];
type Captura = Awaited<ReturnType<ReturnType<typeof useCrearEnvioDeSobrante>["mutateAsync"]>>;
/**
 * Una lectura con su `Idempotency-Key` y la hora del dispositivo: ambas se fijan al leer y se conservan al reintentar
 * (regla 4, HI-01).
 */
type Lectura = { codigo: string; clave: string; hora: string };
type Resultado = { codigo: string; r: LecturaOut };
/** Lo último que pasó: una lectura o un sobrante guardado (este reemplaza el aviso que lo ofrecía, sin botón). */
type Ultimo = { tipo: "lectura"; resultado: Resultado } | { tipo: "sobrante"; sobrante: SobranteCreado };
type DialogoAbierto =
  | { tipo: "sobrante"; codigo: string }
  | { tipo: "dano"; codigo: string }
  | { tipo: "envio"; sobrante: SobranteCreado | SobranteDeLista }
  | null;

const SIN_RED = "La recepción necesita conexión. Las lecturas no se guardan sin red: espera a que vuelva.";
const FALLO_LECTURA = "No pudimos registrar la lectura. Revisa la conexión y toca «Reintentar».";
const FALLO_FOTO = "No pudimos preparar la foto. Toma otra o elige un archivo JPEG.";

// --- señales (solo presentación) ---

let audio: AudioContext | null = null;

/** Tono corto con WebAudio (sin archivos); en navegadores sin soporte no suena y nada falla. */
function tono(hz: number) {
  try {
    const Contexto = window.AudioContext ?? (window as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Contexto) return;
    audio ??= new Contexto();
    const oscilador = audio.createOscillator();
    const volumen = audio.createGain();
    oscilador.frequency.value = hz;
    volumen.gain.value = 0.1;
    oscilador.connect(volumen).connect(audio.destination);
    oscilador.start();
    oscilador.stop(audio.currentTime + 0.12);
  } catch {
    // sin audio no se pierde nada: el resultado también se ve y se anuncia
  }
}

function senal(resultado: LecturaOut["resultado"]) {
  if (resultado === "RECIBIDO") {
    tono(880);
    return;
  }
  tono(220);
  if (typeof navigator.vibrate === "function") navigator.vibrate(200);
}

const TIPO_AVISO: Record<LecturaOut["resultado"], "ok" | "info" | "alerta" | "error"> = {
  RECIBIDO: "ok",
  DANO_REGISTRADO: "ok",
  RECIBIDO_OTRA_RELACION: "info",
  YA_RECIBIDO: "alerta",
  AMBIGUO: "alerta",
  LEER_CODIGO_BULTO: "alerta",
  NO_ENCONTRADO: "error",
};

function textoResultado({ codigo, r }: Resultado): string {
  const bulto = r.codigo_bulto ?? codigo;
  switch (r.resultado) {
    case "RECIBIDO":
      return `Recibido: ${bulto}${r.posicion ? `, bulto ${r.posicion}` : ""}.`;
    case "RECIBIDO_OTRA_RELACION":
      return `Recibido en otra relación abierta de la cuenta: ${bulto}${r.posicion ? `, bulto ${r.posicion}` : ""}.`;
    case "DANO_REGISTRADO":
      return `Daño registrado: ${bulto}.`;
    case "YA_RECIBIDO":
      return `Este bulto ya estaba recibido: ${bulto}.`;
    case "NO_ENCONTRADO":
      return `El código ${codigo} no está en ninguna relación abierta de la cuenta.`;
    case "AMBIGUO":
      return `El código ${codigo} coincide con varios envíos de la cuenta: lee el rótulo de la caja o abre la relación que corresponde.`;
    case "LEER_CODIGO_BULTO":
      return `Este envío tiene un código propio en cada bulto: lee el rótulo de la caja, no la referencia (${codigo}).`;
  }
}

/**
 * Sesión de recepción por escaneo de una relación (D-05..D-09, D-11). Cada lectura (lector en modo teclado, digitación o
 * cámara) se envía al instante con su propia clave; resultados y contadores los da la API. Sin red no se lee: no hay cola
 * local (D-06).
 */
export default function Recepcion() {
  const { id = "" } = useParams();
  const navegar = useNavigate();
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const cliente = useQueryClient();
  const permisos = useYo().data?.permisos ?? [];
  const puedeImprimir = permisos.includes("etiquetas.imprimir");
  const estado = useEstadoRecepcion(id);
  const registrar = useRegistrarLectura(id);
  const anular = useAnularLectura(id);
  const cerrar = useCerrarRecepcion(id);
  const campo = useRef<HTMLInputElement>(null);
  const [texto, setTexto] = useState("");
  const [ultimo, setUltimo] = useState<Ultimo | null>(null);
  const [fallidas, setFallidas] = useState<{ lectura: Lectura; mensaje: string }[]>([]);
  const [dialogo, setDialogo] = useState<DialogoAbierto>(null);
  const [deshacer, setDeshacer] = useState<LecturaReciente | null>(null);
  const [confirmarCierre, setConfirmarCierre] = useState(false);
  const [camara, setCamara] = useState(false);
  // Claves de las escrituras que se pueden reintentar: cambian solo cuando la API confirma.
  const claveCierre = useRef(crypto.randomUUID());
  const clavesAnulacion = useRef(new Map<string, string>());

  const enfocar = () => setTimeout(() => campo.current?.focus(), 0);

  /** El avance que devuelve cada escritura es el de la API; se guarda en la consulta de la sesión sin calcular nada. */
  function ponerAvance(avance: Avance) {
    cliente.setQueryData<EstadoRecepcion>(claves.recepcion(id), (previo) => (previo ? { ...previo, avance } : previo));
  }

  function mostrar(resultado: Resultado) {
    setUltimo({ tipo: "lectura", resultado });
    ponerAvance(resultado.r.avance);
    senal(resultado.r.resultado);
    if (resultado.r.resultado === "NO_ENCONTRADO" && resultado.r.admite_sobrante) {
      setDialogo({ tipo: "sobrante", codigo: resultado.codigo });
    }
  }

  async function enviar(lectura: Lectura) {
    setFallidas((f) => f.filter((x) => x.lectura.clave !== lectura.clave));
    try {
      mostrar({ codigo: lectura.codigo, r: await registrar.mutateAsync(lectura) });
    } catch (e) {
      senal("NO_ENCONTRADO");
      setFallidas((f) => [...f, { lectura, mensaje: textoFallo(e, FALLO_LECTURA) }]);
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || !enLinea) return;
    void enviar({ codigo: limpio, clave: crypto.randomUUID(), hora: new Date().toISOString() });
  }

  // La cámara llama con el último `leer`; con un diálogo abierto se ignoran sus lecturas.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = (codigo) => {
      if (dialogo === null && deshacer === null && !confirmarCierre) leer(codigo);
    };
  });

  function cerrarDialogo() {
    setDialogo(null);
    enfocar();
  }

  /** El envío del sobrante quedó creado: el aviso del último sobrante pasa a mostrar su guía (la lista se refresca sola). */
  function conEnvio(sobranteId: string, captura: Captura) {
    setUltimo((u) =>
      u?.tipo === "sobrante" && u.sobrante.id === sobranteId
        ? { tipo: "sobrante", sobrante: { ...u.sobrante, envio_id: captura.id, guia_lucg: captura.guia_lucg } }
        : u,
    );
  }

  function confirmarDeshacer(motivo: string) {
    const lectura = deshacer;
    if (!lectura) return;
    const mapa = clavesAnulacion.current;
    const clave = mapa.get(lectura.bulto_id) ?? crypto.randomUUID();
    mapa.set(lectura.bulto_id, clave);
    anular.mutate(
      { bulto_id: lectura.bulto_id, motivo, clave },
      {
        onSuccess: (r) => {
          mapa.delete(lectura.bulto_id);
          ponerAvance(r.avance);
        },
      },
    );
    setDeshacer(null);
    enfocar();
  }

  function emitirActa() {
    cerrar.mutate(
      { clave: claveCierre.current },
      {
        onSuccess: (acta) => {
          claveCierre.current = crypto.randomUUID();
          navegar(`/consola/actas/${acta.id}${conCuenta}`);
        },
      },
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/relaciones/${id}${conCuenta}`} className={ENLACE}>
        Volver a la relación
      </Link>
      <EstadoConsulta consulta={estado} queCargar="la recepción" forma="tarjetas">
        {(d) => {
          const a = d.avance;
          return (
            <div className="flex flex-col gap-4">
              <div className="flex flex-col gap-1">
                <h1 className="text-2xl font-bold text-navy-900">Recepción de {d.relacion.cuenta_nombre}</h1>
                <p className="text-sm text-muted">
                  {d.relacion.nombre_archivo ?? "Relación sin nombre"} · {textoEstadoRelacion(d.relacion.estado)}
                </p>
              </div>

              <dl className="grid grid-cols-2 gap-3 md:grid-cols-5">
                <Cifra clave="esperados" etiqueta="Esperados" valor={a.esperados} />
                <Cifra clave="recibidos" etiqueta="Recibidos" valor={a.recibidos} />
                <Cifra clave="faltantes" etiqueta="Faltantes" valor={a.faltantes} />
                <Cifra clave="sobrantes" etiqueta="Sobrantes" valor={a.sobrantes} />
                <Cifra clave="danados" etiqueta="Dañados" valor={a.danados} />
              </dl>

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
                    ayuda="Escanea con el lector o escribe el código y pulsa Enter."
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
                  <Boton type="submit" disabled={!enLinea || texto.trim() === ""}>
                    Registrar
                  </Boton>
                  <Boton variante="secundario" disabled={!enLinea} onClick={() => setCamara((c) => !c)}>
                    {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
                    {camara ? "Cerrar cámara" : "Usar cámara"}
                  </Boton>
                </div>
              </form>

              {camara && enLinea ? (
                <Camara avance={a} alLeer={(codigo) => leerDesdeCamara.current(codigo)} />
              ) : null}

              <div aria-live="polite" className="flex flex-col gap-2">
                {fallidas.map(({ lectura, mensaje }) => (
                  <Aviso
                    key={lectura.clave}
                    tipo="error"
                    accion={
                      <Boton variante="secundario" disabled={!enLinea} onClick={() => void enviar(lectura)}>
                        Reintentar
                      </Boton>
                    }
                  >
                    {lectura.codigo}: {mensaje}
                  </Aviso>
                ))}
                {ultimo?.tipo === "lectura" ? (
                  <PanelResultado
                    resultado={ultimo.resultado}
                    relacionId={id}
                    conCuenta={conCuenta}
                    puedeImprimir={puedeImprimir}
                    alSobrante={() => setDialogo({ tipo: "sobrante", codigo: ultimo.resultado.codigo })}
                    alDano={(codigo) => setDialogo({ tipo: "dano", codigo })}
                  />
                ) : null}
                {ultimo?.tipo === "sobrante" ? (
                  <Aviso
                    tipo="ok"
                    accion={
                      ultimo.sobrante.envio_id ? undefined : (
                        <BotonCrearEnvio sobrante={ultimo.sobrante} alAbrir={(sobrante) => setDialogo({ tipo: "envio", sobrante })} />
                      )
                    }
                  >
                    <span className="font-bold">
                      {ultimo.sobrante.ya_registrado
                        ? `Sobrante ya registrado: ${ultimo.sobrante.codigo_leido}. No se volvió a contar.`
                        : `Sobrante registrado: ${ultimo.sobrante.codigo_leido}.`}
                    </span>
                    {ultimo.sobrante.guia_lucg ? <span className="block text-sm">Guía {ultimo.sobrante.guia_lucg}</span> : null}
                  </Aviso>
                ) : null}
              </div>

              <UltimasLecturas
                lecturas={d.lecturas}
                puedeDeshacer={permisos.includes("envios.corregir")}
                alDeshacer={setDeshacer}
                alDano={(codigo) => setDialogo({ tipo: "dano", codigo })}
              />
              <SobrantesDeSesion sobrantes={d.sobrantes} alCrearEnvio={(sobrante) => setDialogo({ tipo: "envio", sobrante })} />
              {anular.isError ? (
                <Aviso tipo="error">{textoFallo(anular.error, "No pudimos deshacer la lectura. Inténtalo de nuevo.")}</Aviso>
              ) : null}

              <div className="flex flex-col gap-2 border-t border-line pt-4">
                {cerrar.isError ? (
                  <Aviso tipo="error">{textoFallo(cerrar.error, "No pudimos cerrar la recepción. Inténtalo de nuevo.")}</Aviso>
                ) : null}
                <div>
                  <Boton
                    ocupado={cerrar.isPending}
                    disabled={!enLinea || cerrar.isPending}
                    onClick={() => setConfirmarCierre(true)}
                  >
                    Cerrar recepción y emitir acta
                  </Boton>
                </div>
              </div>

              <DialogoConfirmacion
                abierto={confirmarCierre}
                alCambiarAbierto={setConfirmarCierre}
                titulo="Cerrar recepción y emitir acta"
                cuerpo={`El acta incluirá ${a.recibidos} recibidos, ${a.danados} dañados, ${a.sobrantes} sobrantes y ${a.faltantes} faltantes de ${a.esperados} esperados. Los faltantes siguen por recibir.`}
                textoVolver="Seguir recibiendo"
                textoConfirmar="Emitir acta"
                variante="principal"
                alConfirmar={emitirActa}
              />
            </div>
          );
        }}
      </EstadoConsulta>

      <DialogoConfirmacion
        abierto={deshacer !== null}
        alCambiarAbierto={(abierto) => {
          if (!abierto) {
            setDeshacer(null);
            enfocar();
          }
        }}
        titulo="Deshacer lectura"
        cuerpo={deshacer ? `El bulto ${deshacer.codigo_bulto} vuelve a quedar por recibir. Queda en la auditoría.` : ""}
        textoVolver="Volver"
        textoConfirmar="Deshacer"
        variante="peligro"
        pideMotivo
        alConfirmar={(motivo) => confirmarDeshacer(motivo ?? "")}
      />
      {dialogo?.tipo === "sobrante" ? (
        <DialogoSobrante
          relacionId={id}
          codigo={dialogo.codigo}
          alCerrar={cerrarDialogo}
          alGuardado={(sobrante) => {
            setUltimo({ tipo: "sobrante", sobrante });
            ponerAvance(sobrante.avance);
            cerrarDialogo();
          }}
        />
      ) : null}
      {dialogo?.tipo === "envio" && estado.data ? (
        <DialogoEnvioDeSobrante
          relacionId={id}
          sobrante={dialogo.sobrante}
          puedeImprimir={puedeImprimir}
          // La bodega no ve el tipo de la cuenta: la API dice si el remitente es obligatorio (D-04, ME-03).
          exigeRemitente={estado.data.exige_remitente}
          alCerrar={cerrarDialogo}
          alCrear={(captura) => conEnvio(dialogo.sobrante.id, captura)}
        />
      ) : null}
      {dialogo?.tipo === "dano" ? (
        <DialogoDano
          relacionId={id}
          codigo={dialogo.codigo}
          alCerrar={cerrarDialogo}
          alGuardado={(r) => {
            mostrar({ codigo: dialogo.codigo, r });
            cerrarDialogo();
          }}
        />
      ) : null}
    </div>
  );
}

/** Cámara del celular o del portátil: `iniciarEscaneo` ya filtra las repeticiones; se apaga al desmontar. */
function Camara({ avance, alLeer }: { avance: Avance; alLeer: (codigo: string) => void }) {
  const video = useRef<HTMLVideoElement>(null);
  const [error, setError] = useState(false);
  const alLeerActual = useRef(alLeer);
  useEffect(() => {
    alLeerActual.current = alLeer;
  });
  useEffect(() => {
    const elemento = video.current;
    if (!elemento) return;
    let vivo = true;
    let detener: (() => void) | undefined;
    iniciarEscaneo(elemento, (r) => alLeerActual.current(r.texto)).then(
      (d) => {
        // Si la cámara se cerró mientras abría, se apaga enseguida.
        if (vivo) detener = d;
        else d();
      },
      () => {
        if (vivo) setError(true);
      },
    );
    return () => {
      vivo = false;
      detener?.();
    };
  }, []);
  return (
    <div className="flex max-w-md flex-col gap-2">
      {error ? (
        <Aviso tipo="error">No pudimos abrir la cámara. Revisa el permiso del navegador o usa el lector.</Aviso>
      ) : null}
      <VisorEscaneo
        refVideo={video}
        escaneados={avance.recibidos}
        total={avance.esperados}
        textoProgreso={`${avance.recibidos} de ${avance.esperados} bultos recibidos`}
        ayuda="Apunta al código del rótulo y mantén el bulto quieto."
      />
    </div>
  );
}

function PanelResultado({
  resultado,
  relacionId,
  conCuenta,
  puedeImprimir,
  alSobrante,
  alDano,
}: {
  resultado: Resultado;
  relacionId: string;
  conCuenta: string;
  /** `etiquetas.imprimir`: la etiqueta a pedido (D-08) la decide la API; aquí solo se ofrece. */
  puedeImprimir: boolean;
  alSobrante: () => void;
  alDano: (codigoBulto: string) => void;
}) {
  const { r } = resultado;
  // La API dice si lo leído admite sobrante (D-08, regla 5): un bulto anunciado, aunque ya recibido, no.
  const sobrante = r.admite_sobrante;
  // El daño se reenvía con el código del bulto que la API recibió, nunca con el texto leído: leer de nuevo la referencia
  // recibiría el siguiente bulto pendiente (D-05).
  const codigoBulto = r.resultado === "RECIBIDO" ? r.codigo_bulto : null;
  return (
    <Aviso
      tipo={TIPO_AVISO[r.resultado]}
      accion={
        sobrante ? (
          <Boton variante="secundario" onClick={alSobrante}>
            Registrar sobrante
          </Boton>
        ) : codigoBulto ? (
          <Boton variante="secundario" onClick={() => alDano(codigoBulto)}>
            Marcar dañado
          </Boton>
        ) : undefined
      }
    >
      <span className="font-bold">{textoResultado(resultado)}</span>
      {r.guia_lucg ? <span className="block text-sm">Guía LUCG {r.guia_lucg}</span> : null}
      {r.resultado === "RECIBIDO" && puedeImprimir && r.envio_id && r.bulto_id ? (
        <div className="mt-2">
          <BotonImprimir pedido={{ envio_id: r.envio_id, bulto_ids: [r.bulto_id], a_pedido: true }}>Imprimir etiqueta</BotonImprimir>
        </div>
      ) : null}
      {r.resultado === "RECIBIDO_OTRA_RELACION" && r.relacion_id ? (
        <Link to={`/consola/relaciones/${r.relacion_id}${conCuenta}`} className={`block ${ENLACE}`}>
          Ver la otra relación
        </Link>
      ) : null}
      {r.resultado === "AMBIGUO" && r.candidatos.length > 0 ? (
        <ul className="mt-1 list-disc pl-5 text-sm">
          {r.candidatos.map((c) => {
            const guia = `Guía LUCG ${c.guia_lucg}`;
            // Solo se enlaza otra relación: los candidatos de la sesión (varios envíos con el mismo valor) se listan.
            const otra = c.relacion_id && c.relacion_id !== relacionId ? c.relacion_id : null;
            return (
              // Un mismo envío puede venir de varias relaciones: la clave lleva las dos.
              <li key={`${c.envio_id}-${c.relacion_id ?? ""}-${c.bulto_id ?? ""}`}>
                {otra ? (
                  <Link to={`/consola/relaciones/${otra}${conCuenta}`} className={ENLACE}>
                    {c.fecha_anunciada ? `${guia}, relación del ${fechaCorta(c.fecha_anunciada)}` : guia}
                  </Link>
                ) : c.relacion_id ? (
                  `${guia}, en esta relación`
                ) : (
                  guia
                )}
                {puedeImprimir && c.bulto_id ? (
                  // Salida al AMBIGUO (D-08): la etiqueta LUCG del bulto candidato; si no procede, la API lo rechaza.
                  <div className="mt-1">
                    <BotonImprimir pedido={{ envio_id: c.envio_id, bulto_ids: [c.bulto_id], a_pedido: true }}>
                      Etiquetar a pedido
                      <span className="sr-only">
                        {" "}
                        {c.guia_lucg}
                        {c.posicion ? `, bulto ${c.posicion}` : ""}
                      </span>
                    </BotonImprimir>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      ) : null}
    </Aviso>
  );
}

function UltimasLecturas({
  lecturas,
  puedeDeshacer,
  alDeshacer,
  alDano,
}: {
  lecturas: LecturaReciente[];
  puedeDeshacer: boolean;
  alDeshacer: (l: LecturaReciente) => void;
  /** Daño de un bulto ya recibido, con su `codigo_bulto` (la API registra solo la diferencia). */
  alDano: (codigoBulto: string) => void;
}) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xl font-bold text-navy-900">Últimas lecturas</h2>
      {lecturas.length === 0 ? (
        <p className="text-base text-muted">Aún no hay lecturas. Escanea el primer bulto.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
          {lecturas.map((l) => (
            <li key={l.evento_id} className="flex items-center justify-between gap-3 px-3 py-2">
              <div className="flex flex-col">
                <span className="text-base font-bold text-ink">{l.codigo_bulto}</span>
                <span className="text-sm text-muted">
                  Bulto {l.posicion} · {fechaHora(l.hora_servidor)}
                </span>
              </div>
              <div className="flex gap-2">
                {l.estado_bulto === "RECIBIDO_BODEGA" ? (
                  <Boton variante="secundario" onClick={() => alDano(l.codigo_bulto)} aria-label={`Marcar dañado ${l.codigo_bulto}`}>
                    Marcar dañado
                  </Boton>
                ) : null}
                {puedeDeshacer ? (
                  <Boton variante="secundario" onClick={() => alDeshacer(l)} aria-label={`Deshacer lectura de ${l.codigo_bulto}`}>
                    Deshacer
                  </Boton>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

/** Foto con la cámara o desde un archivo; se comprime al guardar. */
function CampoFoto({ etiqueta, foto, alElegir }: { etiqueta: string; foto: File | null; alElegir: (f: File) => void }) {
  const entrada = useRef<HTMLInputElement>(null);
  return (
    <div className="flex flex-col gap-1">
      <span className="text-sm font-bold text-ink">{etiqueta}</span>
      <input
        ref={entrada}
        type="file"
        accept="image/*"
        className="sr-only"
        tabIndex={-1}
        aria-label={etiqueta}
        onChange={(e) => {
          const f = e.target.files?.[0];
          if (f) alElegir(f);
          e.target.value = "";
        }}
      />
      <div className="flex items-center gap-3">
        <Boton variante="secundario" onClick={() => entrada.current?.click()}>
          <Camera className="size-4" aria-hidden="true" />
          {foto ? "Cambiar foto" : "Tomar o elegir foto"}
        </Boton>
        {foto ? <span className="text-sm text-ink">{foto.name}</span> : null}
      </div>
    </div>
  );
}

/** Sube la foto (si hay) comprimida y devuelve su id; un fallo de compresión se distingue del de red. */
async function subirFotoComprimida(subir: ReturnType<typeof useSubirFoto>, foto: File | null): Promise<string | null> {
  if (!foto) return null;
  let jpeg: Blob;
  try {
    jpeg = await comprimirFoto(foto);
  } catch {
    throw new Error(FALLO_FOTO);
  }
  return (await subir.mutateAsync(jpeg)).foto_id;
}

function textoError(e: unknown, porDefecto: string): string {
  return e instanceof Error && e.message === FALLO_FOTO ? FALLO_FOTO : textoFallo(e, porDefecto);
}

/** Sobrante (D-08): el código leído, observación y foto opcional; no crea envío. */
function DialogoSobrante({
  relacionId,
  codigo,
  alCerrar,
  alGuardado,
}: {
  relacionId: string;
  codigo: string;
  alCerrar: () => void;
  alGuardado: (sobrante: SobranteCreado) => void;
}) {
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  const subirFoto = useSubirFoto(relacionId);
  const registrar = useRegistrarSobrante(relacionId);
  const [observacion, setObservacion] = useState("");
  const [foto, setFoto] = useState<File | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function guardar() {
    setOcupado(true);
    setError(null);
    try {
      const foto_id = await subirFotoComprimida(subirFoto, foto);
      const r = await registrar.mutateAsync({ codigo, observacion: observacion.trim() || null, foto_id, clave });
      alGuardado(r);
    } catch (e) {
      setError(textoError(e, "No pudimos registrar el sobrante. Revisa la conexión e inténtalo de nuevo."));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Registrar sobrante"
      descripcion="El bulto no está en la relación. Queda como sobrante en el acta para que la cuenta lo aclare."
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={ocupado} disabled={!enLinea || ocupado} onClick={() => void guardar()}>
            Registrar sobrante
          </Boton>
        </>
      }
    >
      <Campo etiqueta="Código leído" value={codigo} readOnly />
      <AreaTexto etiqueta="Observación (opcional)" value={observacion} maxLength={500} onChange={(e) => setObservacion(e.target.value)} />
      <CampoFoto etiqueta="Foto del sobrante (opcional)" foto={foto} alElegir={setFoto} />
      {error ? <Aviso tipo="error">{error}</Aviso> : null}
    </Dialogo>
  );
}

/** Daño o rótulo ilegible (D-09): causa, origen, foto obligatoria y observación; reenvía la lectura del bulto con el daño. */
function DialogoDano({
  relacionId,
  codigo,
  alCerrar,
  alGuardado,
}: {
  relacionId: string;
  /** `codigo_bulto` de la lectura que recibió el bulto. */
  codigo: string;
  alCerrar: () => void;
  alGuardado: (r: LecturaOut) => void;
}) {
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  // La hora del primer intento acompaña a la clave en los reintentos (HI-01).
  const hora = useRef<string | null>(null);
  const subirFoto = useSubirFoto(relacionId);
  const registrar = useRegistrarLectura(relacionId);
  const [causa, setCausa] = useState("");
  const [origen, setOrigen] = useState("");
  const [observacion, setObservacion] = useState("");
  const [foto, setFoto] = useState<File | null>(null);
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const listo = causa !== "" && origen !== "" && foto !== null;

  async function guardar() {
    setOcupado(true);
    setError(null);
    hora.current ??= new Date().toISOString();
    try {
      const foto_id = await subirFotoComprimida(subirFoto, foto);
      const danado = { causa, origen, foto_id, observacion: observacion.trim() || null };
      alGuardado(await registrar.mutateAsync({ codigo, danado, clave, hora: hora.current }));
    } catch (e) {
      setError(textoError(e, "No pudimos registrar el daño. Revisa la conexión e inténtalo de nuevo."));
    } finally {
      setOcupado(false);
    }
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Marcar dañado"
      descripcion={`Bulto ${codigo}. La foto es obligatoria y queda en el acta.`}
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={ocupado} disabled={!listo || !enLinea || ocupado} onClick={() => void guardar()}>
            Registrar daño
          </Boton>
        </>
      }
    >
      <Selector etiqueta="Causa" valor={causa} alCambiar={setCausa} opciones={CAUSAS_DANO} />
      <Selector etiqueta="Origen" valor={origen} alCambiar={setOrigen} opciones={ORIGENES_DANO} />
      <CampoFoto etiqueta="Foto del daño" foto={foto} alElegir={setFoto} />
      <AreaTexto etiqueta="Observación" value={observacion} maxLength={500} onChange={(e) => setObservacion(e.target.value)} />
      {error ? <Aviso tipo="error">{error}</Aviso> : null}
    </Dialogo>
  );
}

/** «Crear envío» de un sobrante (D-02): deshabilitado sin conexión; la API decide si el sobrante aún admite envío. */
function BotonCrearEnvio<T extends SobranteCreado | SobranteDeLista>({ sobrante, alAbrir }: { sobrante: T; alAbrir: (s: T) => void }) {
  const enLinea = useEnLinea();
  return (
    <Boton
      variante="secundario"
      disabled={!enLinea}
      onClick={() => alAbrir(sobrante)}
      aria-label={`Crear envío de ${sobrante.codigo_leido}`}
    >
      Crear envío
    </Boton>
  );
}

/** Sobrantes registrados en la sesión: con envío muestran su guía; sin él ofrecen «Crear envío». */
function SobrantesDeSesion({
  sobrantes,
  alCrearEnvio,
}: {
  sobrantes: SobranteDeLista[];
  alCrearEnvio: (s: SobranteDeLista) => void;
}) {
  if (sobrantes.length === 0) return null;
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-xl font-bold text-navy-900">Sobrantes de la sesión</h2>
      <ul className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
        {sobrantes.map((s) => (
          <li key={s.id} className="flex items-center justify-between gap-3 px-3 py-2">
            <div className="flex flex-col">
              <span className="text-base font-bold text-ink">{s.codigo_leido}</span>
              <span className="text-sm text-muted">
                {s.guia_lucg ? `Guía ${s.guia_lucg}` : `Sin envío · ${fechaHora(s.registrado_en)}`}
              </span>
            </div>
            {s.envio_id ? null : <BotonCrearEnvio sobrante={s} alAbrir={alCrearEnvio} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

const FALLO_ENVIO_SOBRANTE = "No pudimos crear el envío del sobrante. Revisa la conexión e inténtalo de nuevo.";

/**
 * Envío de un sobrante (D-02): los datos de D-04 y los bultos presentes; la API crea el envío en esta relación y lo
 * recibe. Una clave por apertura (T-2.4-41). Al terminar muestra la guía, los códigos de etiqueta e «Imprimir etiquetas».
 */
function DialogoEnvioDeSobrante({
  relacionId,
  sobrante,
  puedeImprimir,
  exigeRemitente,
  alCerrar,
  alCrear,
}: {
  relacionId: string;
  sobrante: SobranteCreado | SobranteDeLista;
  puedeImprimir: boolean;
  /** La cuenta exige remitente (lo dice la API en el estado de la recepción). */
  exigeRemitente: boolean;
  alCerrar: () => void;
  alCrear: (captura: Captura) => void;
}) {
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  // La hora del primer intento acompaña a la clave en los reintentos (regla 7, HI-01).
  const hora = useRef<string | null>(null);
  const crear = useCrearEnvioDeSobrante(relacionId);
  const [valores, setValores] = useState<ValoresCaptura>(valoresVacios);
  const [creada, setCreada] = useState<Captura | null>(null);
  // Una vez que la API pide el remitente, sus campos no se ocultan mientras se envía ni ante otro rechazo (ME-03).
  const [pidioRemitente, setPidioRemitente] = useState(false);
  const conRemitente = exigeRemitente || pidioRemitente;

  function guardar() {
    hora.current ??= new Date().toISOString();
    crear.mutate(
      { ...aCuerpo(valores), hora_dispositivo: hora.current, novedadId: sobrante.id, clave },
      {
        onSuccess: (captura) => {
          setCreada(captura);
          alCrear(captura);
        },
        onError: (e) => {
          if (pideRemitente(e)) setPidioRemitente(true);
        },
      },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Crear envío del sobrante"
      descripcion={`Código leído: ${sobrante.codigo_leido}. El envío queda recibido en esta relación; en el acta sigue siendo sobrante.`}
      pie={
        creada ? (
          <Boton onClick={alCerrar}>Listo</Boton>
        ) : (
          <>
            <Boton variante="secundario" onClick={alCerrar}>
              Cancelar
            </Boton>
            <Boton ocupado={crear.isPending} disabled={!capturaCompleta(valores) || !enLinea || crear.isPending} onClick={guardar}>
              Crear envío
            </Boton>
          </>
        )
      }
    >
      {creada ? (
        <ResultadoCaptura captura={creada} puedeImprimir={puedeImprimir} />
      ) : (
        <>
          <CamposCaptura
            valores={valores}
            alCambiar={setValores}
            errores={camposDeError(crear.error)}
            conRemitente={conRemitente}
            etiquetaBultos="Bultos presentes"
          />
          {crear.isError ? <Aviso tipo="error">{textoRechazo(crear.error, FALLO_ENVIO_SOBRANTE)}</Aviso> : null}
        </>
      )}
    </Dialogo>
  );
}
