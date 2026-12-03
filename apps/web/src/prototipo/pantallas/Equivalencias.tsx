import {
  Aviso,
  Boton,
  Dialogo,
  DialogoConfirmacion,
  EstadoLista,
  Pestanas,
  Selector,
  Tabla,
  useEstadoDemo,
  type ColumnaTabla,
} from "@lucg/ui";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { EQUIVALENCIAS_CONFIRMADAS, EQUIVALENCIAS_PENDIENTES } from "../datos/equivalencias";
import type { EquivalenciaFalsa } from "../datos/tipos";
import { quitarDemo } from "../etiquetas";

// Repartidores de prueba que ofrece «Elegir otro»: salen de los propios datos (D-04).
const REPARTIDORES = [
  ...new Set([...EQUIVALENCIAS_PENDIENTES, ...EQUIVALENCIAS_CONFIRMADAS].map((e) => e.repartidor_sugerido)),
].sort((a, b) => a.localeCompare(b, "es"));

const MOTIVO_SIN_CONEXION = "Confirmar no está disponible sin conexión.";

export default function Equivalencias() {
  const [params, setParams] = useSearchParams();
  const demo = useEstadoDemo();
  const [pendientes, setPendientes] = useState<EquivalenciaFalsa[]>(EQUIVALENCIAS_PENDIENTES);
  const [confirmadas, setConfirmadas] = useState<EquivalenciaFalsa[]>(EQUIVALENCIAS_CONFIRMADAS);
  const [pestana, setPestana] = useState("pendientes");
  const [aConfirmar, setAConfirmar] = useState<EquivalenciaFalsa | null>(null);
  const [aElegir, setAElegir] = useState<EquivalenciaFalsa | null>(null);
  const [eleccion, setEleccion] = useState(REPARTIDORES[0] ?? "");
  const [exito, setExito] = useState(false);

  const sinConexion = demo === "sin-conexion";
  const vacio = demo === "vacio";
  const filasPendientes = vacio ? [] : pendientes;
  const filasConfirmadas = vacio ? [] : confirmadas;

  function confirmar() {
    if (!aConfirmar) return;
    const fila = aConfirmar;
    setPendientes((p) => p.filter((e) => e.nombre_imile !== fila.nombre_imile));
    setConfirmadas((c) => [fila, ...c]);
    setExito(true);
  }

  function elegirOtro() {
    if (!aElegir) return;
    const fila = aElegir;
    setPendientes((p) =>
      p.map((e) => (e.nombre_imile === fila.nombre_imile ? { ...e, repartidor_sugerido: eleccion } : e)),
    );
    setAElegir(null);
  }

  const columnas: ColumnaTabla<EquivalenciaFalsa>[] = [
    { clave: "nombre", titulo: "Nombre en IMILE (DA)", celda: (e) => e.nombre_imile.trim() },
    { clave: "repartidor", titulo: "Repartidor sugerido", celda: (e) => e.repartidor_sugerido },
    { clave: "entregas", titulo: "Entregas afectadas", numerica: true, celda: (e) => String(e.entregas_afectadas) },
  ];

  const columnasPendientes: ColumnaTabla<EquivalenciaFalsa>[] = [
    ...columnas,
    {
      clave: "accion",
      titulo: "Acción",
      celda: (e) => (
        <span className="flex flex-wrap gap-2">
          <Boton
            variante="secundario"
            disabled={sinConexion}
            onClick={() => {
              setExito(false);
              setAConfirmar(e);
            }}
          >
            Confirmar repartidor
          </Boton>
          <Boton
            variante="fantasma"
            disabled={sinConexion}
            onClick={() => {
              setEleccion(e.repartidor_sugerido);
              setAElegir(e);
            }}
          >
            Elegir otro
          </Boton>
        </span>
      ),
    },
  ];

  const vacioPendientes = (
    <EstadoLista
      estado="vacio"
      titulo="No hay nombres pendientes de confirmar"
      instruccion="Cuando un archivo de entregas traiga un repartidor nuevo, aparecerá aquí con una sugerencia."
    />
  );
  const vacioConfirmadas = (
    <EstadoLista
      estado="vacio"
      titulo="Aún no hay equivalencias confirmadas"
      instruccion="Confirma los nombres de la pestaña «Pendientes de confirmar» para que sus entregas entren en la liquidación."
    />
  );

  function contenido() {
    if (demo === "cargando") return <EstadoLista estado="cargando" forma="tabla" />;
    if (demo === "error") {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar las equivalencias. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      );
    }
    return (
      <Pestanas
        valor={pestana}
        alCambiar={setPestana}
        pestanas={[
          {
            valor: "pendientes",
            titulo: "Pendientes de confirmar",
            contenido:
              filasPendientes.length === 0 ? (
                vacioPendientes
              ) : (
                <Tabla
                  etiqueta="Equivalencias pendientes de confirmar"
                  columnas={columnasPendientes}
                  filas={filasPendientes}
                  claveFila={(e) => e.nombre_imile}
                />
              ),
          },
          {
            valor: "confirmadas",
            titulo: "Confirmadas",
            contenido:
              filasConfirmadas.length === 0 ? (
                vacioConfirmadas
              ) : (
                <Tabla
                  etiqueta="Equivalencias confirmadas"
                  columnas={columnas}
                  filas={filasConfirmadas}
                  claveFila={(e) => e.nombre_imile}
                />
              ),
          },
        ]}
      />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Equivalencias de repartidores</h1>
      {sinConexion ? <p className="text-sm text-ink">{MOTIVO_SIN_CONEXION}</p> : null}
      {exito ? <Aviso tipo="ok">Equivalencia confirmada.</Aviso> : null}
      {contenido()}

      <DialogoConfirmacion
        abierto={aConfirmar !== null}
        alCambiarAbierto={(a) => {
          if (!a) setAConfirmar(null);
        }}
        titulo="Confirmar equivalencia"
        cuerpo={`Las entregas de IMILE con el nombre «${aConfirmar?.nombre_imile.trim() ?? ""}» se asignarán a ${aConfirmar?.repartidor_sugerido ?? ""} y entrarán en su liquidación.`}
        textoVolver="Volver a equivalencias"
        textoConfirmar="Confirmar equivalencia"
        variante="principal"
        pideMotivo
        alConfirmar={confirmar}
      />

      <Dialogo
        abierto={aElegir !== null}
        alCambiarAbierto={(a) => {
          if (!a) setAElegir(null);
        }}
        titulo="Elegir otro repartidor"
        descripcion={`¿A quién corresponde el nombre «${aElegir?.nombre_imile.trim() ?? ""}»?`}
        pie={
          <>
            <Boton variante="secundario" onClick={() => setAElegir(null)}>
              Volver a equivalencias
            </Boton>
            <Boton onClick={elegirOtro}>Usar este repartidor</Boton>
          </>
        }
      >
        <Selector
          etiqueta="Repartidor"
          valor={eleccion}
          alCambiar={setEleccion}
          opciones={REPARTIDORES.map((r) => ({ valor: r, texto: r }))}
        />
      </Dialogo>
    </div>
  );
}
