import { Aviso, AreaTexto, Boton, Dialogo, DialogoConfirmacion, EstadoLista, Paginador, Pestanas, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  LIMITE_PAGINA,
  useConfirmarEquivalencia,
  useEquivalencias,
  useNoLiquidable,
  useReasignar,
  useRepartidores,
  type EstadoEquivalencia,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { MIN_MOTIVO, TEXTO_ESTADO_EQUIVALENCIA } from "../lib/etiquetas";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION_LINEA = "Las acciones no están disponibles sin conexión.";
const SIN_DATOS = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const SIN_REPARTIDOR = "sin-repartidor";
const ESTADOS = Object.keys(TEXTO_ESTADO_EQUIVALENCIA) as EstadoEquivalencia[];

type Equivalencia = NonNullable<ReturnType<typeof useEquivalencias>["data"]>["items"][number];
type Accion = { tipo: "otro" | "no-liquidable" | "reasignar"; fila: Equivalencia };

function textoFallo(e: unknown): string {
  if (e instanceof ErrorApi && e.detalle) return e.detalle;
  return "No pudimos completar la acción. Revisa la conexión e inténtalo de nuevo.";
}

/**
 * Equivalencias de DA de IMILE (D-01.5): la sugerencia es solo una ayuda visible; toda confirmación es un clic
 * humano (D-13 de 1.4) y las reglas de estado las decide la API (regla 5).
 */
export default function Equivalencias() {
  const enLinea = useEnLinea();
  const [params, setParams] = useSearchParams();
  const { cuentaId, cuentas } = useCuenta();
  const estado = ESTADOS.find((e) => e === params.get("estado")) ?? "PENDIENTE";
  const posicion = Math.max(0, Number.parseInt(params.get("posicion") ?? "0", 10) || 0);
  const consulta = useEquivalencias(cuentaId, estado, posicion);
  const repartidores = useRepartidores();
  const confirmar = useConfirmarEquivalencia();
  const noLiquidable = useNoLiquidable();
  const reasignar = useReasignar();
  const [accion, setAccion] = useState<Accion | null>(null);
  const [aviso, setAviso] = useState<{ tipo: "ok" | "error"; texto: string } | null>(null);
  const d = consulta.data;

  const ocupado = confirmar.isPending || noLiquidable.isPending || reasignar.isPending;
  const sinAcciones = !enLinea || ocupado;
  const nombres = new Map((repartidores.data ?? []).map((r) => [r.id, r.nombre]));
  const activos = (repartidores.data ?? []).filter((r) => r.activo);

  function poner(cambios: Record<string, string | null>) {
    const siguiente = new URLSearchParams(params);
    for (const [clave, valor] of Object.entries(cambios)) {
      if (valor === null) siguiente.delete(clave);
      else siguiente.set(clave, valor);
    }
    setParams(siguiente, { replace: true });
  }

  const alFallar = (e: unknown) => setAviso({ tipo: "error", texto: textoFallo(e) });
  const alExito = (texto: string) => () => setAviso({ tipo: "ok", texto });

  function confirmarCon(fila: Equivalencia, repartidorId: string) {
    setAviso(null);
    confirmar.mutate(
      { id: fila.id, repartidorId },
      { onSuccess: alExito("Equivalencia confirmada. Los cargos se generan en unos segundos."), onError: alFallar },
    );
  }

  const columnas: ColumnaTabla<Equivalencia>[] = [
    { clave: "da", titulo: "Nombre en IMILE (DA)", celda: (e) => e.da },
    { clave: "entregas", titulo: "Entregas", numerica: true, celda: (e) => String(e.entregas) },
  ];
  if (estado === "PENDIENTE") {
    columnas.push({
      clave: "sugerencia",
      titulo: "Sugerencia",
      celda: (e) =>
        e.sugerencia ? `${e.sugerencia.nombre} (distancia ${e.sugerencia.distancia})` : "Sin sugerencia",
    });
  } else {
    columnas.push({
      clave: "repartidor",
      titulo: "Repartidor",
      celda: (e) => (e.repartidor_id ? (nombres.get(e.repartidor_id) ?? "—") : "Sin repartidor"),
    });
  }
  if (estado === "NO_LIQUIDABLE") {
    columnas.push({ clave: "motivo", titulo: "Motivo", celda: (e) => e.motivo ?? "—" });
  }
  if (estado !== "NO_LIQUIDABLE") {
    columnas.push({
      clave: "acciones",
      titulo: "Acciones",
      celda: (e) => (
        <span className="flex flex-wrap gap-2" data-testid={`equivalencia-${e.id}`}>
          {estado === "PENDIENTE" ? (
            <>
              {e.sugerencia ? (
                <Boton
                  variante="secundario"
                  disabled={sinAcciones}
                  onClick={() => confirmarCon(e, e.sugerencia!.repartidor_id)}
                >
                  Confirmar
                </Boton>
              ) : null}
              <Boton variante="fantasma" disabled={sinAcciones} onClick={() => setAccion({ tipo: "otro", fila: e })}>
                Confirmar con otro repartidor
              </Boton>
              <Boton
                variante="fantasma"
                disabled={sinAcciones}
                onClick={() => setAccion({ tipo: "no-liquidable", fila: e })}
              >
                No liquidable
              </Boton>
            </>
          ) : (
            <Boton variante="secundario" disabled={sinAcciones} onClick={() => setAccion({ tipo: "reasignar", fila: e })}>
              Reasignar
            </Boton>
          )}
        </span>
      ),
    });
  }

  function cuerpo() {
    if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_DATOS} />;
    if (consulta.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar las equivalencias. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => void consulta.refetch()}
        />
      );
    }
    if (!d) return <EstadoLista estado="cargando" forma="tabla" />;
    if (d.items.length === 0) {
      return estado === "PENDIENTE" ? (
        <EstadoLista
          estado="vacio"
          titulo="No hay nombres pendientes de confirmar"
          instruccion="Cuando un archivo de entregas traiga un repartidor nuevo, aparecerá aquí con una sugerencia."
        />
      ) : (
        <EstadoLista
          estado="vacio"
          titulo={estado === "CONFIRMADA" ? "Aún no hay equivalencias confirmadas" : "Ningún nombre está marcado como no liquidable"}
          instruccion="Resuelve los nombres de la pestaña «Pendientes» para que sus entregas se liquiden."
        />
      );
    }
    return (
      <div className="flex flex-col gap-4">
        <Tabla etiqueta={`Equivalencias: ${TEXTO_ESTADO_EQUIVALENCIA[estado]}`} columnas={columnas} filas={d.items} claveFila={(e) => e.id} />
        <Paginador
          total={d.total}
          posicion={d.posicion}
          limite={d.limite || LIMITE_PAGINA}
          alCambiar={(p) => poner({ posicion: String(p) })}
        />
      </div>
    );
  }

  const titulo = (e: EstadoEquivalencia) =>
    d ? `${TEXTO_ESTADO_EQUIVALENCIA[e]} (${d.conteos[e]})` : TEXTO_ESTADO_EQUIVALENCIA[e];

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Equivalencias de repartidores</h1>
      <p className="text-sm text-muted">
        IMILE escribe el repartidor (DA) como texto libre. Confirma a qué repartidor de LUCG corresponde cada nombre
        para que sus entregas se liquiden. La sugerencia es solo una ayuda: nada se confirma sin tu clic.
      </p>
      {!enLinea ? <p className="text-sm text-ink">{SIN_CONEXION_LINEA}</p> : null}
      {cuentas.isSuccess && cuentas.data.length === 0 ? (
        <Aviso tipo="alerta">No hay una cuenta IMILE configurada. Sigue el runbook de arranque para crearla.</Aviso>
      ) : null}
      {aviso ? <Aviso tipo={aviso.tipo}>{aviso.texto}</Aviso> : null}
      <Pestanas
        valor={estado}
        alCambiar={(v) => poner({ estado: v === "PENDIENTE" ? null : v, posicion: null })}
        pestanas={ESTADOS.map((e) => ({ valor: e, titulo: titulo(e), contenido: e === estado ? cuerpo() : null }))}
      />

      <DialogoOtro
        fila={accion?.tipo === "otro" ? accion.fila : null}
        repartidores={activos}
        alCerrar={() => setAccion(null)}
        alConfirmar={(id) => {
          if (accion) confirmarCon(accion.fila, id);
          setAccion(null);
        }}
      />
      <DialogoConfirmacion
        abierto={accion?.tipo === "no-liquidable"}
        alCambiarAbierto={(a) => {
          if (!a) setAccion(null);
        }}
        titulo="Marcar como no liquidable"
        cuerpo={`Las entregas de IMILE con el nombre «${accion?.fila.da ?? ""}» no se liquidarán. Si ya tenían cargos, se reversan.`}
        textoVolver="Volver a equivalencias"
        textoConfirmar="Marcar como no liquidable"
        variante="peligro"
        pideMotivo
        alConfirmar={(motivo) => {
          if (!accion || !motivo) return;
          setAviso(null);
          noLiquidable.mutate(
            { id: accion.fila.id, motivo },
            { onSuccess: alExito("Marcado como no liquidable."), onError: alFallar },
          );
        }}
      />
      <DialogoReasignar
        fila={accion?.tipo === "reasignar" ? accion.fila : null}
        repartidores={activos}
        alCerrar={() => setAccion(null)}
        alConfirmar={(repartidorId, motivo) => {
          if (!accion) return;
          setAviso(null);
          reasignar.mutate(
            { id: accion.fila.id, repartidorId, motivo },
            {
              onSuccess: alExito("Equivalencia reasignada. Los cargos se regeneran en unos segundos."),
              onError: alFallar,
            },
          );
          setAccion(null);
        }}
      />
    </div>
  );
}

