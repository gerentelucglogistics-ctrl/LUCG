// Pantalla de entrega del repartidor (R42, D-06, D-09..D-14), recuperada del prototipo de 0.3. Lee la ruta guardada en
// Dexie y registra la entrega en la cola sin red (cola/entrega.ts). Solo refleja `reglas_entrega` y los límites de forma
// del payload; el servidor revalida todo (regla 5). El caso común (un bulto, sin recaudo) es: receptor, nombre,
// documento, foto y guardar.
import { AreaTexto, Aviso, BarraAccion, Boton, Campo, Casilla, Esqueleto, GrupoOpciones, PanelFirma, cn } from "@lucg/ui";
import { ChevronLeft } from "lucide-react";
import SignaturePad from "signature_pad";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { guardarBorrador, leerBorrador } from "../cola/borrador";
import { claveBorradorEntrega, cobraRecaudo, registrarEntrega } from "../cola/entrega";
import { tomarPosicion, type ResultadoGps } from "../cola/gps";
import type { BultoRuta, RutaGuardada } from "../db";
import { pesos } from "../hoja/formato";
import { useRutaLocal } from "../hoja/useRutaLocal";
import { SeccionFotos } from "./SeccionFotos";
import {
  DOCUMENTO_NUMERICO,
  NOMBRE_MAX,
  OBSERVACIONES_MAX,
  ORDEN_CAMPOS,
  TIPOS_DOCUMENTO,
  normalizarDocumento,
  validarEntrega,
  type CampoEntrega,
} from "./validacion";

const ALTO_FIRMA = 200;
const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";

type PuntosFirma = ReturnType<SignaturePad["toData"]>;
/**
 * Lo que se guarda antes de abrir la cámara (Pitfall 6). Lleva el documento: registrarEntrega lo borra al guardar, y si
 * la entrega se abandona solo lo recupera el mismo usuario, en la misma ruta y dentro de la vigencia (CR-01).
 */
interface BorradorEntrega {
  desmarcados: string[];
  receptor: string;
  nombre: string;
  documento_tipo: string;
  documento: string;
  observaciones: string;
  fotos: ArrayBuffer[];
  firma: PuntosFirma;
  recibido: boolean;
}
type Errores = Partial<Record<CampoEntrega, string>>;
type ReglasEntrega = RutaGuardada["paradas"][number]["reglas_entrega"];

/** Bultos que el repartidor puede entregar: en ruta o con una novedad del día (reintento, 3.4 D-03). */
const ENTREGABLE = new Set<BultoRuta["estado_local"]>(["en_ruta", "en_ruta_pendiente", "novedad_pendiente", "con_novedad", "reprogramado"]);

/** Exporta la firma a JPEG sobre fondo blanco (el lienzo es transparente). */
function firmaAJpeg(origen: HTMLCanvasElement): Promise<ArrayBuffer> {
  const c = document.createElement("canvas");
  c.width = origen.width;
  c.height = origen.height;
  const ctx = c.getContext("2d");
  if (!ctx) return Promise.reject(new Error("FIRMA_SIN_CANVAS"));
  ctx.fillStyle = "#fff"; // fondo del papel, no un color de marca
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.drawImage(origen, 0, 0);
  return new Promise((ok, mal) => c.toBlob((b) => (b ? ok(b.arrayBuffer()) : mal(new Error("FIRMA_NO_CODIFICADA"))), "image/jpeg", 0.85));
}

function Titulo({ id, children }: { id: string; children: string }) {
  return (
    <h2 id={id} className="font-display text-xl font-bold text-navy-900">
      {children}
    </h2>
  );
}

/** Cabecera y márgenes de «Mi hoja» (zonas seguras de iOS). */
function Pantalla({ envio, children, accion }: { envio: string; children: ReactNode; accion?: ReactNode }) {
  return (
    <div className="min-h-dvh bg-white text-ink">
      <header
        className={cn("box-content flex h-14 items-center gap-2 border-b border-line bg-white pt-[env(safe-area-inset-top)]", LADOS)}
      >
        <Boton asChild variante="fantasma" tamano="pwa" className="-ml-3 px-3">
          <Link to={`/parada/${envio}`}>
            <ChevronLeft className="size-6" aria-hidden="true" />
            <span className="sr-only">Volver a la parada</span>
          </Link>
        </Boton>
        <h1 className="font-display text-2xl font-bold text-navy-900">Entregar</h1>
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
      <Link to="/">Ir a «Mi hoja»</Link>
    </Boton>
  );
}

