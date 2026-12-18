// Pantalla «Reportar novedad» del repartidor (R44; 3.4 D-01, D-02, D-08, D-12), sin red. Lee la parada y las causas de
// la ruta guardada en Dexie y registra la novedad en la cola (cola/novedad.ts). Qué causas hay y qué evidencia exige
// cada una vienen de la ruta descargada; la pantalla solo lo refleja y la API lo revalida al subir (regla 5).
import { AreaTexto, Aviso, BarraAccion, Boton, Campo, Casilla, Esqueleto, GrupoOpciones, cn } from "@lucg/ui";
import { ChevronLeft } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { borrarBorrador, guardarBorrador, leerBorrador } from "../cola/borrador";
import { tomarPosicion, type ResultadoGps } from "../cola/gps";
import { registrarNovedad } from "../cola/novedad";
import type { EstadoLocal } from "../db";
import { hoyBogota } from "../hoja/formato";
import { TEXTOS_NOVEDAD, textoFechaFuera } from "../hoja/textos";
import { useRutaLocal } from "../hoja/useRutaLocal";
import { TEXTO_GUIA_DANO, TEXTO_GUIA_NOVEDAD } from "./GuiaFotos";
import { SeccionFotos } from "./SeccionFotos";
import { MAX_FOTOS, OBSERVACIONES_MAX } from "./validacion";

const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";
/** Tiempo que se ve «Novedad guardada.» antes de volver a la parada. */
const VOLVER_MS = 2500;

/** Bultos sobre los que cabe una novedad: en ruta o con una novedad anterior (D-01, D-03). */
const REPORTABLE = new Set<EstadoLocal>(["en_ruta", "en_ruta_pendiente", "novedad_pendiente", "con_novedad", "reprogramado"]);

type CampoNovedad = "causa" | "fotos" | "nota" | "fecha";
const ORDEN: CampoNovedad[] = ["causa", "fotos", "nota", "fecha"];
type Errores = Partial<Record<CampoNovedad, string>>;

interface BorradorNovedad {
  causa: string;
  nota: string;
  fotos: ArrayBuffer[];
  acordo: boolean;
  fecha: string;
}

function Pantalla({ envio, children, accion }: { envio: string; children: ReactNode; accion?: ReactNode }) {
  return (
    <div className="min-h-dvh bg-white text-ink">
      <header
        className={cn("box-content flex h-14 items-center gap-2 border-b border-line bg-white pt-[env(safe-area-inset-top)]", LADOS)}
      >
        <Boton asChild variante="fantasma" tamano="pwa" className="-ml-3 px-3">
          <Link to={`/parada/${envio}`}>
            <ChevronLeft className="size-6" aria-hidden="true" />
            <span className="sr-only">{TEXTOS_NOVEDAD.volver}</span>
          </Link>
        </Boton>
        <h1 className="font-display text-2xl font-bold text-navy-900">{TEXTOS_NOVEDAD.titulo}</h1>
      </header>
      <main className={cn("flex flex-col gap-6 pt-4", accion ? "pb-40" : "pb-[max(2rem,env(safe-area-inset-bottom))]", LADOS)}>
        {children}
      </main>
      {accion ? <BarraAccion>{accion}</BarraAccion> : null}
    </div>
  );
}

function IrAMiHoja() {
  return (
    <Boton asChild variante="secundario" tamano="pwa">
      <Link to="/">{TEXTOS_NOVEDAD.irAMiHoja}</Link>
    </Boton>
  );
}