type Repartidor = NonNullable<ReturnType<typeof useRepartidores>["data"]>[number];

function DialogoOtro({
  fila,
  repartidores,
  alCerrar,
  alConfirmar,
}: {
  fila: Equivalencia | null;
  repartidores: Repartidor[];
  alCerrar: () => void;
  alConfirmar: (repartidorId: string) => void;
}) {
  const [eleccion, setEleccion] = useState("");
  // Todas las salidas del diálogo (Volver, Escape, confirmar) pasan por aquí: la elección no sobrevive a la fila.
  function cerrar() {
    setEleccion("");
    alCerrar();
  }
  return (
    <Dialogo
      abierto={fila !== null}
      alCambiarAbierto={(a) => {
        if (!a) cerrar();
      }}
      titulo="Confirmar con otro repartidor"
      descripcion={`¿A quién corresponde el nombre «${fila?.da ?? ""}»?`}
      pie={
        <>
          <Boton variante="secundario" onClick={cerrar}>
            Volver a equivalencias
          </Boton>
          <Boton
            disabled={eleccion === ""}
            onClick={() => {
              alConfirmar(eleccion);
              setEleccion("");
            }}
          >
            Confirmar equivalencia
          </Boton>
        </>
      }
    >
      <Selector
        etiqueta="Repartidor"
        valor={eleccion}
        alCambiar={setEleccion}
        opciones={repartidores.map((r) => ({ valor: r.id, texto: r.nombre }))}
      />
    </Dialogo>
  );
}

