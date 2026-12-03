import { Aviso, Boton, Esqueleto, InsigniaEstado, Tarjeta, useEstadoDemo, type GrupoPanel } from "@lucg/ui";
import { MessageCircle, Navigation, Phone } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { calentarGps } from "../cola/gps";
import { leerRutaLocal, type ParadaOut, type RutaOut } from "../cola/ruta";
import { digitos, enlaceMapa, enlaceWhatsApp, pesos } from "./formato";
import { Marco } from "./Marco";

type Carga = { tipo: "cargando" } | { tipo: "error" } | { tipo: "ok"; parada: ParadaOut };

export default function Parada() {
  const { id } = useParams();
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const [carga, setCarga] = useState<Carga>({ tipo: "cargando" });

  const cargar = useCallback(() => {
    return leerRutaLocal().then(
      (r) => {
        const parada = (r?.datos as RutaOut | undefined)?.paradas.find((p) => p.id === id);
        setCarga(parada ? { tipo: "ok", parada } : { tipo: "error" });
      },
      () => setCarga({ tipo: "error" }),
    );
  }, [id]);
  useEffect(() => {
    void cargar();
  }, [cargar]);
  function leer() {
    setCarga({ tipo: "cargando" });
    void cargar();
  }

  // Mantiene el GPS caliente mientras se está en la parada (Pitfall 13).
  useEffect(() => calentarGps(), []);

  const cargando = demo === "cargando" || carga.tipo === "cargando";
  const error = demo === "error" || carga.tipo === "error";
  const parada = carga.tipo === "ok" ? carga.parada : null;
  const base = `/prototipo/parada/${id}`;

  return (
    <Marco
      titulo="Parada"
      atras="/prototipo/ruta"
      accion={
        parada && !error && !cargando ? (
          <Boton tamano="pwa-principal" onClick={() => navegar(`${base}/entrega`)}>
            Entregar
          </Boton>
        ) : undefined
      }
      secundaria={
        parada && !error && !cargando ? (
          <Boton variante="secundario" tamano="pwa" onClick={() => navegar(`${base}/novedad`)}>
            Reportar novedad
          </Boton>
        ) : undefined
      }
    >
      {error ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={leer}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar la parada. Toca «Reintentar».
        </Aviso>
      ) : cargando || !parada ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-7 w-2/3" />
          <Esqueleto className="h-5 w-full" />
          <Esqueleto className="h-12 w-full" />
        </div>
      ) : (
        <>
          <Tarjeta className="flex flex-col gap-2">
            <p className="text-xl font-bold text-ink">{parada.destinatario}</p>
            <p className="text-base text-ink">{parada.direccion}</p>
            <p className="text-base text-ink">{parada.municipio}</p>
            <p className="text-base text-ink">{parada.bultos.length} bultos</p>
            <div>
              <InsigniaEstado nombre={parada.estado_nombre} grupo={parada.grupo as GrupoPanel} />
            </div>
            {parada.recaudo ? <p className="text-xl font-bold text-ink">Cobrar {pesos(parada.recaudo)}</p> : null}
          </Tarjeta>
          <div className="flex gap-2">
            <Boton asChild variante="secundario" tamano="pwa" className="flex-1">
              <a href={`tel:${digitos(parada.telefono)}`}>
                <Phone className="size-5" aria-hidden="true" />
                Llamar
              </a>
            </Boton>
            <Boton asChild variante="secundario" tamano="pwa" className="flex-1">
              <a href={enlaceWhatsApp(parada.telefono)} target="_blank" rel="noopener noreferrer">
                <MessageCircle className="size-5" aria-hidden="true" />
                WhatsApp
              </a>
            </Boton>
            <Boton asChild variante="secundario" tamano="pwa" className="flex-1">
              <a href={enlaceMapa(parada.direccion, parada.municipio)} target="_blank" rel="noopener noreferrer">
                <Navigation className="size-5" aria-hidden="true" />
                Cómo llegar
              </a>
            </Boton>
          </div>
        </>
      )}
    </Marco>
  );
}
