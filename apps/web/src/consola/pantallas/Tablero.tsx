import { Aviso, Boton, EstadoLista, TarjetaIndicador } from "@lucg/ui";
import { useNavigate } from "react-router-dom";
import { useResumen } from "../lib/consultas";
import { fechaHora, pesos } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const POR_CONFIRMAR = "por confirmar: gerencia";

/** Tablero IMILE (D-01.3): indicadores de GET /seguimiento/resumen; la web solo los presenta (regla 5). */
export default function Tablero() {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { cuentaId, cuenta, cuentas } = useCuenta();
  const resumen = useResumen(cuentaId);
  const r = resumen.data;

  const botonCargar = <Boton onClick={() => navegar("/consola/imile/carga")}>Cargar archivo</Boton>;

  function contenido() {
    // Sin conexión se evalúa antes que isPending: una consulta pausada queda pending y mostraría el esqueleto.
    if (!enLinea && !r) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (cuentas.isError || resumen.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el resumen de IMILE. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void Promise.all([cuentas.refetch(), cuentaId ? resumen.refetch() : undefined])}
        />
      );
    }
    if (cuentas.isSuccess && cuentas.data.length === 0) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="No hay una cuenta IMILE configurada"
          instruccion="Sigue el runbook de arranque para crear la cuenta y su contrato."
        />
      );
    }
    if (!r) return <EstadoLista estado="cargando" forma="tarjetas" />;

    const sinCifras =
      r.ultima_entrega_importada === null &&
      r.pendientes === 0 &&
      r.vencidos === 0 &&
      r.entregados_tarde === 0 &&
      r.sin_plazo === 0;
    if (sinCifras) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Aún no hay envíos de IMILE"
          instruccion="Carga un archivo de llegada o de entregas para ver los pendientes."
          accion={botonCargar}
        />
      );
    }

    const multa = r.multa.estado === "CALCULADA" && r.multa.total !== null ? pesos(r.multa.total) : (r.multa.leyenda ?? POR_CONFIRMAR);
    return (
      <>
        {r.ultima_entrega_importada ? (
          <Aviso tipo="info">Última entrega importada: {fechaHora(r.ultima_entrega_importada)} (hora de Bogotá)</Aviso>
        ) : (
          <Aviso tipo="alerta">Aún no hay entregas importadas</Aviso>
        )}
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <div data-testid="indicador-pendientes" className="contents">
            <TarjetaIndicador etiqueta="Pendientes de entrega" cifra={String(r.pendientes)} />
          </div>
          <div data-testid="indicador-vencidos" className="contents">
            <TarjetaIndicador etiqueta="Vencidos" cifra={String(r.vencidos)} />
          </div>
          <div data-testid="indicador-tarde" className="contents">
            <TarjetaIndicador etiqueta="Entregados tarde" cifra={String(r.entregados_tarde)} />
          </div>
          <div data-testid="indicador-sin-plazo" className="contents">
            <TarjetaIndicador etiqueta="Sin plazo" cifra={String(r.sin_plazo)} detalle="Envíos sin llegada importada" />
          </div>
          <div data-testid="indicador-multa" className="contents">
            <TarjetaIndicador etiqueta="Multa estimada" cifra={multa} />
          </div>
        </div>
      </>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Tablero IMILE</h1>
        {botonCargar}
      </div>
      {cuenta && !cuenta.contrato_vigente ? <Aviso tipo="alerta">La cuenta no tiene contrato vigente</Aviso> : null}
      {contenido()}
    </div>
  );
}
