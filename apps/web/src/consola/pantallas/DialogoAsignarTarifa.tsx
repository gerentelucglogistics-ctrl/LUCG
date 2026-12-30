import { AreaTexto, Aviso, Boton, Dialogo, Esqueleto, Selector } from "@lucg/ui";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useState } from "react";
import { useIntencion } from "../lib/clave";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import { claves, useAsignarTarifa, useEfectoAsignacion, useOpcionesAsignacion } from "../lib/consultas";
import { MIN_MOTIVO } from "../lib/etiquetas";
import { codigoError } from "../lib/textosBodega";
import {
  FALLOS_TARIFAS,
  textoErrorTarifas,
  textoOpcionTarifa,
  TEXTOS_ASIGNAR as T,
  TEXTOS_PESO,
} from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";

/** El envío ya no se puede asignar: lo que está en pantalla quedó viejo. */
const YA_RESUELTO = ["ENVIO_CON_PRECIO", "ENVIO_NO_ASIGNABLE"];

/** Un envío, o los de la cuenta que la API deja asignar («Precios por resolver», con aviso «Sin tarifa»). */
export type AlcanceAsignacion =
  | {
      tipo: "UNO";
      envioId: string;
      cuentaId: string;
      guia: string;
      aceptado: string | null;
      /** Falta la llegada y la fecha puede cambiar (D-21). */
      provisional: boolean;
      sinMunicipio: boolean;
    }
  | { tipo: "VARIOS"; cuentaId: string; cuenta: string };

/**
 * Asignar una tarifa a uno o a varios envíos sin precio (5.1, D-12). Se monta al abrir. Las tarifas posibles, cuántos
 * envíos toca y el precio que quedará los da la API antes de guardar (regla 5); la huella viaja al asignar.
 */
export function DialogoAsignarTarifa({
  alcance,
  alCerrar,
  alAsignada,
}: {
  alcance: AlcanceAsignacion;
  alCerrar: () => void;
  alAsignada: (mensaje: string) => void;
}) {
  const enLinea = useEnLinea();
  const cliente = useQueryClient();
  const opciones = useOpcionesAsignacion(alcance.cuentaId);
  const { mutate: pedirEfecto, ...efecto } = useEfectoAsignacion();
  const asignar = useAsignarTarifa();
  const intencion = useIntencion();
  const [elegida, setElegida] = useState<string | null>(null);
  const [motivo, setMotivo] = useState("");
  const [faltas, setFaltas] = useState<{ tarifa?: string; motivo?: string }>({});
  const tarifa = elegida ?? (opciones.data?.length === 1 ? opciones.data[0]!.id : "");
  const envioId = alcance.tipo === "UNO" ? alcance.envioId : null;
  const { cuentaId } = alcance;

  const calcular = useCallback(
    (tarifaId: string) => {
      const alcanceApi = envioId ? { envio_id: envioId } : { cuenta_id: cuentaId, aviso: "SIN_TARIFA" as const };
      pedirEfecto({ alcance: alcanceApi, tarifa_id: tarifaId }, {
        // Otra persona lo resolvió mientras tanto: se recargan el envío y «Precios por resolver».
        onError: (e) => {
          if (envioId && YA_RESUELTO.includes(codigoError(e) ?? "")) {
            void cliente.invalidateQueries({ queryKey: claves.envio(envioId), exact: true });
            void cliente.invalidateQueries({ queryKey: claves.tarifasCuenta.porResolverTodo });
          }
        },
      });
    },
    [envioId, cuentaId, cliente, pedirEfecto],
  );

  useEffect(() => {
    if (tarifa) calcular(tarifa);
  }, [tarifa, calcular]);

  // Solo vale el efecto de la tarifa elegida.
  const vigente = efecto.variables?.tarifa_id === tarifa ? efecto.data : undefined;
  // En lote, una tarifa puede no servirle a ninguno: la API rechazaría asignarla.
  const asignable = vigente !== undefined && vigente.envios > 0;

  function guardar() {
    const corto = motivo.trim().length < MIN_MOTIVO;
    setFaltas({ tarifa: tarifa ? undefined : T.eligeLaTarifa, motivo: corto ? T.ayudaMotivo : undefined });
    if (!tarifa || corto || !vigente || !asignable || !efecto.variables) return;
    const cuerpo = { ...efecto.variables, motivo: motivo.trim(), huella: vigente.huella };
    asignar.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      {
        onSuccess: (r) => alAsignada(T.exito(r.envios)),
        onError: (e) => {
          if (codigoError(e) === "EFECTO_CAMBIO") calcular(tarifa);
        },
      },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a || asignar.isPending ? undefined : alCerrar())}
      titulo={T.titulo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          // Sin tarifa elegida se puede tocar, para decir qué falta; con ella, hace falta su efecto.
          habilitado={tarifa === "" || asignable}
          ocupado={asignar.isPending}
          textoGuardar={T.boton}
          textoVolver={T.cancelar}
          esperarAlGuardar
        />
      }
    >
      {alcance.tipo === "UNO" ? (
        <p className="text-base text-ink">
          {alcance.aceptado ? T.uno(alcance.guia, alcance.aceptado, alcance.provisional) : `${TEXTOS_PESO.guia(alcance.guia)}.`}
        </p>
      ) : vigente && asignable ? (
        <p className="text-base text-ink">{T.varios(vigente.envios, alcance.cuenta)}</p>
      ) : null}
      {alcance.tipo === "VARIOS" || alcance.sinMunicipio ? (
        <p className="text-sm text-muted">{T.sinMunicipio}</p>
      ) : null}
      <Selector
        etiqueta={T.tarifa}
        opciones={(opciones.data ?? []).map((o) => ({ valor: o.id, texto: textoOpcionTarifa(o) }))}
        valor={tarifa}
        alCambiar={(v) => {
          setElegida(v);
          setFaltas((f) => ({ ...f, tarifa: undefined }));
          asignar.reset();
        }}
        disabled={opciones.isPending || asignar.isPending}
        error={faltas.tarifa}
      />
      {opciones.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" disabled={!enLinea} onClick={() => void opciones.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar las tarifas. Revisa la conexión y toca «Reintentar».
        </Aviso>
      ) : null}
      <div aria-live="polite">
        {efecto.isPending ? (
          <div role="status">
            <span className="sr-only">Cargando…</span>
            <Esqueleto className="h-6 w-1/2" />
          </div>
        ) : null}
        {vigente && !efecto.isPending ? (
          <p className="text-base font-bold text-ink tabular-nums">{asignable ? T.efecto(vigente) : T.sinEnvios}</p>
        ) : null}
      </div>
      {efecto.isError && tarifa ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" disabled={!enLinea} onClick={() => calcular(tarifa)}>
              Reintentar
            </Boton>
          }
        >
          {textoErrorTarifas(efecto.error, FALLOS_TARIFAS.asignar)}
        </Aviso>
      ) : null}
      <AreaTexto
        etiqueta={T.motivo}
        ayuda={faltas.motivo ? undefined : T.ayudaMotivo}
        error={faltas.motivo}
        value={motivo}
        maxLength={500}
        onChange={(e) => {
          setMotivo(e.target.value);
          setFaltas((f) => ({ ...f, motivo: undefined }));
        }}
        disabled={asignar.isPending}
      />
      {asignar.isError ? <Aviso tipo="error">{textoErrorTarifas(asignar.error, FALLOS_TARIFAS.asignar)}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}
