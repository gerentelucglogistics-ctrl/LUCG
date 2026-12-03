import { Aviso, Boton, EstadoLista, Esqueleto, Tarjeta, useEstadoDemo } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useEffect, useState } from "react";
import { useContadoresCola, useEnLinea } from "../cola/contadores";
import { sincronizar } from "../cola/sync";
import { db, type EventoPendiente } from "../db";
import { horaBogota } from "./formato";
import { Marco } from "./Marco";

const TEXTO_ERROR = "No pudimos leer la cola del teléfono. Toca «Reintentar».";
const DOS_HORAS_MS = 2 * 60 * 60 * 1000;

function Contador({ etiqueta, valor }: { etiqueta: string; valor: number }) {
  return (
    <div className="flex flex-col">
      <dd className="text-2xl font-bold tabular-nums text-navy-900">{valor}</dd>
      <dt className="text-base text-ink">{etiqueta}</dt>
    </div>
  );
}

export default function Cola() {
  const demo = useEstadoDemo();
  const enLinea = useEnLinea();
  const { porSincronizar, rechazados, fotosPorSubir, masAntiguo } = useContadoresCola();
  const [lista, setLista] = useState<EventoPendiente[] | null>(null);
  const [fallo, setFallo] = useState(false);
  const [intento, setIntento] = useState(0);
  const [ocupado, setOcupado] = useState(false);
  const [resultado, setResultado] = useState<"ok" | "sin-senal" | null>(null);
  const [ultimo, setUltimo] = useState<string | null>(() => localStorage.getItem("lucg.ultimo_intento"));

  const [ahora, setAhora] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setAhora(Date.now()), 60000);
    return () => clearInterval(t);
  }, []);

  useEffect(() => {
    const sub = liveQuery(() => db.eventos_pendientes.where("estado").equals("rechazado").toArray()).subscribe({
      next: (filas) => {
        setFallo(false);
        setLista(filas);
      },
      error: () => setFallo(true),
    });
    return () => sub.unsubscribe();
  }, [intento]);

  async function sincronizarAhora() {
    setResultado(null);
    if (!enLinea || demo === "sin-conexion") {
      setResultado("sin-senal");
      return;
    }
    setOcupado(true);
    localStorage.setItem("lucg.ultimo_intento", new Date().toISOString());
    setUltimo(localStorage.getItem("lucg.ultimo_intento"));
    try {
      const r = await sincronizar();
      setResultado(r.sinRed ? "sin-senal" : "ok");
    } catch {
      setResultado("sin-senal");
    } finally {
      setOcupado(false);
    }
  }

  const error = demo === "error" || fallo;
  const cargando = !error && (demo === "cargando" || lista === null);
  const sinPendientes = demo === "vacio" || porSincronizar === 0;
  const sinRechazados = demo === "vacio" || (lista?.length ?? 0) === 0;
  const hace2h = demo !== "vacio" && masAntiguo !== null && ahora - new Date(masAntiguo).getTime() > DOS_HORAS_MS;
  const mostrar = (n: number) => (demo === "vacio" ? 0 : n);

  return (
    <Marco
      titulo="Sincronización"
      atras="/prototipo/ruta"
      accion={
        <Boton tamano="pwa-principal" onClick={() => void sincronizarAhora()} ocupado={ocupado} disabled={ocupado || cargando || error}>
          {ocupado ? "Sincronizando…" : "Sincronizar ahora"}
        </Boton>
      }
    >
      {error ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={() => setIntento((n) => n + 1)}>
              Reintentar
            </Boton>
          }
        >
          {TEXTO_ERROR}
        </Aviso>
      ) : cargando ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-16 w-full" />
          <Esqueleto className="h-16 w-full" />
          <Esqueleto className="h-16 w-full" />
        </div>
      ) : (
        <>
          {hace2h ? <Aviso tipo="alerta">Tienes registros sin enviar desde hace más de 2 horas. Busca señal y abre la app.</Aviso> : null}
          {resultado === "ok" ? <Aviso tipo="ok">Todo sincronizado.</Aviso> : null}
          {resultado === "sin-senal" ? <Aviso tipo="alerta">No hay señal. Lo intentaremos de nuevo en 2 minutos.</Aviso> : null}
          <Tarjeta>
            <dl className="grid grid-cols-3 gap-3">
              <Contador etiqueta="Por sincronizar" valor={mostrar(porSincronizar)} />
              <Contador etiqueta="Rechazados" valor={mostrar(rechazados)} />
              <Contador etiqueta="Fotos por subir" valor={mostrar(fotosPorSubir)} />
            </dl>
          </Tarjeta>
          {ultimo ? <p className="text-base text-ink">Último intento: {horaBogota(ultimo)}</p> : null}
          {sinPendientes ? (
            <EstadoLista estado="vacio" titulo="No hay nada por sincronizar" instruccion="Todo lo que registraste ya llegó al sistema." />
          ) : null}
          {sinRechazados ? (
            <EstadoLista estado="vacio" titulo="No tienes registros rechazados" instruccion="Si el sistema rechaza un registro, aparecerá aquí con el motivo." />
          ) : (
            <ul className="flex flex-col gap-3">
              {(lista ?? []).map((e) => (
                <li key={e.id}>
                  <Aviso tipo="error">
                    <p className="font-bold">
                      {e.envio_ref} · {e.tipo}
                    </p>
                    <p>Rechazado: {e.motivo ?? "sin motivo"}. El coordinador lo revisará.</p>
                  </Aviso>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Marco>
  );
}
