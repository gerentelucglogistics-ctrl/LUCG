import { Aviso, Boton, Campo, Casilla, GrupoOpciones, PanelFirma, Esqueleto, useEstadoDemo } from "@lucg/ui";
import SignaturePad from "signature_pad";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { borrarBorrador, guardarBorrador, leerBorrador } from "../cola/borrador";
import { registrarEntrega } from "../cola/eventos";
import { tomarPosicion, type Posicion } from "../cola/gps";
import { digitos, pesos } from "./formato";
import { MAX_NOMBRE, MAX_VALOR } from "./limites";
import { Marco } from "./Marco";
import { SeccionFotos } from "./SeccionFotos";
import { useParada } from "./useParada";

const TEXTO_ERROR_GUARDAR = "No pudimos guardar la entrega en el teléfono.";
const ALTO_FIRMA = 200;

type PuntosFirma = ReturnType<SignaturePad["toData"]>;
interface BorradorEntrega {
  desmarcados: string[];
  tipo: string;
  nombre: string;
  fotos: ArrayBuffer[];
  recibido: string;
  firma: PuntosFirma;
}
type Errores = { tipo?: string; nombre?: string; firma?: string; bultos?: string };

/** Exporta la firma a JPEG sobre fondo blanco (el lienzo es transparente). */
function firmaAJpeg(origen: HTMLCanvasElement): Promise<ArrayBuffer> {
  const c = document.createElement("canvas");
  c.width = origen.width;
  c.height = origen.height;
  const ctx = c.getContext("2d");
  if (!ctx) return Promise.reject(new Error("FIRMA_SIN_CANVAS"));
  ctx.fillStyle = "#fff";
  ctx.fillRect(0, 0, c.width, c.height);
  ctx.drawImage(origen, 0, 0);
  return new Promise((ok, mal) => c.toBlob((b) => (b ? ok(b.arrayBuffer()) : mal(new Error("FIRMA_NO_CODIFICADA"))), "image/jpeg", 0.85));
}

