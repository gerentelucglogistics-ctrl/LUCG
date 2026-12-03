import { Aviso, Boton, Campo, Casilla, Dialogo, EstadoLista, Esqueleto, Tarjeta, useEstadoDemo } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { datosDispositivo, obtenerDispositivoId } from "../cola/dispositivo";
import { CLAVE_MODELO, PASOS, marcarPaso, pasosHechos, registrarSol, resumenLecturas, type Paso, type ResumenLecturas } from "../cola/prueba";
import { reenviarUltimos } from "../cola/sync";
import { db } from "../db";
import { horaBogota } from "./formato";
import { MAX_MODELO } from "./limites";
import { Marco } from "./Marco";

const TEXTO_ERROR = "No pudimos leer los datos del teléfono. Toca «Reintentar».";
const CLAVE_REENVIO = "lucg.ultimo_reenvio";
const HORAS_ESPERA = 24;

interface DatosTelefono {
  modelo: string | null;
  sistema: string | null;
  navegador: string;
  persistente: boolean;
  usado: number | null;
}

interface Paso_ { id: Paso; etiqueta: string; ayuda?: string }

const ETIQUETAS: Paso_[] = [
  { id: "modo_avion", etiqueta: "Activar modo avión" },
  {
    id: "escaneo_sin_red",
    etiqueta: "Escanear los bultos sin red",
    ayuda: "Con el modo avión puesto, abre «Recibir bultos» y escanea las 12 etiquetas de la hoja; prueba también las guías IMILE y con poca luz.",
  },
  { id: "diez_entregas", etiqueta: "Registrar 10 entregas" },
  { id: "cierre_forzado", etiqueta: "Cerrar la app a la fuerza" },
  { id: "reinicio", etiqueta: "Reiniciar el teléfono", ayuda: "Márcalo al abrir la app después de reiniciar. Luego ciérrala y no la abras en 24 horas." },
  {
    id: "espera_24h",
    etiqueta: "Esperar 24 horas sin abrir la app",
    ayuda: "Márcalo al volver a abrir la app, pasadas 24 horas desde «Reiniciar el teléfono» y todavía en modo avión.",
  },
  { id: "reconexion", etiqueta: "Quitar modo avión y abrir la app" },
  { id: "reenvio", etiqueta: "Reenviar los últimos 10 eventos" },
];

function megas(bytes: number | null): string {
  return bytes === null ? "No disponible" : `${(bytes / 1048576).toFixed(1)} MB`;
}

