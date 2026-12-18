// Lista guiada de las pruebas humanas: la de 3.2 (D-19, pregunta abierta 3) y la compuerta H3 de 3.5 (D-13, D-14). Solo
// existe en dev (`PROTOTIPOS` en main.tsx) y lleva `data-prototipo` para que el build de prod demuestre que no está.
// Adaptada de la lista de 0.3 (D-21). Nunca guarda códigos leídos ni datos del destinatario.
import { Aviso, Boton, Campo, Casilla, Esqueleto, Tarjeta } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { datosDispositivo, obtenerDispositivoId } from "../cola/dispositivo";
import { reenviarUltimos } from "../cola/sync";
import { TEXTO_GUIA_FOTOS, TEXTO_GUIA_NOVEDAD } from "../entrega/GuiaFotos";
import { horaBogota } from "../hoja/formato";
import {
  PASOS_3_2,
  PASOS_3_5,
  contarRecepciones,
  marcarPaso,
  pasosHechos,
  type Paso3_2 as Paso,
  type Paso3_5,
  type PasoHecho,
} from "./pasos";

const MAX_MODELO = 60;
const CLAVE_MODELO = "lucg.modelo_escrito";
const CLAVE_REENVIO = "lucg.ultimo_reenvio";
const RECEPCIONES = 5;
const LADOS = "pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]";

const ETIQUETAS: Record<Paso, { etiqueta: string; ayuda?: string }> = {
  modo_avion: { etiqueta: "Activar modo avión" },
  cinco_recepciones: {
    etiqueta: `Recibir ${RECEPCIONES} bultos sin red`,
    ayuda: `Con el modo avión puesto, vuelve a «Mi hoja» y escanea ${RECEPCIONES} bultos.`,
  },
  cierre_forzado: { etiqueta: "Cerrar la app a la fuerza", ayuda: "Ciérrala desde las apps recientes del teléfono." },
  reapertura: { etiqueta: "Abrir la app de nuevo", ayuda: "Sigue sin red. Las recepciones deben seguir en el teléfono." },
  reconexion: { etiqueta: "Quitar modo avión" },
  todo_subido: { etiqueta: "Ver «Todo subido»", ayuda: "Espera a que el contador de la cabecera diga «Todo subido»." },
  reenvio: { etiqueta: "Reenviar lo último", ayuda: "Toca «Reenviar lo último»: todo debe volver como duplicado." },
  persist: { etiqueta: "Anotar si el almacenamiento es persistente" },
};