function DialogoReasignar({
  fila,
  repartidores,
  alCerrar,
  alConfirmar,
}: {
  fila: Equivalencia | null;
  repartidores: Repartidor[];
  alCerrar: () => void;
  alConfirmar: (repartidorId: string | null, motivo: string) => void;
}) {
  const [eleccion, setEleccion] = useState("");
  const [motivo, setMotivo] = useState("");
  const listo = eleccion !== "" && motivo.trim().length >= MIN_MOTIVO;
  function cerrar() {
    setEleccion("");
    setMotivo("");
    alCerrar();
  }
  return (
    <Dialogo
      abierto={fila !== null}
      alCambiarAbierto={(a) => {
        if (!a) cerrar();
      }}
      titulo="Reasignar equivalencia"
      descripcion={`Los cargos de «${fila?.da ?? ""}» se reversan y se generan de nuevo con el repartidor elegido.`}
      pie={
        <>
          <Boton variante="secundario" onClick={cerrar}>
            Volver a equivalencias
          </Boton>
          <Boton
            disabled={!listo}
            onClick={() => {
              alConfirmar(eleccion === SIN_REPARTIDOR ? null : eleccion, motivo.trim());
              setEleccion("");
              setMotivo("");
            }}
          >
            Reasignar
          </Boton>
        </>
      }
    >
      <Selector
        etiqueta="Repartidor"
        valor={eleccion}
        alCambiar={setEleccion}
        opciones={[
          { valor: SIN_REPARTIDOR, texto: "Sin repartidor" },
          ...repartidores.map((r) => ({ valor: r.id, texto: r.nombre })),
        ]}
      />
      <AreaTexto
        etiqueta="Motivo"
        ayuda={`Escribe al menos ${MIN_MOTIVO} caracteres.`}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
    </Dialogo>
  );
}
