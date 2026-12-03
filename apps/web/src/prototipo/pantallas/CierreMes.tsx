import { Aviso, Boton, DialogoConfirmacion, EstadoLista, Esqueleto, TarjetaIndicador, useEstadoDemo } from "@lucg/ui";
import { CircleAlert, CircleCheck } from "lucide-react";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CIERRE_MES, LIQUIDACION_MES } from "../datos/liquidacion";
import type { CierreMes as DatosCierre } from "../datos/tipos";
import { quitarDemo } from "../etiquetas";

// `?demo=normal` explícito muestra un cierre sin bloqueo para poder abrir el diálogo (el estado normal sin
// parámetro es el bloqueado del contrato). Es una variante de datos del prototipo, no una regla de negocio.
const CIERRE_DESBLOQUEADO: DatosCierre = {
  resumen: { ...CIERRE_MES.resumen, entregas_sin_equivalencia: 0 },
  verificaciones: CIERRE_MES.verificaciones.map((v) => ({ ...v, ok: true })),
  bloqueado_motivo: null,
};

export default function CierreMes() {
  const [params, setParams] = useSearchParams();
  const demo = useEstadoDemo();
  const [abierto, setAbierto] = useState(false);
  const [cerrado, setCerrado] = useState(false);
  const mes = LIQUIDACION_MES.mes_texto;
  const sinConexion = demo === "sin-conexion";
  const cierre = params.get("demo") === "normal" ? CIERRE_DESBLOQUEADO : CIERRE_MES;
  const r = cierre.resumen;

  function contenido() {
    if (demo === "cargando") {
      return (
        <div role="status" className="flex flex-col gap-4">
          <span className="sr-only">Cargando…</span>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            <Esqueleto className="h-24 w-full" />
            <Esqueleto className="h-24 w-full" />
            <Esqueleto className="h-24 w-full" />
          </div>
          <Esqueleto className="h-tactil w-full" />
          <Esqueleto className="h-tactil w-full" />
        </div>
      );
    }
    if (demo === "error") {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el cierre del mes. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      );
    }
    if (demo === "vacio") {
      return (
        <EstadoLista
          estado="vacio"
          titulo={`No hay entregas de IMILE en ${mes}`}
          instruccion="Importa el archivo de entregas del mes para poder cerrarlo."
        />
      );
    }
    return (
      <>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <TarjetaIndicador etiqueta="Entregados" cifra={String(r.entregados)} />
          <TarjetaIndicador etiqueta="Vencidos" cifra={String(r.vencidos)} />
          <TarjetaIndicador etiqueta="Multa estimada" cifra={r.multa_estimada_texto} />
          <TarjetaIndicador etiqueta="Liquidación total" cifra={r.liquidacion_total_texto} />
          <TarjetaIndicador etiqueta="Entregas sin equivalencia" cifra={String(r.entregas_sin_equivalencia)} />
        </div>
        <h2 className="text-xl font-bold text-navy-900">Verificación previa</h2>
        <ul className="flex flex-col gap-2">
          {cierre.verificaciones.map((v) => {
            const Icono = v.ok ? CircleCheck : CircleAlert;
            return (
              <li key={v.texto} className="flex items-start gap-3 text-base text-ink">
                <Icono
                  className={v.ok ? "mt-0.5 size-5 shrink-0 text-estado-ok" : "mt-0.5 size-5 shrink-0 text-estado-alerta"}
                  aria-hidden="true"
                />
                <span>
                  <span className="sr-only">{v.ok ? "Cumplido: " : "Pendiente: "}</span>
                  {v.texto}
                </span>
              </li>
            );
          })}
        </ul>
      </>
    );
  }

  const mostrarAccion = demo !== "cargando" && demo !== "error" && demo !== "vacio";
  const bloqueado = cierre.bloqueado_motivo !== null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Cierre de mes IMILE</h1>
        {mostrarAccion ? (
          <Boton variante="peligro" disabled={bloqueado || sinConexion || cerrado} onClick={() => setAbierto(true)}>
            Cerrar mes
          </Boton>
        ) : null}
      </div>
      {mostrarAccion && bloqueado ? <p className="text-sm text-ink">{cierre.bloqueado_motivo}</p> : null}
      {mostrarAccion && sinConexion ? <p className="text-sm text-ink">Cerrar el mes no está disponible sin conexión.</p> : null}
      {cerrado ? <Aviso tipo="ok">{`Mes cerrado: ${mes}.`}</Aviso> : null}
      {contenido()}

      <DialogoConfirmacion
        abierto={abierto}
        alCambiarAbierto={setAbierto}
        titulo={`Cerrar el mes de ${mes}`}
        cuerpo={`Las cifras de liquidación de ${mes} quedarán fijas. Una corrección posterior quedará registrada como corrección.`}
        textoVolver="Volver al cierre"
        textoConfirmar="Cerrar mes"
        variante="peligro"
        pideMotivo
        alConfirmar={() => setCerrado(true)}
      />
    </div>
  );
}