export default function Entrega() {
  const { envioId: envio = "" } = useParams();
  const [intento, setIntento] = useState(0);
  const local = useRutaLocal(intento);
  const parada = local.estado === "con-ruta" ? local.ruta.paradas.find((p) => p.envio_id === envio) : undefined;
  // Con la hoja CERRADA no se entrega ni se pide la ubicación (3.4 D-12); el servidor rechazaría HOJA_CERRADA.
  const cerrada = local.estado === "con-ruta" && local.ruta.hoja?.estado === "CERRADA";
  const bultos = local.estado === "con-ruta" && !cerrada ? local.bultos.filter((b) => b.envio_id === envio && ENTREGABLE.has(b.estado_local)) : [];
  // Una ruta guardada por la app de 3.2 no trae reglas: el tipo no lo refleja en tiempo de ejecución.
  const reglas: ReglasEntrega | undefined = parada?.reglas_entrega;
  const firmaRequerida = Boolean(reglas?.firma_requerida);
  const fotoRequerida = Boolean(reglas?.evidencias_requeridas.includes("foto"));

  const [desmarcados, setDesmarcados] = useState<string[]>([]);
  const [receptor, setReceptor] = useState("");
  const [nombre, setNombre] = useState("");
  const [documentoTipo, setDocumentoTipo] = useState("");
  const [documento, setDocumento] = useState("");
  const [observaciones, setObservaciones] = useState("");
  const [fotos, setFotos] = useState<ArrayBuffer[]>([]);
  const [recibido, setRecibido] = useState(false);
  const [errores, setErrores] = useState<Errores>({});
  const [guardando, setGuardando] = useState(false);
  const [fallo, setFallo] = useState(false);
  const [guardada, setGuardada] = useState(false);
  // undefined: todavía buscando.
  const [posicion, setPosicion] = useState<ResultadoGps | undefined>(undefined);
  // ¿Esta entrega lleva el cobro? La misma regla que usa registrarEntrega (D-15): undefined mientras se lee.
  const [cobra, setCobra] = useState<boolean | "error" | undefined>(undefined);

  const lienzo = useRef<HTMLCanvasElement>(null);
  const pad = useRef<SignaturePad | null>(null);
  const firmaRestaurada = useRef<PuntosFirma>([]);
  // El borrador es de esta ruta (fecha) y del usuario de la sesión, y vence (CR-01).
  const clave = claveBorradorEntrega(local.estado === "con-ruta" ? local.ruta.fecha : "", envio);
  const marcados = bultos.map((b) => b.bulto_id).filter((id) => !desmarcados.includes(id));
  const listo = Boolean(parada && reglas);
  const estadosEnvio = local.estado === "con-ruta" ? local.bultos.filter((b) => b.envio_id === envio).map((b) => b.estado_local).join() : "";

  // Ubicación: una lectura al abrir, solo con bultos que entregar y la hoja sin cerrar; nunca bloquea (D-03, D-04, IN-02).
  const pedirUbicacion = listo && bultos.length > 0 && !guardada;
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

  // Cobro: se vuelve a preguntar si cambia el estado local de los bultos del envío.
  useEffect(() => {
    if (!listo || guardada) return;
    let activo = true;
    cobraRecaudo(envio).then(
      (c) => activo && setCobra(c),
      () => activo && setCobra("error"),
    );
    return () => {
      activo = false;
    };
  }, [envio, listo, estadosEnvio, guardada, intento]);

  // Al llegar la parada: lo que haya en el borrador (vuelta de la cámara, Pitfall 6).
  useEffect(() => {
    if (!listo) return;
    let activo = true;
    leerBorrador<BorradorEntrega>(clave).then(
      (b) => {
        if (!activo || !b) return;
        setDesmarcados(b.desmarcados);
        setReceptor(b.receptor);
        setNombre(b.nombre);
        setDocumentoTipo(b.documento_tipo);
        setDocumento(b.documento);
        setObservaciones(b.observaciones);
        setFotos(b.fotos);
        setRecibido(b.recibido);
        firmaRestaurada.current = b.firma;
        if (pad.current && b.firma.length) pad.current.fromData(b.firma);
      },
      () => {},
    );
    return () => {
      activo = false;
    };
  }, [listo, clave]);

  // Lienzo de firma: densidad de píxeles y trazo conservado al redimensionar. Solo si la cuenta exige firma (D-12).
  const conFirma = listo && firmaRequerida && !guardada;
  useEffect(() => {
    const c = lienzo.current;
    if (!c || !conFirma) return;
    const tinta = getComputedStyle(document.documentElement).getPropertyValue("--color-ink").trim() || "black"; // token de marca
    const p = new SignaturePad(c, { penColor: tinta, minWidth: 1, maxWidth: 3 });
    pad.current = p;
    const ajustar = () => {
      const datos = p.isEmpty() ? firmaRestaurada.current : p.toData();
      const ratio = Math.max(window.devicePixelRatio || 1, 1);
      c.width = c.offsetWidth * ratio;
      c.height = ALTO_FIRMA * ratio;
      c.getContext("2d")?.scale(ratio, ratio);
      p.clear();
      if (datos.length) p.fromData(datos);
    };
    ajustar();
    const alTerminarTrazo = () => setErrores((e) => (e.firma ? { ...e, firma: undefined } : e));
    p.addEventListener("endStroke", alTerminarTrazo);
    window.addEventListener("resize", ajustar);
    return () => {
      window.removeEventListener("resize", ajustar);
      p.removeEventListener("endStroke", alTerminarTrazo);
      p.off();
      pad.current = null;
    };
  }, [conFirma]);

  async function borradorActual() {
    await guardarBorrador(clave, {
      desmarcados,
      receptor,
      nombre,
      documento_tipo: documentoTipo,
      documento,
      observaciones,
      fotos,
      firma: pad.current?.toData() ?? firmaRestaurada.current,
      recibido,
    } satisfies BorradorEntrega);
  }

  function limpiar(campo: CampoEntrega) {
    setErrores((e) => (e[campo] ? { ...e, [campo]: undefined } : e));
  }

  function enfocar(campo: CampoEntrega) {
    const el = document.querySelector<HTMLElement>(`[data-campo="${campo}"]`);
    (el?.querySelector<HTMLElement>("input:not([type=file]),textarea,button,[role=radio],[role=checkbox]") ?? el)?.focus();
  }

  const cobrar = cobra === true;

  async function guardar() {
    if (!parada || !reglas || guardando || cobra === undefined || cobra === "error") return;
    const lista = validarEntrega({
      bultos: marcados.length,
      receptor,
      nombre,
      documento_tipo: documentoTipo,
      documento,
      observaciones,
      fotos: fotos.length,
      fotoRequerida,
      firmaFalta: firmaRequerida && (!pad.current || pad.current.isEmpty()),
      recaudoFalta: cobrar && !recibido,
    });
    const e: Errores = {};
    for (const x of lista) e[x.campo] ??= x.mensaje;
    setErrores(e);
    const primero = ORDEN_CAMPOS.find((k) => e[k]);
    if (primero) {
      enfocar(primero);
      return;
    }
    setGuardando(true);
    setFallo(false);
    try {
      const firma = firmaRequerida && lienzo.current ? await firmaAJpeg(lienzo.current) : null;
      await registrarEntrega({
        envio_id: envio,
        bultos: marcados,
        receptor: { tipo: receptor, nombre: nombre.trim(), documento_tipo: documentoTipo, documento: normalizarDocumento(documento) },
        observaciones: observaciones.trim() || null,
        fotos,
        firma,
        ubicacion: posicion ?? { falta: "SIN_POSICION" },
        recaudo: cobrar && recibido,
      });
      setGuardada(true);
    } catch {
      setFallo(true);
    } finally {
      setGuardando(false);
    }
  }

  if (guardada) {
    return (
      <Pantalla envio={envio} accion={<IrAMiHojaPrincipal />}>
        <Aviso tipo="ok" className="text-lg font-bold">
          Entregada · por subir
        </Aviso>
        <p className="text-base text-ink">La entrega quedó guardada en el teléfono. Se sube sola cuando haya señal.</p>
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
              Reintentar
            </Boton>
          }
        >
          No pudimos leer la ruta guardada. Toca «Reintentar».
        </Aviso>
      </Pantalla>
    );
  }

  if (local.estado === "cargando") {
    return (
      <Pantalla envio={envio}>
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-24 w-full" />
          <Esqueleto className="h-48 w-full" />
          <Esqueleto className="h-12 w-full" />
        </div>
      </Pantalla>
    );
  }

  if (!parada || bultos.length === 0) {
    return (
      <Pantalla envio={envio}>
        <div role="status" className="flex flex-col gap-3 px-2 py-10 text-center">
          <p className="font-display text-xl font-bold text-navy-900">
            {parada ? "No hay bultos en ruta para entregar" : "Esta parada no está en tu ruta"}
          </p>
          <p className="text-base text-muted">
            {!parada
              ? "Actualiza la ruta en «Mi hoja»."
              : cerrada
                ? "Tu hoja ya está cerrada. Si falta algo, avisa al coordinador."
                : "Inicia la ruta en «Mi hoja» o revisa si ya los entregaste."}
          </p>
          <IrAMiHoja />
        </div>
      </Pantalla>
    );
  }

  if (!reglas) {
    return (
      <Pantalla envio={envio}>
        <Aviso tipo="alerta" accion={<IrAMiHoja />}>
          Descarga la ruta otra vez para entregar. Toca «Actualizar» en «Mi hoja».
        </Aviso>
      </Pantalla>
    );
  }

  const varios = bultos.length > 1;
  const parcial = marcados.length > 0 && marcados.length < bultos.length;
  const alternar = (id: string, marcada: boolean) => {
    setDesmarcados((d) => (marcada ? d.filter((x) => x !== id) : [...d, id]));
    limpiar("bultos");
  };

  return (
    <Pantalla
      envio={envio}
      accion={
        <Boton tamano="pwa-principal" ocupado={guardando || cobra === undefined} disabled={cobra === "error"} onClick={() => void guardar()}>
          Guardar entrega
        </Boton>
      }
    >
      {fallo ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={() => void guardar()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos guardar la entrega en el teléfono. Toca «Reintentar».
        </Aviso>
      ) : null}
      {cobra === "error" ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={() => setIntento((n) => n + 1)}>
              Reintentar
            </Boton>
          }
        >
          No pudimos leer el recaudo de la parada. Toca «Reintentar».
        </Aviso>
      ) : null}

      <div className="flex flex-col gap-1">
        <p className="text-xl font-bold text-ink">{parada.destinatario ?? parada.guia_lucg}</p>
        {parada.destinatario ? <p className="text-base text-ink">{parada.guia_lucg}</p> : null}
        {parada.direccion ? <p className="text-base text-muted">{parada.direccion}</p> : null}
      </div>

      <section className="flex flex-col gap-1" aria-labelledby="bultos-titulo" data-campo="bultos">
        <Titulo id="bultos-titulo">{varios ? "Bultos" : "Bulto"}</Titulo>
        {varios ? (
          bultos.map((b) => (
            <Casilla
              key={b.bulto_id}
              tamano="pwa"
              etiqueta={`${b.codigo_mostrado} · bulto ${b.posicion}`}
              marcada={marcados.includes(b.bulto_id)}
              alCambiar={(m) => alternar(b.bulto_id, m)}
            />
          ))
        ) : (
          <p className="text-base text-ink">
            {bultos[0].codigo_mostrado} · bulto {bultos[0].posicion}
          </p>
        )}
        {errores.bultos ? (
          <p role="alert" className="text-base text-estado-error">
            {errores.bultos}
          </p>
        ) : null}
        {parcial ? (
          <Aviso tipo="alerta">
            Entrega parcial: {marcados.length} de {bultos.length} bultos. Los demás siguen contigo.
          </Aviso>
        ) : null}
      </section>

      <div data-campo="receptor">
        <GrupoOpciones
          etiqueta="¿Quién recibe?"
          opciones={reglas.receptores.map((r) => ({ valor: r.codigo, texto: r.nombre }))}
          valor={receptor}
          alCambiar={(v) => {
            setReceptor(v);
            limpiar("receptor");
          }}
          error={errores.receptor}
        />
      </div>

      <div data-campo="nombre">
        <Campo
          tamano="pwa"
          etiqueta="Nombre de quien recibe"
          maxLength={NOMBRE_MAX}
          value={nombre}
          onChange={(e) => {
            setNombre(e.target.value);
            limpiar("nombre");
          }}
          error={errores.nombre}
          autoComplete="off"
        />
      </div>

      <div data-campo="documento_tipo">
        <GrupoOpciones
          etiqueta="Tipo de documento"
          opciones={TIPOS_DOCUMENTO.map((t) => ({ valor: t.codigo, texto: t.nombre, detalle: t.codigo === t.nombre ? undefined : t.codigo }))}
          valor={documentoTipo}
          alCambiar={(v) => {
            setDocumentoTipo(v);
            limpiar("documento_tipo");
          }}
          error={errores.documento_tipo}
        />
      </div>

      <div data-campo="documento">
        <Campo
          tamano="pwa"
          etiqueta="Número de documento"
          ayuda="Se digita. Nunca le tomes foto al documento."
          inputMode={DOCUMENTO_NUMERICO.has(documentoTipo) ? "numeric" : "text"}
          value={documento}
          onChange={(e) => {
            setDocumento(e.target.value);
            limpiar("documento");
          }}
          error={errores.documento}
          autoComplete="off"
        />
      </div>

      <div data-campo="fotos">
        <SeccionFotos
          guia={parada.guia_lucg}
          fotos={fotos}
          onCambio={(f) => {
            setFotos(f);
            limpiar("fotos");
          }}
          guardarBorrador={borradorActual}
          error={errores.fotos}
        />
      </div>

      {firmaRequerida ? (
        <section className="flex flex-col gap-2" aria-labelledby="firma-titulo">
          <Titulo id="firma-titulo">Firma</Titulo>
          <div data-campo="firma">
            <PanelFirma
              refLienzo={lienzo}
              alBorrar={() => {
                pad.current?.clear();
                firmaRestaurada.current = [];
              }}
              error={errores.firma}
            />
          </div>
        </section>
      ) : null}

      {cobrar && parada.recaudo ? (
        <section className="flex flex-col gap-2" aria-labelledby="recaudo-titulo" data-campo="recaudo">
          <Titulo id="recaudo-titulo">Recaudo</Titulo>
          <Casilla
            tamano="pwa"
            etiqueta={`Recibí ${pesos(Number(parada.recaudo))} en efectivo`}
            marcada={recibido}
            alCambiar={(m) => {
              setRecibido(m);
              limpiar("recaudo");
            }}
          />
          {errores.recaudo ? (
            <p role="alert" className="text-base text-estado-error">
              {errores.recaudo}
            </p>
          ) : null}
        </section>
      ) : null}

      <div data-campo="observaciones">
        <AreaTexto
          tamano="pwa"
          etiqueta="Observaciones (opcional)"
          maxLength={OBSERVACIONES_MAX}
          ayuda={`${observaciones.length} de ${OBSERVACIONES_MAX}`}
          value={observaciones}
          onChange={(e) => {
            setObservaciones(e.target.value);
            limpiar("observaciones");
          }}
          error={errores.observaciones}
        />
      </div>

      <section className="flex flex-col gap-2" aria-labelledby="ubicacion-titulo">
        <Titulo id="ubicacion-titulo">Ubicación</Titulo>
        {posicion === undefined ? (
          <Aviso tipo="info">Buscando ubicación…</Aviso>
        ) : "falta" in posicion ? (
          <Aviso tipo="alerta">Sin ubicación: la entrega se guarda igual.</Aviso>
        ) : (
          <Aviso tipo="ok">Ubicación ± {Math.round(posicion.precision_m)} m</Aviso>
        )}
      </section>
    </Pantalla>
  );
}

function IrAMiHojaPrincipal() {
  return (
    <Boton asChild tamano="pwa-principal">
      <Link to="/">Volver a «Mi hoja»</Link>
    </Boton>
  );
}
