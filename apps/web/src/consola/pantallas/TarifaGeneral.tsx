import { EstadoConsulta, SinPermiso } from "../lib/componentes";
import { useTarifaGeneral } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { TEXTOS_TARIFAS as T } from "../lib/textosTarifas";
import { NuevaTarifa, PanelTarifas } from "./PanelTarifas";

/** «Tarifa general»: la que se cobra a las cuentas que no son aliados y no tienen la suya (5.1, D-05). */
export default function TarifaGeneral() {
  const consulta = useTarifaGeneral();
  if (consulta.error instanceof ErrorApi && consulta.error.status === 403) return <SinPermiso />;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.general}</h1>
        <NuevaTarifa ruta="/consola/tarifas/general/nueva" />
      </div>
      <p className="text-base text-muted">{T.descripcionGeneral}</p>
      <EstadoConsulta consulta={consulta} queCargar={T.queCargarGeneral}>
        {(panel) => (
          <PanelTarifas panel={panel} vacio={{ titulo: T.vacioGeneralTitulo, instruccion: T.vacioGeneralInstruccion }} />
        )}
      </EstadoConsulta>
    </div>
  );
}
