import {
  Aviso,
  Boton,
  EstadoLista,
  Selector,
  Tabla,
  useEstadoDemo,
  type ColumnaTabla,
} from "@lucg/ui";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { LIQUIDACION_MES } from "../datos/liquidacion";
import type { DetalleLiquidacion, FilaLiquidacion } from "../datos/tipos";
import { quitarDemo } from "../etiquetas";

const COLUMNAS_DETALLE: ColumnaTabla<DetalleLiquidacion>[] = [
  { clave: "guia", titulo: "Guía", celda: (d) => d.guia },
  { clave: "entregado", titulo: "Entregado", celda: (d) => d.entregado_texto },
  { clave: "municipio", titulo: "Municipio", celda: (d) => d.municipio },
  { clave: "valor", titulo: "Valor", numerica: true, celda: (d) => d.valor_texto },
];

export default function Liquidacion() {
  const [params, setParams] = useSearchParams();
  const demo = useEstadoDemo();
  const [descargado, setDescargado] = useState(false);
  const [seleccionado, setSeleccionado] = useState<string | null>(null);
  const sinConexion = demo === "sin-conexion";
  const mes = LIQUIDACION_MES.mes_texto;

  const columnas: ColumnaTabla<FilaLiquidacion>[] = [
    {
      clave: "repartidor",
      titulo: "Repartidor",
      celda: (f) => (
        <button
          type="button"
          className="min-h-tactil text-left text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco"
          aria-expanded={seleccionado === f.repartidor}
          onClick={() => setSeleccionado(seleccionado === f.repartidor ? null : f.repartidor)}
        >
          {f.repartidor}
        </button>
      ),
    },
    { clave: "entregados", titulo: "Envíos entregados", numerica: true, celda: (f) => String(f.envios_entregados) },
    { clave: "tarifa", titulo: "Tarifa por entrega", numerica: true, celda: (f) => f.tarifa_texto },
    { clave: "total", titulo: "Total", numerica: true, celda: (f) => f.total_texto },
  ];

  const detalle = LIQUIDACION_MES.filas.find((f) => f.repartidor === seleccionado);

  function contenido() {
    if (demo === "cargando") return <EstadoLista estado="cargando" forma="tabla" />;
    if (demo === "error") {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar la liquidación. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      );
    }
    if (demo === "vacio") {
      return (
        <EstadoLista
          estado="vacio"
          titulo={`No hay entregas para liquidar en ${mes}`}
          instruccion="Importa el archivo de entregas del mes para calcular la liquidación."
        />
      );
    }
    return (
      <>
        <Aviso
          tipo="alerta"
          accion={
            <Link
              to="/prototipo/consola/imile/equivalencias"
              className="inline-flex min-h-tactil items-center text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco"
            >
              Revisar equivalencias
            </Link>
          }
        >
          {LIQUIDACION_MES.entregas_sin_equivalencia} entregas no se liquidan porque su repartidor no tiene
          equivalencia confirmada.
        </Aviso>
        <Tabla
          etiqueta="Liquidación por repartidor"
          columnas={columnas}
          filas={LIQUIDACION_MES.filas}
          claveFila={(f) => f.repartidor}
        />
        <p className="text-base font-bold text-navy-900" data-testid="total-mes">
          Total del mes: {LIQUIDACION_MES.total_mes_texto}
        </p>
        {detalle ? (
          <section className="flex flex-col gap-3" aria-label={`Detalle de ${detalle.repartidor}`}>
            <h2 className="text-xl font-bold text-navy-900">Detalle de {detalle.repartidor}</h2>
            <Tabla
              etiqueta={`Envíos entregados por ${detalle.repartidor}`}
              columnas={COLUMNAS_DETALLE}
              filas={detalle.detalle}
              claveFila={(d) => d.guia}
            />
          </section>
        ) : null}
      </>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Liquidación</h1>
        <Boton disabled={sinConexion} onClick={() => setDescargado(true)}>
          Descargar liquidación
        </Boton>
      </div>
      {sinConexion ? <p className="text-sm text-ink">Descargar no está disponible sin conexión.</p> : null}
      {descargado ? <Aviso tipo="info">En el prototipo no se genera el archivo.</Aviso> : null}
      <div className="md:w-60">
        <Selector
          etiqueta="Mes"
          valor="actual"
          alCambiar={() => undefined}
          opciones={[{ valor: "actual", texto: mes }]}
        />
      </div>
      {contenido()}
    </div>
  );
}
