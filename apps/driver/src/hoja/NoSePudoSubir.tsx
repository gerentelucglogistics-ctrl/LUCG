// «No se pudo subir» (D-14, R43): los rechazados no vistos del usuario de la sesión, con el motivo en palabras simples.
// No se reintentan: el servidor ya decidió. «Entendido» solo los marca vistos; se borran después con los datos de su
// día (D-09). Se lee de Dexie con liveQuery: la lista cambia sola cuando la sincronización rechaza algo.
import { Aviso, Boton, EstadoLista } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useEffect, useState, type ReactNode } from "react";
import { conReintento } from "../cola/almacen";
import { db, type EventoPendiente } from "../db";
import { TEXTOS, TEXTOS_NO_SUBIDOS, textoMotivo } from "./textos";

/** Rechazados no vistos del usuario de la sesión, en el orden en que se registraron. */
async function leerNoSubidos(): Promise<EventoPendiente[]> {
  const usuario = (await db.meta.get("usuario_id"))?.valor;
  const filas = await db.eventos_pendientes.where("estado").equals("rechazado").toArray();
  return filas.filter((e) => !e.visto && e.usuario_id === usuario).sort((a, b) => a.seq - b.seq);
}

export function NoSePudoSubir() {
  const [lista, setLista] = useState<EventoPendiente[] | null>(null);
  const [fallo, setFallo] = useState(false);
  const [intento, setIntento] = useState(0);
  const [falloMarcar, setFalloMarcar] = useState<string | null>(null);

  useEffect(() => {
    const sub = liveQuery(leerNoSubidos).subscribe({
      next: (filas) => {
        setFallo(false);
        setLista(filas);
      },
      error: () => setFallo(true),
    });
    return () => sub.unsubscribe();
  }, [intento]);

  async function entendido(id: string) {
    setFalloMarcar(null);
    try {
      await conReintento(() => db.eventos_pendientes.update(id, { visto: true }));
    } catch {
      setFalloMarcar(id);
    }
  }

  let contenido: ReactNode;
  if (fallo) {
    contenido = (
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" tamano="pwa" onClick={() => setIntento((n) => n + 1)}>
            {TEXTOS.reintentar}
          </Boton>
        }
      >
        {TEXTOS_NO_SUBIDOS.error}
      </Aviso>
    );
  } else if (lista === null) {
    contenido = <EstadoLista estado="cargando" forma="tarjetas" />;
  } else if (lista.length === 0) {
    contenido = <EstadoLista estado="vacio" titulo={TEXTOS_NO_SUBIDOS.vacio} instruccion={TEXTOS_NO_SUBIDOS.vacioAyuda} />;
  } else {
    contenido = (
      <ul className="flex flex-col gap-3">
        {lista.map((e) => (
          <li key={e.id} className="flex flex-col gap-2">
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={() => void entendido(e.id)}>
                  {TEXTOS_NO_SUBIDOS.entendido}
                  <span className="sr-only"> {e.codigo_mostrado}</span>
                </Boton>
              }
            >
              <p className="font-bold">{e.guia}</p>
              <p>{e.codigo_mostrado}</p>
              <p>{textoMotivo(e.motivo, e.tipo)}</p>
            </Aviso>
            {falloMarcar === e.id ? <Aviso tipo="alerta">{TEXTOS_NO_SUBIDOS.falloEntendido}</Aviso> : null}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <section aria-label={TEXTOS_NO_SUBIDOS.titulo} className="flex flex-col gap-3">
      <h2 className="font-display text-xl font-bold text-navy-900">{TEXTOS_NO_SUBIDOS.titulo}</h2>
      {contenido}
    </section>
  );
}