/** Compuerta H3 (3.5): qué hacer y qué debe verse, en palabras simples. */
const ETIQUETAS_3_5: Record<Paso3_5, { etiqueta: string; ayuda: string }> = {
  iphone_sin_instalar_bloquea: {
    etiqueta: "iPhone sin instalar: solo pide instalar",
    ayuda: "En Safari, sin instalar la app, solo se ve «Instala la app para trabajar». Márcalo ya con la app instalada. En Android no aplica.",
  },
  recepcion_sin_senal_cierre_forzado: {
    etiqueta: "Recibir sin señal, cerrar a la fuerza y volver a abrir",
    ayuda: "Con modo avión, escanea los bultos en «Mi hoja», cierra la app desde las recientes y ábrela de nuevo: no se pierde nada. Sigue la prueba 3.2 de arriba.",
  },
  lista_3_2_completa: {
    etiqueta: "Prueba 3.2 completa",
    ayuda: "Los 8 pasos de arriba deben estar hechos. Al marcarlo se guarda si el almacenamiento es persistente.",
  },
  como_llegar_llamar_whatsapp: {
    etiqueta: "«Cómo llegar», «Llamar» y «WhatsApp»",
    ayuda: "En una parada, cada botón abre Maps, el marcador del teléfono y WhatsApp con el número del destinatario.",
  },
  iniciar_ruta: { etiqueta: "Iniciar la ruta", ayuda: "Toca «Iniciar ruta» en «Mi hoja». Los bultos quedan «En ruta»." },
  entrega_con_firma: { etiqueta: "Entrega completa con firma", ayuda: "Entrega todos los bultos de una parada con foto y la firma del receptor." },
  entrega_parcial: { etiqueta: "Entrega parcial", ayuda: "Desmarca un bulto: la app avisa que la entrega es parcial y solo entrega los marcados." },
  novedad_con_foto: { etiqueta: "Novedad con foto", ayuda: "Reporta «Destinatario ausente» con la foto de la fachada." },
  reprogramacion_fecha_maxima: {
    etiqueta: "Reprogramar con la fecha máxima",
    ayuda: "Marca «Acordé otra fecha»: el calendario no deja pasar de la fecha máxima. Si no hay fecha, dice que la decide el coordinador.",
  },
  segunda_visita: { etiqueta: "Segunda visita", ayuda: "Vuelve a la parada reprogramada y entrégala: se ve el segundo intento." },
  entrega_con_recaudo: { etiqueta: "Entrega con recaudo", ayuda: "En una parada con cobro, marca que recibiste el efectivo y entrega." },
  todo_subido: { etiqueta: "Ver «Todo subido»", ayuda: "Con señal, espera a que la cabecera diga «Todo subido» y no queden fotos por subir." },
  conflicto_lo_revisa: {
    etiqueta: "Rechazo que revisa el coordinador",
    ayuda: "Sin señal, registra algo que la consola ya cambió (por ejemplo, la hoja cerrada). Al subir, «No se pudo subir» dice «El coordinador lo revisa».",
  },
  camara_sin_galeria: { etiqueta: "La cámara no abre la galería", ayuda: "Al tomar una foto se abre la cámara, nunca la galería de fotos." },
  guia_antes_de_la_camara: {
    etiqueta: "Guía antes de la cámara",
    ayuda: `Antes de abrir la cámara se ve la guía. En la entrega: «${TEXTO_GUIA_FOTOS}» En la novedad: «${TEXTO_GUIA_NOVEDAD}»`,
  },
  marca_de_agua_guia_hora: {
    etiqueta: "Marca de agua con guía y hora",
    ayuda: "La miniatura de la foto tomada muestra la franja con la guía y la hora. Toma una captura de pantalla de la miniatura.",
  },
  gps_rural_sin_bloqueo: { etiqueta: "Ubicación en zona rural", ayuda: "Sin GPS o con señal débil, la entrega y la novedad se guardan igual." },
  firma_con_el_dedo: { etiqueta: "Firma con el dedo", ayuda: "El receptor firma con el dedo; la firma se ve completa y se puede borrar y repetir." },
};

interface DatosTelefono {
  modelo: string | null;
  sistema: string | null;
  navegador: string;
  persistente: boolean;
}

const siNo = (v: boolean) => (v ? "Sí" : "No");

function textoResultado(r: { aceptado: number; duplicado: number; rechazado: number }): string {
  return r.aceptado + r.duplicado + r.rechazado === 0
    ? "No hay eventos enviados para reenviar."
    : `${r.duplicado} duplicado · ${r.aceptado} aceptado · ${r.rechazado} rechazado`;
}

function detalle(paso: Paso, hecho: PasoHecho): string {
  const base = `${ETIQUETAS[paso].etiqueta} · ${horaBogota(hecho.hecho_en)}`;
  return paso === "persist" && typeof hecho.datos.persistente === "boolean" ? `${base} · ${siNo(hecho.datos.persistente)}` : base;
}

function Fila({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-base font-bold text-ink">{etiqueta}</dt>
      <dd className="break-all text-base text-ink">{valor}</dd>
    </div>
  );
}