export default function Novedad() {
  const { envioId: envio = "" } = useParams();
  const navegar = useNavigate();
  const [intento, setIntento] = useState(0);
  const local = useRutaLocal(intento);
  const ruta = local.estado === "con-ruta" ? local.ruta : undefined;
  const parada = ruta?.paradas.find((p) => p.envio_id === envio);
  const cerrada = ruta?.hoja?.estado === "CERRADA";
  const bultos = local.estado === "con-ruta" && !cerrada ? local.bultos.filter((b) => b.envio_id === envio && REPORTABLE.has(b.estado_local)) : [];
  // Una ruta guardada por la app de 3.3 no trae causas: el tipo no lo refleja en tiempo de ejecución.
  const causas = ruta?.causas;

  const [causa, setCausa] = useState("");
  const [nota, setNota] = useState("");
  const [fotos, setFotos] = useState<ArrayBuffer[]>([]);
  const [acordo, setAcordo] = useState(false);
  const [fecha, setFecha] = useState("");
  const [errores, setErrores] = useState<Errores>({});
  const [guardando, setGuardando] = useState(false);
  const [fallo, setFallo] = useState(false);
  const [guardada, setGuardada] = useState(false);
  const [posicion, setPosicion] = useState<ResultadoGps | undefined>(undefined);

  const elegida = causas?.find((c) => c.codigo === causa);
  const exigeFoto = Boolean(elegida?.exige_foto);
  const exigeNota = Boolean(elegida?.exige_nota);
  const listo = Boolean(parada && causas?.length);
  // D-02, D-12, IN-02: una sola lectura y solo con la ruta iniciada, bultos que reportar y la hoja sin cerrar.
  const pedirUbicacion = listo && bultos.length > 0 && !cerrada && !guardada;
  const clave = `novedad:${ruta?.fecha ?? ""}:${envio}`;
  const hoy = hoyBogota();
  // D-15 (ADR-034 §10-§11): la fecha máxima la da la API por parada. Sin ella (ventana vencida o ruta de antes de 3.5)
  // no se ofrece fecha: queda REPROGRAMADO sin fecha y la decide el coordinador. La API revalida (regla 5).
  const hasta = parada?.reprogramar_hasta ?? null;

  useEffect(() => {
    if (!pedirUbicacion) return;
    let activo = true;
    void tomarPosicion().then((p) => {
      if (activo) setPosicion(p);
    });
    return () => {
      activo = false;
    };
  }, [pedirUbicacion]);

  // Vuelta de la cámara (Android puede recargar la página): lo que haya en el borrador.
  useEffect(() => {
    if (!listo) return;
    let activo = true;
    leerBorrador<BorradorNovedad>(clave).then(
      (b) => {
        if (!activo || !b) return;
        setCausa(b.causa);
        setNota(b.nota);
        setFotos(b.fotos);
        setAcordo(b.acordo);
        setFecha(b.fecha);
      },
      () => {},
    );
    return () => {
      activo = false;
    };
  }, [listo, clave]);

  useEffect(() => {
    if (!guardada) return;
    const t = setTimeout(() => navegar(`/parada/${envio}`), VOLVER_MS);
    return () => clearTimeout(t);
  }, [guardada, navegar, envio]);

  function limpiar(campo: CampoNovedad) {
    setErrores((e) => (e[campo] ? { ...e, [campo]: undefined } : e));
  }

  function enfocar(campo: CampoNovedad) {
    const el = document.querySelector<HTMLElement>(`[data-campo="${campo}"]`);
    (el?.querySelector<HTMLElement>("input:not([type=file]),textarea,button,[role=radio]") ?? el)?.focus();
  }

  async function guardar() {
    if (!parada || guardando) return;
    const e: Errores = {};
    if (!elegida) e.causa = TEXTOS_NOVEDAD.eligeCausa;
    if (exigeFoto && fotos.length === 0) e.fotos = TEXTOS_NOVEDAD.faltaFoto;
    if (exigeNota && !nota.trim()) e.nota = TEXTOS_NOVEDAD.faltaNota;
    if (acordo && hasta && fecha && (fecha < hoy || fecha > hasta)) e.fecha = textoFechaFuera(hasta);
    setErrores(e);
    const primero = ORDEN.find((k) => e[k]);
    if (primero || !elegida) {
      if (primero) enfocar(primero);
      return;
    }
    setGuardando(true);
    setFallo(false);
    try {
      await registrarNovedad({
        envio_id: envio,
        bultos: bultos.map((b) => b.bulto_id),
        causa: elegida.codigo,
        nota: nota.trim() || null,
        fotos: exigeFoto ? fotos.slice(0, MAX_FOTOS) : [],
        ubicacion: posicion ?? { falta: "SIN_POSICION" },
        ...(acordo ? (hasta && fecha ? { fecha_acordada: fecha } : { reprogramar: true }) : {}),
      });
      await borrarBorrador(clave).catch(() => {});
      setGuardada(true);
    } catch {
      setFallo(true);
    } finally {
      setGuardando(false);
    }
  }

  if (guardada) {
    return (
      <Pantalla
        envio={envio}
        accion={
          <Boton asChild tamano="pwa-principal">
            <Link to={`/parada/${envio}`}>{TEXTOS_NOVEDAD.volver}</Link>
          </Boton>
        }
      >
        <Aviso tipo="ok" className="text-lg font-bold">
          {TEXTOS_NOVEDAD.guardada}
        </Aviso>
        <p className="text-base text-ink">{TEXTOS_NOVEDAD.guardadaAyuda}</p>
      </Pantalla>
    );
  }

  if (local.estado === "error") {
    return (
      <Pantalla envio={envio}>
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={() => setIntento((n) => n + 1)}>
              {TEXTOS_NOVEDAD.reintentar}
            </Boton>
          }
        >
          {TEXTOS_NOVEDAD.falloRuta}
        </Aviso>
      </Pantalla>
    );
  }

  if (local.estado === "cargando") {
    return (
      <Pantalla envio={envio}>
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-14 w-full" />
          <Esqueleto className="h-14 w-full" />
          <Esqueleto className="h-14 w-full" />
          <Esqueleto className="h-14 w-full" />
        </div>
      </Pantalla>
    );
  }

  if (!parada || bultos.length === 0) {
    return (
      <Pantalla envio={envio}>
        <div role="status" className="flex flex-col gap-3 px-2 py-10 text-center">
          <p className="font-display text-xl font-bold text-navy-900">{parada ? TEXTOS_NOVEDAD.sinBultos : TEXTOS_NOVEDAD.noEsta}</p>
          <p className="text-base text-muted">
            {!parada ? TEXTOS_NOVEDAD.noEstaAyuda : cerrada ? TEXTOS_NOVEDAD.hojaCerrada : TEXTOS_NOVEDAD.sinBultosAyuda}
          </p>
          <IrAMiHoja />
        </div>
      </Pantalla>
    );
  }

  if (!causas?.length) {
    return (
      <Pantalla envio={envio}>
        <Aviso tipo="alerta" accion={<IrAMiHoja />}>
          {TEXTOS_NOVEDAD.sinCausas}
        </Aviso>
      </Pantalla>
    );
  }

  return (
    <Pantalla
      envio={envio}
      accion={
        <Boton tamano="pwa-principal" ocupado={guardando} onClick={() => void guardar()}>
          {TEXTOS_NOVEDAD.guardar}
        </Boton>
      }
    >
      {fallo ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={() => void guardar()}>
              {TEXTOS_NOVEDAD.reintentar}
            </Boton>
          }
        >
          {TEXTOS_NOVEDAD.falloGuardar}
        </Aviso>
      ) : null}

      <div className="flex flex-col gap-1">
        <p className="text-xl font-bold text-ink">{parada.destinatario ?? parada.guia_lucg}</p>
        {parada.destinatario ? <p className="text-base text-ink">{parada.guia_lucg}</p> : null}
        <p className="text-base text-muted">{bultos.map((b) => `${b.codigo_mostrado} · bulto ${b.posicion}`).join(", ")}</p>
      </div>

      <div data-campo="causa">
        <GrupoOpciones
          etiqueta={TEXTOS_NOVEDAD.causa}
          opciones={causas.map((c) => ({ valor: c.codigo, texto: c.nombre, detalle: c.categoria }))}
          valor={causa}
          alCambiar={(v) => {
            setCausa(v);
            limpiar("causa");
            setErrores((e) => ({ ...e, fotos: undefined, nota: undefined }));
          }}
          error={errores.causa}
        />
      </div>

      {exigeFoto ? (
        <div data-campo="fotos">
          <SeccionFotos
            key={causa === "DANO" ? "dano" : "fachada"}
            guia={parada.guia_lucg}
            fotos={fotos}
            onCambio={(f) => {
              setFotos(f);
              limpiar("fotos");
            }}
            guardarBorrador={() => guardarBorrador(clave, { causa, nota, fotos, acordo, fecha } satisfies BorradorNovedad)}
            error={errores.fotos}
            textoGuia={causa === "DANO" ? TEXTO_GUIA_DANO : TEXTO_GUIA_NOVEDAD}
          />
        </div>
      ) : null}

      <div data-campo="nota">
        <AreaTexto
          tamano="pwa"
          etiqueta={exigeNota ? TEXTOS_NOVEDAD.observacion : TEXTOS_NOVEDAD.observacionOpcional}
          maxLength={OBSERVACIONES_MAX}
          ayuda={`${nota.length} de ${OBSERVACIONES_MAX}`}
          value={nota}
          onChange={(e) => {
            setNota(e.target.value);
            limpiar("nota");
          }}
          error={errores.nota}
        />
      </div>

      <section className="flex flex-col gap-2" data-campo="fecha" aria-label={TEXTOS_NOVEDAD.acordeFecha}>
        <Casilla
          tamano="pwa"
          etiqueta={TEXTOS_NOVEDAD.acordeFecha}
          marcada={acordo}
          alCambiar={(m) => {
            setAcordo(m);
            limpiar("fecha");
          }}
        />
        {acordo && !hasta ? <p className="text-base text-ink">{TEXTOS_NOVEDAD.fechaLaDecideElCoordinador}</p> : null}
        {acordo && hasta ? (
          <Campo
            tamano="pwa"
            type="date"
            etiqueta={TEXTOS_NOVEDAD.fechaAcordada}
            ayuda={TEXTOS_NOVEDAD.fechaAyuda}
            min={hoy}
            max={hasta}
            value={fecha}
            onChange={(e) => {
              setFecha(e.target.value);
              limpiar("fecha");
            }}
            error={errores.fecha}
          />
        ) : null}
      </section>

      <section className="flex flex-col gap-2" aria-labelledby="ubicacion-titulo">
        <h2 id="ubicacion-titulo" className="font-display text-xl font-bold text-navy-900">
          Ubicación
        </h2>
        {posicion === undefined ? (
          <Aviso tipo="info">{TEXTOS_NOVEDAD.buscandoUbicacion}</Aviso>
        ) : "falta" in posicion ? (
          <Aviso tipo="alerta">{TEXTOS_NOVEDAD.sinUbicacion}</Aviso>
        ) : (
          <Aviso tipo="ok">Ubicación ± {Math.round(posicion.precision_m)} m</Aviso>
        )}
        <p className="text-sm text-muted">{TEXTOS_NOVEDAD.sinSenal}</p>
      </section>
    </Pantalla>
  );
}
