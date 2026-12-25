import type { components } from "@lucg/api-client";
import { Aviso, Boton, DialogoConfirmacion, EstadoLista, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import {
  useContratos,
  useCrearContrato,
  useEditarContrato,
  useOpcionesContrato,
  type ContratoCambios,
  type ContratoEntrada,
} from "../lib/consultas";
import { diaAnterior, fechaCorta } from "../lib/formato";
import { textoEstadoContrato, textoModalidad } from "../lib/etiquetas";
import { useEnLinea } from "../lib/useEnLinea";
import { FormularioContrato } from "./FormularioContrato";

type Contrato = components["schemas"]["ContratoOut"];
type Opciones = components["schemas"]["OpcionesContratoOut"];

const CLASE_ESTADO: Record<string, string> = {
  VIGENTE: "bg-estado-ok-fondo",
  PROGRAMADO: "bg-estado-info-fondo",
  CERRADO: "border border-line bg-paper",
};

/** Un contrato guardado antes de la 4.2 no trae la clave: cuenta como apagado. */
const enviaReporte = (formato: { envio_diario?: unknown } | undefined) => formato?.envio_diario === true;

/** Lo que el diálogo agrega cuando el contrato nuevo cambia el envío del reporte diario (D-19). */
function textoCambioReporte(abierto: Contrato, nuevo: ContratoEntrada): string {
  const enciende = enviaReporte(nuevo.formato_reporte);
  if (enciende === enviaReporte(abierto.formato_reporte)) return "";
  const cambio = enciende ? "recibe el reporte diario por correo" : "deja de recibir el reporte diario";
  return ` Desde el ${fechaCorta(nuevo.vigente_desde)} la cuenta ${cambio}.`;
}

/** Insignia con texto (no solo color): el estado lo calcula la API. */
function InsigniaContrato({ estado }: { estado: string }) {
  return (
    <span className={`inline-flex h-6 items-center rounded-full px-2 text-sm font-bold text-ink ${CLASE_ESTADO[estado] ?? ""}`}>
      {textoEstadoContrato(estado)}
    </span>
  );
}

/**
 * Alta de un contrato: parte de las reglas del contrato abierto (si lo hay) y pide confirmar su cierre antes de enviar
 * (D-07, D-09).
 */
function NuevoContrato({
  cuentaId,
  opciones,
  abierto,
  alCerrar,
  alGuardado,
}: {
  cuentaId: string;
  opciones: Opciones;
  abierto: Contrato | undefined;
  alCerrar: () => void;
  alGuardado: () => void;
}) {
  // Una clave por apertura: un doble clic o un reintento no programa dos veces el mismo contrato (regla 4).
  const [clave] = useState(() => crypto.randomUUID());
  const crear = useCrearContrato(cuentaId, clave);
  const [pendiente, setPendiente] = useState<ContratoEntrada | null>(null);

  const enviar = (entrada: ContratoEntrada) => crear.mutate(entrada, { onSuccess: alGuardado });

  return (
    <>
      <FormularioContrato
        opciones={opciones}
        plantilla={abierto}
        titulo="Nuevo contrato"
        textoGuardar="Guardar contrato"
        ocupado={crear.isPending}
        error={crear.error}
        alCerrar={alCerrar}
        alEnviar={(entrada) => (abierto ? setPendiente(entrada) : enviar(entrada))}
      />
      {pendiente && abierto ? (
        <DialogoConfirmacion
          abierto
          alCambiarAbierto={(a) => {
            if (!a) setPendiente(null);
          }}
          titulo="Programar contrato"
          cuerpo={`El contrato vigente se cerrará el ${fechaCorta(diaAnterior(pendiente.vigente_desde))} y el nuevo regirá desde el ${fechaCorta(pendiente.vigente_desde)}. Los envíos que ya llegaron conservan su fecha límite.${textoCambioReporte(abierto, pendiente)}`}
          textoVolver="Volver"
          textoConfirmar="Programar contrato"
          variante="principal"
          alConfirmar={() => {
            enviar(pendiente);
            setPendiente(null);
          }}
        />
      ) : null}
    </>
  );
}

/** Edición de un contrato programado: el PATCH lleva solo lo que cambió. */
function EditarContrato({
  cuentaId,
  contrato,
  opciones,
  alCerrar,
  alGuardado,
}: {
  cuentaId: string;
  contrato: Contrato;
  opciones: Opciones;
  alCerrar: () => void;
  alGuardado: () => void;
}) {
  const [clave] = useState(() => crypto.randomUUID());
  const editar = useEditarContrato(cuentaId, clave);
  return (
    <FormularioContrato
      opciones={opciones}
      inicial={contrato}
      titulo="Editar contrato programado"
      textoGuardar="Guardar cambios"
      ocupado={editar.isPending}
      error={editar.error}
      alCerrar={alCerrar}
      alEnviar={(_, cambios: ContratoCambios) => {
        if (Object.keys(cambios).length === 0) return alCerrar();
        editar.mutate({ id: contrato.id, cambios }, { onSuccess: alGuardado });
      }}
    />
  );
}

/** Pestaña «Contratos» de la ficha de cuenta (D-07, D-10): vigencias, programación de futuros y edición solo de programados. */
export default function ContratosCuenta({ cuentaId }: { cuentaId: string }) {
  const enLinea = useEnLinea();
  const consulta = useContratos(cuentaId);
  const opciones = useOpcionesContrato();
  const [creando, setCreando] = useState(false);
  const [editando, setEditando] = useState<Contrato | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);

  const columnas = (): ColumnaTabla<Contrato>[] => [
    { clave: "desde", titulo: "Vigente desde", celda: (c) => fechaCorta(c.vigente_desde) },
    { clave: "hasta", titulo: "Vigente hasta", celda: (c) => (c.vigente_hasta ? fechaCorta(c.vigente_hasta) : "Sin fecha de cierre") },
    { clave: "estado", titulo: "Estado", celda: (c) => <InsigniaContrato estado={c.estado} /> },
    { clave: "modalidad", titulo: "Modalidad legal", celda: (c) => textoModalidad(c.modalidad_legal) },
    { clave: "reporte", titulo: "Reporte diario", celda: (c) => (enviaReporte(c.formato_reporte) ? "Sí" : "No") },
    {
      clave: "acciones",
      titulo: "Acciones",
      celda: (c) =>
        c.estado === "PROGRAMADO" ? (
          <Boton
            variante="secundario"
            disabled={!enLinea || !opciones.data}
            aria-label={`Editar contrato desde ${fechaCorta(c.vigente_desde)}`}
            onClick={() => {
              setAviso(null);
              setEditando(c);
            }}
          >
            Editar
          </Boton>
        ) : null,
    },
  ];

  return (
    <EstadoConsulta consulta={consulta} queCargar="los contratos">
      {(contratos) => (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-lg font-bold text-navy-900">Contratos</h2>
            <Boton
              disabled={!enLinea || !opciones.data}
              onClick={() => {
                setAviso(null);
                setCreando(true);
              }}
            >
              Nuevo contrato
            </Boton>
          </div>
          <LineaSinConexion />
          {aviso ? <Aviso tipo="ok">{aviso}</Aviso> : null}
          {contratos.length === 0 ? (
            <EstadoLista
              estado="vacio"
              titulo="Sin contratos"
              instruccion="Esta cuenta aún no tiene contrato. Crea el primero con “Nuevo contrato”."
            />
          ) : (
            <Tabla etiqueta="Contratos de la cuenta" columnas={columnas()} filas={contratos} claveFila={(c) => c.id} />
          )}
          {creando && opciones.data ? (
            <NuevoContrato
              cuentaId={cuentaId}
              opciones={opciones.data}
              abierto={contratos.find((c) => c.vigente_hasta === null)}
              alCerrar={() => setCreando(false)}
              alGuardado={() => {
                setCreando(false);
                setAviso("Contrato programado.");
              }}
            />
          ) : null}
          {editando && opciones.data ? (
            <EditarContrato
              cuentaId={cuentaId}
              contrato={editando}
              opciones={opciones.data}
              alCerrar={() => setEditando(null)}
              alGuardado={() => {
                setEditando(null);
                setAviso("Contrato actualizado.");
              }}
            />
          ) : null}
        </div>
      )}
    </EstadoConsulta>
  );
}