export default function ListaGuiada() {
  const navegar = useNavigate();
  const [datos, setDatos] = useState<DatosTelefono | null>(null);
  const [fallo, setFallo] = useState(false);
  const [modelo, setModelo] = useState(() => localStorage.getItem(CLAVE_MODELO) ?? "");
  const [hechos, setHechos] = useState<Partial<Record<Paso, PasoHecho>>>({});
  const [hechos35, setHechos35] = useState<Partial<Record<Paso3_5, PasoHecho>>>({});
  const [recepciones, setRecepciones] = useState(0);
  const [reenviando, setReenviando] = useState(false);
  const [reenvio, setReenvio] = useState<string | null>(() => localStorage.getItem(CLAVE_REENVIO));
  const [falloAccion, setFalloAccion] = useState<string | null>(null);
  // «Reintentar» también vuelve a suscribir la lectura de la cola (una liveQuery con error no se recupera sola).
  const [intento, setIntento] = useState(0);

  const cargar = useCallback(() => {
    setFallo(false);
    setDatos(null);
    (async () => {
      const d = await datosDispositivo();
      // Pitfall 14: la persistencia se pide dentro de la app instalada y se registra el resultado (D-18).
      if (navigator.storage?.persist) await navigator.storage.persist().catch(() => false);
      const persistente = (await navigator.storage?.persisted?.().catch(() => false)) ?? false;
      setDatos({ ...d, persistente });
    })().catch(() => setFallo(true));
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- los setState de `cargar` ocurren después de await (lectura del navegador)
    cargar();
  }, [cargar]);

  useEffect(() => {
    const sub = liveQuery(() => Promise.all([pasosHechos("3.2"), contarRecepciones(), pasosHechos("3.5")])).subscribe({
      next: ([h, n, h35]) => {
        setHechos(h);
        setRecepciones(n);
        setHechos35(h35);
      },
      error: () => setFallo(true),
    });
    return () => sub.unsubscribe();
  }, [intento]);

  const siguiente = PASOS_3_2.find((p) => !hechos[p]);

  async function marcar(paso: Paso) {
    setFalloAccion(null);
    const extra = paso === "persist" ? { persistente: datos?.persistente ?? false } : paso === "reenvio" ? { resultado: reenvio } : {};
    try {
      await marcarPaso(paso, extra);
    } catch {
      setFalloAccion("No pudimos guardar el paso en el teléfono. Intenta de nuevo.");
    }
  }

  /** D-13: el primer paso de 3.5 que se marca en el teléfono guarda su userAgent; `lista_3_2_completa`, persist(). */
  async function marcar35(paso: Paso3_5) {
    setFalloAccion(null);
    try {
      const extra: Record<string, unknown> = Object.keys(hechos35).length === 0 ? { user_agent: navigator.userAgent } : {};
      if (paso === "lista_3_2_completa") {
        extra.persistente = (await navigator.storage?.persisted?.().catch(() => false)) ?? false;
        extra.pasos_3_2_hechos = PASOS_3_2.filter((p) => hechos[p]).length;
      }
      await marcarPaso(paso, extra, "3.5");
    } catch {
      setFalloAccion("No pudimos guardar el paso en el teléfono. Intenta de nuevo.");
    }
  }

  async function reenviar() {
    setFalloAccion(null);
    setReenviando(true);
    try {
      const texto = textoResultado(await reenviarUltimos(RECEPCIONES));
      localStorage.setItem(CLAVE_REENVIO, texto);
      setReenvio(texto);
    } catch {
      setFalloAccion("No hay señal. Intenta de nuevo cuando tengas red.");
    } finally {
      setReenviando(false);
    }
  }

  return (
    <div data-prototipo="lucg" className="min-h-dvh bg-white text-ink">
      <div className="flex h-8 items-center bg-estado-info-fondo px-4 text-sm font-bold text-ink">Solo en dev · pruebas de las fases 3.2 y 3.5</div>
      <main className={`flex flex-col gap-4 pt-[max(1rem,env(safe-area-inset-top))] pb-8 ${LADOS}`}>
        <div className="flex items-center justify-between gap-2">
          <h1 className="font-display text-2xl font-bold text-navy-900">Prueba guiada</h1>
          <Boton variante="secundario" tamano="pwa" onClick={() => navegar("/")}>
            Ir a Mi hoja
          </Boton>
        </div>

        {fallo ? (
          <Aviso
            tipo="error"
            accion={
              <Boton
                variante="secundario"
                tamano="pwa"
                onClick={() => {
                  setIntento((n) => n + 1);
                  cargar();
                }}
              >
                Reintentar
              </Boton>
            }
          >
            No pudimos leer los datos del teléfono. Toca «Reintentar».
          </Aviso>
        ) : datos === null ? (
          <div role="status" className="flex flex-col gap-3">
            <span className="sr-only">Cargando…</span>
            <Esqueleto className="h-12 w-full" />
            <Esqueleto className="h-12 w-full" />
            <Esqueleto className="h-12 w-full" />
          </div>
        ) : (
          <>
            {datos.modelo ? null : (
              <Campo
                tamano="pwa"
                etiqueta="Modelo"
                ayuda="Tu navegador no lo entrega. Escríbelo, por ejemplo «iPhone 13»."
                maxLength={MAX_MODELO}
                value={modelo}
                onChange={(e) => {
                  setModelo(e.target.value);
                  localStorage.setItem(CLAVE_MODELO, e.target.value);
                }}
                autoComplete="off"
              />
            )}
            <Tarjeta>
              <dl className="flex flex-col gap-3">
                {datos.modelo ? <Fila etiqueta="Modelo" valor={datos.modelo} /> : null}
                <Fila etiqueta="Sistema" valor={datos.sistema ?? "No disponible"} />
                <Fila etiqueta="Navegador" valor={datos.navegador} />
                <Fila etiqueta="Identificador del teléfono" valor={obtenerDispositivoId()} />
                <Fila etiqueta="Versión de la app" valor={__APP_VERSION__} />
                <Fila etiqueta="Almacenamiento persistente" valor={siNo(datos.persistente)} />
              </dl>
            </Tarjeta>
          </>
        )}

        {falloAccion ? <Aviso tipo="error">{falloAccion}</Aviso> : null}

        <h2 className="font-display text-xl font-bold text-navy-900">Prueba 3.2</h2>
        <ol aria-label="Pasos de la prueba" className="flex flex-col gap-3">
          {PASOS_3_2.map((p) => {
            const hecho = hechos[p];
            const { etiqueta, ayuda } = ETIQUETAS[p];
            return (
              <li key={p} className="flex flex-col gap-1">
                <Casilla tamano="pwa" disabled marcada={Boolean(hecho)} alCambiar={() => {}} etiqueta={hecho ? detalle(p, hecho) : etiqueta} />
                {ayuda && !hecho ? <p className="pl-9 text-base text-ink">{ayuda}</p> : null}
                {p === "cinco_recepciones" ? (
                  <p className="pl-9 text-base font-bold tabular-nums text-ink">
                    Recepciones en el teléfono: {recepciones} de {RECEPCIONES}
                  </p>
                ) : null}
                {siguiente === p ? (
                  <div className="pl-9">
                    <Boton tamano="pwa" onClick={() => void marcar(p)}>
                      Marcar paso como hecho
                    </Boton>
                  </div>
                ) : null}
              </li>
            );
          })}
        </ol>
        {siguiente === undefined ? <Aviso tipo="ok">Completaste los 8 pasos de la prueba.</Aviso> : null}

        <section className="flex flex-col gap-2" aria-labelledby="reenvio">
          <h2 id="reenvio" className="font-display text-xl font-bold text-navy-900">
            Reenvío
          </h2>
          <Boton variante="secundario" tamano="pwa" ocupado={reenviando} disabled={reenviando} onClick={() => void reenviar()}>
            Reenviar lo último
          </Boton>
          {reenvio ? <p className="text-base text-ink">Resultado: {reenvio}</p> : null}
        </section>

        <section className="flex flex-col gap-3" aria-labelledby="compuerta-3-5">
          <h2 id="compuerta-3-5" className="font-display text-xl font-bold text-navy-900">
            Compuerta 3.5
          </h2>
          <p className="text-base text-ink">Sigue los pasos en orden en cada teléfono. Marca cada uno cuando lo veas.</p>
          <ol aria-label="Pasos de la compuerta 3.5" className="flex flex-col gap-3">
            {PASOS_3_5.map((p) => {
              const hecho = hechos35[p];
              const { etiqueta, ayuda } = ETIQUETAS_3_5[p];
              return (
                <li key={p} className="flex flex-col gap-1">
                  <Casilla
                    tamano="pwa"
                    disabled
                    marcada={Boolean(hecho)}
                    alCambiar={() => {}}
                    etiqueta={hecho ? `${etiqueta} · ${horaBogota(hecho.hecho_en)}` : etiqueta}
                  />
                  {hecho ? null : (
                    <>
                      <p className="pl-9 text-base text-ink">{ayuda}</p>
                      <div className="pl-9">
                        <Boton variante="secundario" tamano="pwa" onClick={() => void marcar35(p)}>
                          Marcar como hecho<span className="sr-only"> {etiqueta}</span>
                        </Boton>
                      </div>
                    </>
                  )}
                </li>
              );
            })}
          </ol>
          {PASOS_3_5.every((p) => hechos35[p]) ? <Aviso tipo="ok">Completaste los {PASOS_3_5.length} pasos de la compuerta.</Aviso> : null}
        </section>
      </main>
    </div>
  );
}
