import { AvisoSinConexion, BandaPrototipo, Boton, BarraAccion, ContadorPendientes, useEstadoDemo } from "@lucg/ui";
import { ArrowLeft } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useContadoresCola, useEnLinea } from "../cola/contadores";
import { leerRutaLocal } from "../cola/ruta";
import { horaBogota } from "./formato";

interface PropsMarco {
  titulo: string;
  atras?: string;
  children: ReactNode;
  accion?: ReactNode;
  secundaria?: ReactNode;
}

/** Marco de la PWA: banda de prototipo, cabecera de 56 px con contador, aviso sin conexión, contenido y barra de acción (D-19, D-21). */
export function Marco({ titulo, atras, children, accion, secundaria }: PropsMarco) {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const demo = useEstadoDemo();
  const { porSincronizar, rechazados } = useContadoresCola();
  const sinConexion = !enLinea || demo === "sin-conexion";
  const [descargada, setDescargada] = useState<string | null>(null);

  useEffect(() => {
    if (!sinConexion) return;
    let activo = true;
    leerRutaLocal().then((r) => {
      if (activo) setDescargada(r?.descargada_en ? horaBogota(r.descargada_en) : null);
    }, () => {});
    return () => {
      activo = false;
    };
  }, [sinConexion]);

  const hayBarra = Boolean(accion || secundaria);
  return (
    <div className="min-h-dvh bg-white text-ink">
      <BandaPrototipo />
      <header className="flex h-14 items-center justify-between gap-2 border-b border-line bg-white pt-[env(safe-area-inset-top)] pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))] box-content">
        <div className="flex items-center gap-1">
          {atras ? (
            <Boton variante="fantasma" tamano="icono-pwa" aria-label="Atrás" onClick={() => navegar(atras)}>
              <ArrowLeft className="size-6" aria-hidden="true" />
            </Boton>
          ) : null}
          <span className="font-display text-2xl font-bold text-navy-900">LUCG</span>
        </div>
        <ContadorPendientes porSincronizar={porSincronizar} rechazados={rechazados} alActivar={() => navegar("/prototipo/cola")} />
      </header>
      <span className="sr-only" data-testid="estado-red">
        {enLinea ? "Con red" : "Sin red"}
      </span>
      {sinConexion ? (
        <AvisoSinConexion>
          {descargada
            ? `Sin conexión. Trabajas con la ruta descargada a las ${descargada}. Lo que registres se guarda en el teléfono y se envía cuando haya señal.`
            : "Sin conexión. Lo que registres se guarda en el teléfono y se envía cuando haya señal."}
        </AvisoSinConexion>
      ) : null}
      <main
        className={`flex flex-col gap-4 pt-4 pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))] ${hayBarra ? "pb-44" : "pb-8"}`}
      >
        <h1 className="text-2xl font-bold text-navy-900">{titulo}</h1>
        {children}
      </main>
      {hayBarra ? <BarraAccion secundaria={secundaria}>{accion}</BarraAccion> : null}
    </div>
  );
}

export default Marco;
