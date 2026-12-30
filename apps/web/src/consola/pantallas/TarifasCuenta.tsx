import { Aviso } from "@lucg/ui";
import { Link } from "react-router-dom";
import { EstadoConsulta } from "../lib/componentes";
import { useTarifasCuenta, useYo } from "../lib/consultas";
import { ENLACE } from "../lib/textos";
import { TEXTOS_TARIFAS as T, textoSituacionTarifa } from "../lib/textosTarifas";
import { useParamsUrl } from "../lib/useParamsUrl";
import { NuevaTarifa, PanelTarifas } from "./PanelTarifas";

/** Pestaña «Tarifas» de la ficha de cuenta: qué se le cobra hoy, qué está programado y qué se cobró antes (5.1, D-05). */
export default function TarifasCuenta({ cuentaId }: { cuentaId: string }) {
  const consulta = useTarifasCuenta(cuentaId);
  const puedeEditar = useYo().data?.permisos.includes("tarifas.editar") ?? false;
  const { conCuenta } = useParamsUrl();
  // `cuenta_id` es el filtro de «Precios por resolver»; `cuenta`, la del encabezado, se conserva.
  const filtro = new URLSearchParams(conCuenta);
  filtro.set("cuenta_id", cuentaId);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 className="font-display text-xl font-bold text-navy-900">{T.titulo}</h2>
        <NuevaTarifa ruta={`/consola/cuentas/${cuentaId}/tarifas/nueva`} />
      </div>
      <EstadoConsulta consulta={consulta} queCargar={T.queCargarCuenta}>
        {(panel) => {
          const situacion = textoSituacionTarifa(panel.situacion);
          const sinTarifa = panel.envios_sin_tarifa ?? 0;
          return (
            <div className="flex flex-col gap-4">
              {situacion ? (
                // `textoSituacionTarifa` tipa `tipo` como `string`: aquí se estrecha a los dos que usa.
                <Aviso tipo={situacion.tipo === "alerta" ? "alerta" : "info"}>
                  {situacion.texto}
                  {panel.situacion === "USA_GENERAL" ? (
                    <Link to={`/consola/tarifas/general${conCuenta}`} className={`${ENLACE} mt-1 block`}>
                      {T.verGeneral}
                    </Link>
                  ) : null}
                </Aviso>
              ) : null}
              {sinTarifa > 0 ? (
                <p className="flex flex-wrap gap-x-3 gap-y-1 text-base text-ink">
                  <span>{T.enviosSinTarifa(sinTarifa)}</span>
                  <Link to={`/consola/reportes/precios?${filtro}`} className={ENLACE}>
                    {T.verPorResolver}
                  </Link>
                </p>
              ) : null}
              <PanelTarifas
                panel={panel}
                vacio={{ titulo: T.vacioTitulo, instruccion: puedeEditar ? T.vacioEditar : T.vacioSinEditar }}
              />
            </div>
          );
        }}
      </EstadoConsulta>
    </div>
  );
}