export default function Entrega() {
  const { id } = useParams();
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const { carga, releer } = useParada(id);
  const parada = carga.tipo === "ok" ? carga.parada : null;
  const catalogos = carga.tipo === "ok" ? carga.catalogos : null;

  const [desmarcados, setDesmarcados] = useState<string[]>([]);
  const [tipo, setTipo] = useState("");
  const [nombre, setNombre] = useState("");
  const [fotos, setFotos] = useState<ArrayBuffer[]>([]);
  const [recibidoEditado, setRecibidoEditado] = useState<string | null>(null);
  const [errores, setErrores] = useState<Errores>({});
  const [guardando, setGuardando] = useState(false);
  const [fallo, setFallo] = useState(false);
  const [exito, setExito] = useState<string | null>(null);
  // undefined: todavía buscando; null: sin ubicación.
  const [posicion, setPosicion] = useState<Posicion | null | undefined>(undefined);
  const buscando = posicion === undefined;

  const lienzo = useRef<HTMLCanvasElement>(null);
  const pad = useRef<SignaturePad | null>(null);
  const firmaRestaurada = useRef<PuntosFirma>([]);
  const secciones = useRef<Record<string, HTMLElement | null>>({});
  const clave = `entrega:${id}`;
  // Todos los bultos vienen marcados; el valor recibido parte del valor a cobrar (menos toques).
  const marcados = parada ? parada.bultos.map((b) => b.bulto_ref).filter((r) => !desmarcados.includes(r)) : [];
  const recibido = recibidoEditado ?? (parada?.recaudo != null ? String(parada.recaudo) : "");

  // Al llegar la parada: todos los bultos marcados, o lo que haya en el borrador (vuelta de la cámara, Pitfall 4).
  const listo = Boolean(parada);
  useEffect(() => {
    if (!parada) return;
    let activo = true;
    const todos = parada.bultos.map((b) => b.bulto_ref);
    leerBorrador<BorradorEntrega>(clave).then(
      (b) => {
        if (!activo || !b) return;
        setDesmarcados(b.desmarcados.filter((m) => todos.includes(m)));
        setTipo(b.tipo);
        setNombre(b.nombre);
        setFotos(b.fotos);
        setRecibidoEditado(b.recibido);
        firmaRestaurada.current = b.firma;
        if (pad.current && b.firma.length) pad.current.fromData(b.firma);
      },
      () => {},
    );
    return () => {
      activo = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- solo cuando llega la parada
  }, [listo, clave]);

  // Ubicación: nunca bloquea la entrega (Pitfall 13).
  useEffect(() => {
    let activo = true;
    tomarPosicion().then((p) => {
      if (activo) setPosicion(p);
    });
    return () => {
      activo = false;
    };
  }, []);

  // Lienzo de firma: se ajusta a la densidad de píxeles y conserva el trazo al redimensionar.
  useEffect(() => {
    const c = lienzo.current;
    if (!c || !listo) return;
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
  }, [listo]);

  async function borradorActual() {
    await guardarBorrador(clave, {
      desmarcados,
      tipo,
      nombre,
      fotos,
      recibido,
      firma: pad.current?.toData() ?? [],
    } satisfies BorradorEntrega);
  }

  function enfocar(clave: keyof Errores) {
    const el = secciones.current[clave];
    (el?.querySelector<HTMLElement>("input,button,[role=radio]") ?? el)?.focus();
  }

  async function confirmar() {
    if (!parada || guardando) return;
    const e: Errores = {};
    if (marcados.length === 0) e.bultos = "Marca al menos un bulto.";
    if (!tipo) e.tipo = "Elige quién recibe.";
    if (!nombre.trim()) e.nombre = "Escribe el nombre de quien recibe.";
    if (!pad.current || pad.current.isEmpty()) e.firma = "Falta la firma.";
    setErrores(e);
    const primero = (["bultos", "tipo", "nombre", "firma"] as const).find((k) => e[k]);
    if (primero) {
      enfocar(primero);
      return;
    }
    setGuardando(true);
    setFallo(false);
    try {
      const firma = await firmaAJpeg(lienzo.current!);
      await registrarEntrega({
        envio_ref: parada.envio_ref,
        bultos_entregados: marcados,
        bultos_total: parada.bultos.length,
        tipo_receptor: tipo,
        nombre_receptor: nombre.trim(),
        firma,
        fotos,
        coordenadas: posicion ?? null,
        recaudo: parada.recaudo != null ? { esperado: parada.recaudo, recibido: Number(digitos(recibido) || 0) } : null,
      });
      await borrarBorrador(clave).catch(() => {});
      // Guardar no es enviar: el envío lo informa el contador de la cola, no navigator.onLine.
      setExito(navigator.onLine ? "Entrega guardada." : "Entrega guardada. Se enviará cuando haya señal.");
    } catch {
      setFallo(true);
    } finally {
      setGuardando(false);
    }
  }

  useEffect(() => {
    if (!exito) return;
    const t = setTimeout(() => navegar("/prototipo/ruta"), 2500);
    return () => clearTimeout(t);
  }, [exito, navegar]);

  const cargando = demo === "cargando" || carga.tipo === "cargando";
  const errorCarga = carga.tipo === "error";
  const errorGuardar = demo === "error" || fallo;
  const alternar = (ref: string, marcada: boolean) => setDesmarcados((d) => (marcada ? d.filter((x) => x !== ref) : [...d, ref]));

  const formulario = parada && catalogos && !cargando && !errorCarga;
  return (
    <Marco
      titulo="Entregar"
      atras={`/prototipo/parada/${id}`}
      accion={
        formulario && !exito ? (
          <Boton tamano="pwa-principal" ocupado={guardando} onClick={() => void confirmar()}>
            Confirmar entrega
          </Boton>
        ) : exito ? (
          <Boton tamano="pwa-principal" onClick={() => navegar("/prototipo/ruta")}>
            Volver a mi ruta
          </Boton>
        ) : undefined
      }
    >
      {errorCarga ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={releer}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar la parada. Toca «Reintentar».
        </Aviso>
      ) : !formulario ? (
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-24 w-full" />
          <Esqueleto className="h-48 w-full" />
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-48 w-full" />
        </div>
      ) : (
        <>
          {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
          {errorGuardar && !exito ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={() => void confirmar()}>
                  Reintentar
                </Boton>
              }
            >
              {TEXTO_ERROR_GUARDAR} Toca «Reintentar».
            </Aviso>
          ) : null}
          <p className="text-xl font-bold text-ink">{parada.destinatario}</p>

          <section className="flex flex-col gap-1" aria-labelledby="bultos-titulo" ref={(el) => void (secciones.current.bultos = el)}>
            <h2 id="bultos-titulo" className="text-xl font-bold text-navy-900">
              Bultos
            </h2>
            {parada.bultos.map((b) => (
              <Casilla key={b.bulto_ref} tamano="pwa" etiqueta={b.bulto_ref} marcada={marcados.includes(b.bulto_ref)} alCambiar={(m) => alternar(b.bulto_ref, m)} />
            ))}
            {errores.bultos ? (
              <p role="alert" className="text-base text-estado-error">
                {errores.bultos}
              </p>
            ) : null}
            {marcados.length > 0 && marcados.length < parada.bultos.length ? (
              <Aviso tipo="alerta">
                Entrega parcial: {marcados.length} de {parada.bultos.length} bultos. Los demás siguen contigo.
              </Aviso>
            ) : null}
          </section>

          <div ref={(el) => void (secciones.current.tipo = el)}>
            <GrupoOpciones
              etiqueta="¿Quién recibe?"
              opciones={catalogos.tipos_receptor.map((t) => ({ valor: t.codigo, texto: t.nombre }))}
              valor={tipo}
              alCambiar={(v) => {
                setTipo(v);
                setErrores((x) => ({ ...x, tipo: undefined }));
              }}
              error={errores.tipo}
            />
          </div>

          <div ref={(el) => void (secciones.current.nombre = el)}>
            <Campo
              tamano="pwa"
              etiqueta="Nombre de quien recibe"
              maxLength={MAX_NOMBRE}
              value={nombre}
              onChange={(e) => {
                setNombre(e.target.value);
                setErrores((x) => ({ ...x, nombre: undefined }));
              }}
              error={errores.nombre}
              autoComplete="off"
            />
          </div>

          <section className="flex flex-col gap-2" aria-labelledby="firma-titulo">
            <h2 id="firma-titulo" className="text-xl font-bold text-navy-900">
              Firma
            </h2>
            <div ref={(el) => void (secciones.current.firma = el)}>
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

          <SeccionFotos envioRef={parada.envio_ref} fotos={fotos} setFotos={setFotos} guardarBorrador={borradorActual} />

          {parada.recaudo != null ? (
            <section className="flex flex-col gap-2" aria-labelledby="recaudo-titulo">
              <h2 id="recaudo-titulo" className="text-xl font-bold text-navy-900">
                Recaudo
              </h2>
              <p className="text-xl font-bold text-ink">Valor a cobrar: {pesos(parada.recaudo)}</p>
              <Campo
                tamano="pwa"
                etiqueta="Valor recibido"
                inputMode="numeric"
                maxLength={MAX_VALOR}
                value={recibido}
                onChange={(e) => setRecibidoEditado(e.target.value)}
                autoComplete="off"
              />
            </section>
          ) : null}

          <section className="flex flex-col gap-2" aria-labelledby="ubicacion-titulo">
            <h2 id="ubicacion-titulo" className="text-xl font-bold text-navy-900">
              Ubicación
            </h2>
            {buscando ? (
              <Aviso tipo="info">Buscando ubicación…</Aviso>
            ) : posicion ? (
              <Aviso tipo="ok">Ubicación tomada (± {Math.round(posicion.precision)} m)</Aviso>
            ) : (
              <Aviso tipo="alerta">Sin ubicación: la entrega se guarda igual.</Aviso>
            )}
          </section>
        </>
      )}
    </Marco>
  );
}
