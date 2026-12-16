// Lista guiada de la prueba humana de 3.2 (D-19, pregunta abierta 3): solo existe en dev (`PROTOTIPOS` en main.tsx) y
// lleva `data-prototipo` para que el build de prod demuestre que no está. Adaptada de la lista de 0.3 (D-21).
import { Aviso, Boton, Campo, Casilla, Esqueleto, Tarjeta } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { datosDispositivo, obtenerDispositivoId } from "../cola/dispositivo";
import { reenviarUltimos } from "../cola/sync";
import { horaBogota } from "../hoja/formato";
import { PASOS_3_2, contarRecepciones, marcarPaso, pasosHechos, type Paso, type PasoHecho } from "./pasos";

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
    const sub = liveQuery(() => Promise.all([pasosHechos(), contarRecepciones()])).subscribe({
      next: ([h, n]) => {
        setHechos(h);
        setRecepciones(n);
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
      <div className="flex h-8 items-center bg-estado-info-fondo px-4 text-sm font-bold text-ink">Solo en dev · prueba de la fase 3.2</div>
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
      </main>
    </div>
  );
}