function textoResultado(r: { aceptado: number; duplicado: number; rechazado: number }): string {
  const total = r.aceptado + r.duplicado + r.rechazado;
  return total === 0 ? "No hay eventos enviados para reenviar." : `${r.duplicado} duplicado · ${r.aceptado} aceptado · ${r.rechazado} rechazado`;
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
  const demo = useEstadoDemo();
  const [datos, setDatos] = useState<DatosTelefono | null>(null);
  const [fallo, setFallo] = useState(false);
  const [modelo, setModelo] = useState(() => localStorage.getItem(CLAVE_MODELO) ?? "");
  const [hechos, setHechos] = useState<Record<string, string>>({});
  const [lecturas, setLecturas] = useState<{ resumen: ResumenLecturas; recientes: { leyo: boolean; ms: number | null }[] } | null>(null);
  const [ahora, setAhora] = useState(() => Date.now());
  const [confirmar, setConfirmar] = useState(false);
  const [reenviando, setReenviando] = useState(false);
  const [reenvio, setReenvio] = useState<string | null>(() => localStorage.getItem(CLAVE_REENVIO));
  const [falloAccion, setFalloAccion] = useState<string | null>(null);

  const cargar = useCallback(() => {
    setFallo(false);
    (async () => {
      const d = await datosDispositivo();
      // Pitfall 14: la persistencia se pide aquí, dentro de la app instalada.
      if (navigator.storage?.persist) await navigator.storage.persist().catch(() => false);
      const persistente = (await navigator.storage?.persisted?.().catch(() => false)) ?? false;
      const estimado = await navigator.storage?.estimate?.().catch(() => undefined);
      setDatos({ ...d, persistente, usado: estimado?.usage ?? null });
    })().catch(() => setFallo(true));
  }, []);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- los setState de `cargar` ocurren después de await (lectura del navegador)
    cargar();
  }, [cargar]);

  useEffect(() => {
    const sub = liveQuery(async () => {
      const [h, resumen, filas] = await Promise.all([pasosHechos(), resumenLecturas(), db.pasos_prueba.where("paso").equals("lectura").toArray()]);
      const recientes = filas
        .sort((a, b) => b.hecho_en.localeCompare(a.hecho_en))
        .slice(0, 5)
        .map((f) => f.datos as { leyo: boolean; ms: number | null });
      return { h, resumen, recientes };
    }).subscribe({
      next: ({ h, resumen, recientes }) => {
        setHechos(h);
        setLecturas({ resumen, recientes });
      },
      error: () => setFallo(true),
    });
    return () => sub.unsubscribe();
  }, []);

  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 60000);
    return () => clearInterval(t);
  }, []);

  const siguiente = PASOS.find((p) => !hechos[p]);
  const faltanHoras = (() => {
    if (!hechos.reinicio || hechos.espera_24h) return null;
    const falta = HORAS_ESPERA * 3600000 - (ahora - new Date(hechos.reinicio).getTime());
    return falta > 0 ? Math.ceil(falta / 3600000) : null;
  })();

  async function marcar(paso: Paso) {
    setFalloAccion(null);
    try {
      if (paso === "reenvio") {
        await marcarPaso("reenvio", { resultado: reenvio });
      } else {
        await marcarPaso(paso);
      }
    } catch {
      setFalloAccion("No pudimos guardar el paso en el teléfono. Intenta de nuevo.");
    }
  }

  async function reenviar() {
    setConfirmar(false);
    setFalloAccion(null);
    setReenviando(true);
    try {
      const texto = textoResultado(await reenviarUltimos(10));
      localStorage.setItem(CLAVE_REENVIO, texto);
      setReenvio(texto);
    } catch {
      setFalloAccion("No hay señal. Intenta de nuevo cuando tengas red.");
    } finally {
      setReenviando(false);
    }
  }

  async function responderSol(si: boolean) {
    setFalloAccion(null);
    try {
      await registrarSol(si);
    } catch {
      setFalloAccion("No pudimos guardar la respuesta en el teléfono. Intenta de nuevo.");
    }
  }

  const error = demo === "error" || fallo;
  const cargando = !error && (demo === "cargando" || datos === null);
  const sinLecturas = demo === "vacio" || (lecturas?.resumen.leidas ?? 0) + (lecturas?.resumen.noLeidas ?? 0) === 0;
  const resumen = lecturas?.resumen;

  return (
    <Marco titulo="Prueba de campo" atras="/prototipo/ruta">
      {error ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={cargar}>
              Reintentar
            </Boton>
          }
        >
          {TEXTO_ERROR}
        </Aviso>
      ) : cargando ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-12 w-full" />
        </div>
      ) : (
        <>
          {datos?.modelo ? null : (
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
              {datos?.modelo ? <Fila etiqueta="Modelo" valor={datos.modelo} /> : null}
              <Fila etiqueta="Sistema" valor={datos?.sistema ?? "No disponible"} />
              <Fila etiqueta="Navegador" valor={datos?.navegador ?? "No disponible"} />
              <Fila etiqueta="Identificador del teléfono" valor={obtenerDispositivoId()} />
              <Fila etiqueta="Versión de la app" valor={__APP_VERSION__} />
              <Fila etiqueta="Almacenamiento persistente" valor={datos?.persistente ? "Sí" : "No"} />
              <Fila etiqueta="Espacio usado" valor={megas(datos?.usado ?? null)} />
            </dl>
          </Tarjeta>

          {falloAccion ? <Aviso tipo="error">{falloAccion}</Aviso> : null}

          <ol className="flex flex-col gap-3">
            {ETIQUETAS.map((p) => {
              const hecho = hechos[p.id];
              return (
                <li key={p.id} className="flex flex-col gap-1">
                  <Casilla tamano="pwa" disabled marcada={Boolean(hecho)} alCambiar={() => {}} etiqueta={hecho ? `${p.etiqueta} · ${horaBogota(hecho)}` : p.etiqueta} />
                  {p.ayuda && !hecho ? <p className="pl-9 text-base text-ink">{p.ayuda}</p> : null}
                  {p.id === "espera_24h" && faltanHoras !== null ? <p className="pl-9 text-base font-bold text-ink">Faltan {faltanHoras} h</p> : null}
                  {p.id === "escaneo_sin_red" && !hecho ? (
                    <div className="pl-9">
                      <Boton variante="secundario" tamano="pwa" onClick={() => navegar("/prototipo/recepcion")}>
                        Ir a recibir bultos
                      </Boton>
                    </div>
                  ) : null}
                  {siguiente === p.id ? (
                    <div className="pl-9">
                      <Boton tamano="pwa" onClick={() => void marcar(p.id)}>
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
            <h2 id="reenvio" className="text-xl font-bold text-navy-900">
              Reenvío del lote
            </h2>
            <Boton variante="secundario" tamano="pwa" ocupado={reenviando} disabled={reenviando} onClick={() => setConfirmar(true)}>
              Reenviar los últimos 10 eventos
            </Boton>
            {reenvio ? <p className="text-base text-ink">Resultado: {reenvio}</p> : null}
          </section>

          <section className="flex flex-col gap-2" role="group" aria-labelledby="sol">
            <h2 id="sol" className="text-xl font-bold text-navy-900">
              ¿Se lee bien al sol?
            </h2>
            <div className="flex gap-3">
              <Boton variante="secundario" tamano="pwa" onClick={() => void responderSol(true)}>
                Sí
              </Boton>
              <Boton variante="secundario" tamano="pwa" onClick={() => void responderSol(false)}>
                No
              </Boton>
            </div>
            {hechos.sol ? <p className="text-base text-ink">Respuesta guardada a las {horaBogota(hechos.sol)}.</p> : null}
          </section>

          <section className="flex flex-col gap-2" aria-labelledby="lecturas">
            <h2 id="lecturas" className="text-xl font-bold text-navy-900">
              Registro de escaneos
            </h2>
            {sinLecturas ? (
              <EstadoLista estado="vacio" titulo="Aún no hay lecturas" instruccion="Toca «Probar escáner» para registrar una." />
            ) : (
              <>
                <p className="text-base tabular-nums text-ink">
                  Leídas: {resumen?.leidas} · No leídas: {resumen?.noLeidas} · Promedio: {resumen?.msPromedio ?? "—"} ms · Máximo: {resumen?.msMaximo ?? "—"} ms
                </p>
                <ul className="flex flex-col text-base text-ink">
                  {(lecturas?.recientes ?? []).map((l, i) => (
                    <li key={i}>
                      {l.leyo ? "Leyó" : "No leyó"} · {l.ms ?? "—"} ms
                    </li>
                  ))}
                </ul>
              </>
            )}
            <Boton variante="secundario" tamano="pwa" onClick={() => navegar("/prototipo/recepcion")}>
              Probar escáner
            </Boton>
          </section>
        </>
      )}

      <Dialogo
        abierto={confirmar}
        alCambiarAbierto={setConfirmar}
        titulo="¿Reenviar los últimos 10 eventos?"
        descripcion="Es parte de la prueba: el sistema debe responder que ya los tenía."
        apilado
        pie={
          <>
            <Boton variante="secundario" tamano="pwa" onClick={() => setConfirmar(false)}>
              Volver a la prueba
            </Boton>
            <Boton tamano="pwa" onClick={() => void reenviar()}>
              Reenviar 10 eventos
            </Boton>
          </>
        }
      />
    </Marco>
  );
}
