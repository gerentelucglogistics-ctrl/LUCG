// «No se pudo subir» (D-14, R43): los rechazados no vistos del usuario de la sesión, con el motivo en palabras simples.
// No se reintentan: el servidor ya decidió. «Entendido» solo los marca vistos; se borran después con los datos de su
// día (D-09). También las fotos y firmas que el servidor no aceptó (WR-04): «Entendido» borra sus bytes del teléfono.
// Rechazo con conflicto (3.5, D-10): el servidor lo guardó en la bandeja del coordinador (`conflicto`, lo decide el
// servidor). Se muestra como alerta «El coordinador lo revisa» y «Entendido» también solo lo marca visto: sus fotos
// siguen en `fotos_pendientes` y suben solas (Pitfall 12); esta pantalla nunca las toca.
// Se lee de Dexie con liveQuery: la lista cambia sola cuando la sincronización rechaza algo.
import { Aviso, Boton, EstadoLista } from "@lucg/ui";
import { liveQuery } from "dexie";
import { useEffect, useState, type ReactNode } from "react";
import { conReintento } from "../cola/almacen";
import { db, type EventoPendiente, type FotoPendiente } from "../db";
import { TEXTOS, TEXTOS_NO_SUBIDOS, textoMotivo } from "./textos";

/** Foto o firma rechazada, solo metadatos (la lista no guarda los bytes). */
interface FotoRechazada {
  id: string;
  clase: FotoPendiente["clase"];
  guia?: string;
}
interface NoSubidos {
  items: EventoPendiente[];
  fotos: FotoRechazada[];
}

/** Rechazados no vistos del usuario de la sesión, en el orden en que se registraron, y sus fotos rechazadas (WR-04). */
async function leerNoSubidos(): Promise<NoSubidos> {
  const usuario = (await db.meta.get("usuario_id"))?.valor;
  const filas = await db.eventos_pendientes.where("estado").equals("rechazado").toArray();
  const fotos: FotoRechazada[] = [];
  await db.fotos_pendientes
    .where("estado")
    .equals("rechazada")
    .filter((f) => f.usuario_id === usuario)
    .each((f) => void fotos.push({ id: f.id, clase: f.clase, guia: f.guia }));
  return { items: filas.filter((e) => !e.visto && e.usuario_id === usuario).sort((a, b) => a.seq - b.seq), fotos };
}

export function NoSePudoSubir() {
  const [lista, setLista] = useState<NoSubidos | null>(null);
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

  /** La foto o firma rechazada no se puede subir: visto el aviso, se borran sus bytes (WR-04). */
  async function entendidoFoto(id: string) {
    setFalloMarcar(null);
    try {
      await conReintento(() => db.fotos_pendientes.delete(id));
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
  } else if (lista.items.length === 0 && lista.fotos.length === 0) {
    contenido = <EstadoLista estado="vacio" titulo={TEXTOS_NO_SUBIDOS.vacio} instruccion={TEXTOS_NO_SUBIDOS.vacioAyuda} />;
  } else {
    contenido = (
      <ul className="flex flex-col gap-3">
        {lista.items.map((e) => (
          <li key={e.id} className="flex flex-col gap-2">
            <Aviso
              tipo={e.conflicto ? "alerta" : "error"}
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
              {e.conflicto ? <p className="font-bold">{TEXTOS_NO_SUBIDOS.loRevisaElCoordinador}</p> : null}
            </Aviso>
            {falloMarcar === e.id ? <Aviso tipo="alerta">{TEXTOS_NO_SUBIDOS.falloEntendido}</Aviso> : null}
          </li>
        ))}
        {lista.fotos.map((f) => (
          <li key={f.id} className="flex flex-col gap-2">
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={() => void entendidoFoto(f.id)}>
                  {TEXTOS_NO_SUBIDOS.entendido}
                  <span className="sr-only"> {f.guia ?? ""}</span>
                </Boton>
              }
            >
              {f.guia ? <p className="font-bold">{f.guia}</p> : null}
              <p>{f.clase === "FIRMA" ? TEXTOS_NO_SUBIDOS.firmaRechazada : TEXTOS_NO_SUBIDOS.fotoRechazada}</p>
            </Aviso>
            {falloMarcar === f.id ? <Aviso tipo="alerta">{TEXTOS_NO_SUBIDOS.falloEntendido}</Aviso> : null}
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

