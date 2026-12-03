import { Aviso, AreaTexto, Boton, Esqueleto, GrupoOpciones, useEstadoDemo } from "@lucg/ui";
import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { borrarBorrador, guardarBorrador, leerBorrador } from "../cola/borrador";
import { registrarNovedad } from "../cola/eventos";
import { Marco } from "./Marco";
import { SeccionFotos } from "./SeccionFotos";
import { useParada } from "./useParada";

const TEXTO_ERROR_GUARDAR = "No pudimos guardar la novedad en el teléfono.";

interface BorradorNovedad {
  causa: string;
  observacion: string;
  fotos: ArrayBuffer[];
}

export default function Novedad() {
  const { id } = useParams();
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const { carga, releer } = useParada(id);
  const parada = carga.tipo === "ok" ? carga.parada : null;
  const catalogos = carga.tipo === "ok" ? carga.catalogos : null;

  const [causa, setCausa] = useState("");
  const [observacion, setObservacion] = useState("");
  const [fotos, setFotos] = useState<ArrayBuffer[]>([]);
  const [errorCausa, setErrorCausa] = useState<string | undefined>();
  const [guardando, setGuardando] = useState(false);
  const [fallo, setFallo] = useState(false);
  const [exito, setExito] = useState(false);
  const clave = `novedad:${id}`;

  // Restaura el borrador al volver de la cámara (Pitfall 4).
  const listo = Boolean(parada);
  useEffect(() => {
    if (!listo) return;
    let activo = true;
    leerBorrador<BorradorNovedad>(clave).then(
      (b) => {
        if (!activo || !b) return;
        setCausa(b.causa);
        setObservacion(b.observacion);
        setFotos(b.fotos);
      },
      () => {},
    );
    return () => {
      activo = false;
    };
  }, [listo, clave]);

  useEffect(() => {
    if (!exito) return;
    const t = setTimeout(() => navegar("/prototipo/ruta"), 2500);
    return () => clearTimeout(t);
  }, [exito, navegar]);

  async function guardar() {
    if (!parada || guardando) return;
    if (!causa) {
      setErrorCausa("Elige una causa.");
      document.querySelector<HTMLElement>("[role=radio]")?.focus();
      return;
    }
    setGuardando(true);
    setFallo(false);
    try {
      await registrarNovedad({ envio_ref: parada.envio_ref, causa, observacion: observacion.trim(), fotos });
      await borrarBorrador(clave).catch(() => {});
      setExito(true);
    } catch {
      setFallo(true);
    } finally {
      setGuardando(false);
    }
  }

  const cargando = demo === "cargando" || carga.tipo === "cargando";
  const errorCarga = carga.tipo === "error";
  const errorGuardar = demo === "error" || fallo;
  const formulario = parada && catalogos && !cargando && !errorCarga;

  return (
    <Marco
      titulo="Reportar novedad"
      atras={`/prototipo/parada/${id}`}
      accion={
        formulario && !exito ? (
          <Boton tamano="pwa-principal" ocupado={guardando} onClick={() => void guardar()}>
            Guardar novedad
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
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-14 w-full" />
          <Esqueleto className="h-14 w-full" />
          <Esqueleto className="h-14 w-full" />
          <Esqueleto className="h-14 w-full" />
        </div>
      ) : (
        <>
          {exito ? <Aviso tipo="ok">Novedad guardada.</Aviso> : null}
          {errorGuardar && !exito ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={() => void guardar()}>
                  Reintentar
                </Boton>
              }
            >
              {TEXTO_ERROR_GUARDAR} Toca «Reintentar».
            </Aviso>
          ) : null}
          <p className="text-xl font-bold text-ink">{parada.destinatario}</p>
          <GrupoOpciones
            etiqueta="¿Por qué no se entregó?"
            opciones={catalogos.causas_novedad.map((c) => ({ valor: c.codigo, texto: c.nombre, detalle: c.categoria }))}
            valor={causa}
            alCambiar={(v) => {
              setCausa(v);
              setErrorCausa(undefined);
            }}
            error={errorCausa}
          />
          <AreaTexto tamano="pwa" etiqueta="Observación (opcional)" value={observacion} onChange={(e) => setObservacion(e.target.value)} />
          {/* La cámara trasera se abre con el <input type="file" capture="environment"> de SeccionFotos. */}
          <SeccionFotos
            envioRef={parada.envio_ref}
            fotos={fotos}
            setFotos={setFotos}
            guardarBorrador={() => guardarBorrador(clave, { causa, observacion, fotos } satisfies BorradorNovedad)}
          />
        </>
      )}
    </Marco>
  );
}
