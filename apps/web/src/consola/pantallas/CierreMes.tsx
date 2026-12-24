import {
  Aviso,
  Boton,
  DialogoConfirmacion,
  EstadoLista,
  ListaVerificacion,
  Tabla,
  TarjetaIndicador,
  type ColumnaTabla,
  type ItemVerificacion,
} from "@lucg/ui";
import { useState, type ReactNode } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { AvisoCerrado, RedirigirAPeriodo, SinConector } from "../lib/componentes";
import { esCuentaSinConector } from "../lib/conector";
import {
  pedirReporteCierreXlsx,
  useCerrarMes,
  useCuentasAdmin,
  useNombreMunicipio,
  usePeriodos,
  useReporteCierre,
  useVerificacionCierre,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { ErrorApi } from "../lib/errores";
import { textoClaseRepartidor, textoEstadoImportacion, textoTipoArchivo, textoVerificacion } from "../lib/etiquetas";
import { fechaHora, mesTexto, textoMulta } from "../lib/formato";
import { ENLACE, SIN_CONEXION } from "../lib/textos";
import { TEXTOS_VENCIDOS_DEVOLUCION } from "../lib/textosDevolucion";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CIERRE = "El cierre no está disponible sin conexión.";

type Reporte = NonNullable<ReturnType<typeof useReporteCierre>["data"]>;
type Verificacion = NonNullable<ReturnType<typeof useVerificacionCierre>["data"]>;
type PorRepartidor = Reporte["reporte"]["entregas"]["por_repartidor"][number];
type PorMunicipio = Reporte["reporte"]["entregas"]["por_municipio"][number];
type FilaCorte = Reporte["reporte"]["vencidos"][number];

/** El texto de un fallo del cierre sale de lo que devolvió la API; la web no lo reinterpreta. */
function textoFalloCierre(e: unknown): string {
  if (e instanceof ErrorApi) {
    if (e.status === 403) return "Tu usuario no puede cerrar el mes.";
    if (e.status === 409 && e.detalle) return e.detalle;
  }
  return "No pudimos cerrar el mes. Revisa la conexión e inténtalo de nuevo.";
}

type Bloqueo = { codigo: string; conteo: number };

/** Bloqueos que devolvió el 409 (`extra.bloqueos`); una forma inesperada se ignora. */
function bloqueosDe(e: unknown): Bloqueo[] {
  if (!(e instanceof ErrorApi) || e.message !== "CIERRE_BLOQUEADO") return [];
  const lista = e.extra?.bloqueos;
  if (!Array.isArray(lista)) return [];
  return lista.flatMap((b) =>
    typeof b === "object" && b !== null && typeof b.codigo === "string" && typeof b.conteo === "number"
      ? [{ codigo: b.codigo, conteo: b.conteo }]
      : [],
  );
}

function Detalle({
  periodo,
  item,
  cuenta,
  inactiva,
  conEnlaces,
}: {
  periodo: string;
  item: Verificacion["items"][number];
  cuenta?: string;
  inactiva: boolean;
  conEnlaces: boolean;
}) {
  const periodos = usePeriodos();
  const { search } = useLocation();
  // Los enlaces van a la cuenta del ítem, no a la del encabezado.
  const deLaCuenta = item.cuenta_id ? `?${new URLSearchParams({ cuenta: item.cuenta_id })}` : search;
  const partes: ReactNode[] = [];
  if (cuenta) partes.push(<span key="cuenta">Cuenta: {cuenta}</span>);
  for (const i of item.detalle ?? []) {
    partes.push(
      <span key={i.id} className="block">
        {textoTipoArchivo(i.tipo)} · {textoEstadoImportacion(i.estado)} · {fechaHora(i.creado_en)}.
        {inactiva ? null : " Vuelve a subir el mismo archivo en «Cargar archivo» para reanudarla: no se duplica nada."}
      </span>,
    );
  }
  // Una cuenta inactiva no se puede elegir en el encabezado (D-12 de 3.5.1): antes hay que reactivarla.
  if (inactiva && item.bloquea && !item.cumplido) {
    partes.push(
      <span key="inactiva">La cuenta está inactiva. Reactívala en Administración, en Cuentas, para resolver este bloqueo.</span>,
    );
  }
  if (conEnlaces && !inactiva && (item.detalle?.length ?? 0) > 0) {
    partes.push(
      <Link key="imp" to={`/consola/imile/importaciones${deLaCuenta}`} className={ENLACE}>
        Ver importaciones
      </Link>,
    );
  }
  if (conEnlaces && !inactiva && item.codigo === "DAS_PENDIENTES" && !item.cumplido) {
    partes.push(
      <Link key="eq" to={`/consola/imile/equivalencias${deLaCuenta}`} className={ENLACE}>
        Resolver equivalencias
      </Link>,
    );
  }
  if (item.codigo === "PERIODO_ANTERIOR_ABIERTO" && !item.cumplido) {
    const anterior = (periodos.data ?? [])
      .filter((p) => p.estado === "ABIERTO" && p.periodo < periodo)
      .sort((a, b) => a.periodo.localeCompare(b.periodo))[0];
    if (anterior) {
      partes.push(
        <Link key="ant" to={`/consola/imile/cierre/${anterior.periodo}${search}`} className={ENLACE}>
          Ir a {mesTexto(anterior.periodo)}
        </Link>,
      );
    }
  }
  return partes.length === 0 ? null : <span className="flex flex-col gap-1">{partes}</span>;
}

/** Solo se monta con algo que mostrar: un mes cerrado no trae verificación y no pide las cuentas. */
function SeccionVerificacion({ periodo, verificacion }: { periodo: string; verificacion: Verificacion }) {
  // La verificación es de todas las cuentas, también inactivas y de otros tipos (D-12 de 3.5.1).
  const cuentas = useCuentasAdmin(undefined, undefined);
  const porId = new Map((cuentas.data ?? []).map((c) => [c.id, c]));
  const items: ItemVerificacion[] = verificacion.items.map((i, n) => ({
    clave: `${i.codigo}-${i.cuenta_id ?? "global"}-${n}`,
    texto: textoVerificacion(i.codigo, i.cumplido, i.conteo),
    cumplido: i.cumplido,
    bloquea: i.bloquea,
    // Mientras cargan los nombres no se muestra la línea, así no parpadea el uuid.
    detalle: (
      <Detalle
        periodo={periodo}
        item={i}
        cuenta={i.cuenta_id && !cuentas.isPending ? (porId.get(i.cuenta_id)?.nombre ?? i.cuenta_id) : undefined}
        conEnlaces={!cuentas.isPending}
        inactiva={i.cuenta_id ? porId.get(i.cuenta_id)?.estado === "INACTIVA" : false}
      />
    ),
  }));
  return (
    <section className="flex flex-col gap-3" aria-labelledby="titulo-verificacion">
      <h2 id="titulo-verificacion" className="text-xl font-bold text-navy-900">
        Verificación previa
      </h2>
      <ListaVerificacion items={items} />
    </section>
  );
}

function ReporteMes({ reporte }: { reporte: Reporte }) {
  const nombreMunicipio = useNombreMunicipio();
  const r = reporte.reporte;

  const porRepartidor: ColumnaTabla<PorRepartidor>[] = [
    { clave: "nombre", titulo: "Repartidor", celda: (f) => f.nombre ?? "Sin repartidor" },
    { clave: "das", titulo: "DA", celda: (f) => (f.das.length === 0 ? "—" : f.das.join(", ")) },
    { clave: "clase", titulo: "Clase", celda: (f) => textoClaseRepartidor(f.clase) },
    { clave: "entregas", titulo: "Entregas", numerica: true, celda: (f) => String(f.entregas) },
  ];
  const porMunicipio: ColumnaTabla<PorMunicipio>[] = [
    { clave: "municipio", titulo: "Municipio", celda: (f) => nombreMunicipio(f.municipio_codigo) },
    { clave: "entregas", titulo: "Entregas", numerica: true, celda: (f) => String(f.entregas) },
  ];
  const filasCorte: ColumnaTabla<FilaCorte>[] = [
    { clave: "guia", titulo: "Guía", celda: (f) => f.guia ?? f.guia_lucg },
    { clave: "municipio", titulo: "Municipio", celda: (f) => nombreMunicipio(f.municipio_codigo) },
    { clave: "limite", titulo: "Fecha límite", celda: (f) => fechaHora(f.fecha_limite) },
    { clave: "retraso", titulo: "Días de retraso", numerica: true, celda: (f) => String(f.retraso_dias) },
    {
      clave: "multa",
      titulo: "Multa",
      numerica: true,
      celda: (f) => textoMulta(f.multa_estado, f.multa_monto),
    },
  ];
  const ultima = r.aviso.ultima_entrega_importada;
  // null o ausente: mes congelado antes de 4.1. El grupo nunca se calculó y no se pinta, ni en 0 (ADR-018).
  const enDevolucion = r.vencidos_en_devolucion;

  return (
    <section className="flex flex-col gap-4" aria-labelledby="titulo-reporte">
      <h2 id="titulo-reporte" className="text-xl font-bold text-navy-900">
        {reporte.estado === "CERRADO" ? "Reporte congelado" : "Reporte en borrador"}
      </h2>
      <p className="text-sm text-ink">
        {ultima
          ? `Última entrega importada de este periodo: ${fechaHora(ultima)}.`
          : "Aún no se importan entregas de este periodo."}{" "}
        Corte:{" "}
        {fechaHora(reporte.corte)}.
      </p>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <TarjetaIndicador etiqueta="Entregas del mes" cifra={String(r.entregas.total)} />
        <TarjetaIndicador etiqueta="Vencidos al corte" cifra={String(r.vencidos.length)} />
        {enDevolucion ? (
          <TarjetaIndicador etiqueta={TEXTOS_VENCIDOS_DEVOLUCION.tarjetaCorte} cifra={String(enDevolucion.length)} />
        ) : null}
        <TarjetaIndicador etiqueta="Entregados tarde" cifra={String(r.tarde.length)} />
        <TarjetaIndicador etiqueta="Multa" cifra={textoMulta(r.multa.estado, r.multa.total)} />
        <TarjetaIndicador etiqueta="Pendientes al corte" cifra={String(r.pendientes_al_corte)} />
      </div>
      {r.entregas.por_repartidor.length > 0 ? (
        <Tabla
          etiqueta="Entregas por repartidor"
          columnas={porRepartidor}
          filas={r.entregas.por_repartidor}
          claveFila={(f) => `${f.clase}-${f.repartidor_id ?? "sin"}`}
        />
      ) : null}
      {r.entregas.por_municipio.length > 0 ? (
        <Tabla
          etiqueta="Entregas por municipio"
          columnas={porMunicipio}
          filas={r.entregas.por_municipio}
          claveFila={(f) => f.municipio_codigo ?? "sin"}
        />
      ) : null}
      {r.vencidos.length > 0 ? (
        <Tabla etiqueta="Vencidos al corte" columnas={filasCorte} filas={r.vencidos} claveFila={(f) => f.guia_lucg} />
      ) : null}
      {enDevolucion && enDevolucion.length > 0 ? (
        <Tabla
          etiqueta={TEXTOS_VENCIDOS_DEVOLUCION.pestana}
          columnas={filasCorte}
          filas={enDevolucion}
          claveFila={(f) => f.guia_lucg}
        />
      ) : null}
      {r.tarde.length > 0 ? (
        <Tabla etiqueta="Entregados tarde" columnas={filasCorte} filas={r.tarde} claveFila={(f) => f.guia_lucg} />
      ) : null}
    </section>
  );
}

function CierrePeriodo({ periodo }: { periodo: string }) {
  const enLinea = useEnLinea();
  const { cuentaId, cuenta } = useCuenta();
  const verificacion = useVerificacionCierre(periodo);
  const reporte = useReporteCierre(periodo, cuentaId);
  const periodos = usePeriodos();
  const cerrar = useCerrarMes();
  const [confirmando, setConfirmando] = useState(false);
  const [falloDescarga, setFalloDescarga] = useState(false);

  const v = verificacion.data;
  const rep = reporte.data;
  const delPeriodo = periodos.data?.find((p) => p.periodo === periodo);
  const cerrado = cerrar.data?.estado === "CERRADO" || v?.estado === "CERRADO" || rep?.estado === "CERRADO";
  const cerradoEn = cerrar.data?.cerrado_en ?? delPeriodo?.cerrado_en ?? rep?.congelado_en ?? null;
  const huella = cerrar.data?.huella ?? delPeriodo?.huella ?? rep?.huella ?? null;
  const cerradoPor = cerrar.data?.cerrado_por ?? delPeriodo?.cerrado_por ?? rep?.cerrado_por ?? null;
  const puedeCerrar = v?.puede_cerrar === true && !cerrado;
  const bloqueos = bloqueosDe(cerrar.error);

  function bajarReporte() {
    if (!cuentaId) return;
    setFalloDescarga(false);
    descargar(pedirReporteCierreXlsx(periodo, cuentaId), `reporte-cierre-imile-${periodo}.xlsx`).catch(() =>
      setFalloDescarga(true),
    );
  }

  function cuerpo() {
    if (!enLinea && !v && !rep) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    const sinReporte = reporte.error instanceof ErrorApi && reporte.error.status === 404;
    if (sinReporte && v) {
      return (
        <>
          {v.items.length > 0 ? <SeccionVerificacion periodo={periodo} verificacion={v} /> : null}
          <Aviso tipo="info">Esta cuenta no tiene reporte IMILE en este periodo.</Aviso>
        </>
      );
    }
    if (esCuentaSinConector(reporte.error)) return <SinConector />;
    if (verificacion.isError || reporte.isError) {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar el cierre del mes. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => {
            void verificacion.refetch();
            void reporte.refetch();
          }}
        />
      );
    }
    if (!v || !rep) return <EstadoLista estado="cargando" forma="tabla" />;
    return (
      <>
        {v.items.length > 0 ? <SeccionVerificacion periodo={periodo} verificacion={v} /> : null}
        <ReporteMes reporte={rep} />
      </>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Cierre de mes IMILE · {mesTexto(periodo)}</h1>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Boton variante="secundario" disabled={!enLinea || !cuentaId || !rep} onClick={bajarReporte}>
            Descargar reporte .xlsx
          </Boton>
          {/* Sin verificación no se sabe si el mes sigue abierto: el botón espera a la API (no se pinta y luego desaparece). */}
          {v && !cerrado ? (
            <Boton
              variante="peligro"
              ocupado={cerrar.isPending}
              disabled={!puedeCerrar || !enLinea || cerrar.isPending}
              onClick={() => setConfirmando(true)}
            >
              Cerrar mes
            </Boton>
          ) : null}
        </div>
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_CIERRE}</p> : null}
      {v && !cerrado && !v.puede_cerrar ? (
        <p className="text-sm text-ink">Resuelve los bloqueos de la verificación para poder cerrar el mes.</p>
      ) : null}
      {cuenta ? <p className="text-sm text-muted">Reporte de la cuenta {cuenta.nombre}.</p> : null}
      <Aviso tipo="info">
        El reporte IMILE cuenta las entregas por mes de entrega y la liquidación, por periodo de destino. Después del
        primer cierre pueden diferir.
      </Aviso>
      {cerrado ? (
        <AvisoCerrado huella={huella}>
          <span className="block font-bold">Mes cerrado ({mesTexto(periodo)}). Estado: CERRADO.</span>
          <span className="block">
            Reporte congelado{cerradoEn ? ` el ${fechaHora(cerradoEn)}` : ""}
            {cerradoPor ? `. Cerrado por ${cerradoPor}` : ""}. No se puede cerrar ni editar de nuevo.
          </span>
        </AvisoCerrado>
      ) : null}
      {cerrar.isError ? (
        <Aviso tipo="error">
          <span className="block">{textoFalloCierre(cerrar.error)}</span>
          {bloqueos.length > 0 ? (
            <ul className="mt-1 list-disc pl-5">
              {bloqueos.map((b, n) => (
                <li key={`${b.codigo}-${n}`}>{textoVerificacion(b.codigo, false, b.conteo)}</li>
              ))}
            </ul>
          ) : null}
        </Aviso>
      ) : null}
      {falloDescarga ? <Aviso tipo="error">No pudimos descargar el reporte. Inténtalo de nuevo.</Aviso> : null}
      {cuerpo()}
      <DialogoConfirmacion
        abierto={confirmando}
        alCambiarAbierto={setConfirmando}
        titulo={`Cerrar el mes de ${mesTexto(periodo)}`}
        cuerpo="Las cifras de este mes quedarán congeladas para todas las cuentas. Esta acción no se puede deshacer."
        textoVolver="Volver al cierre"
        textoConfirmar="Cerrar mes"
        variante="peligro"
        alConfirmar={() => cerrar.mutate(periodo)}
      />
    </div>
  );
}

/** Cierre de mes IMILE (D-01.8): verificación previa de la API, reporte y «Cerrar mes». La API decide; la web muestra. */
export default function CierreMes() {
  const { periodo } = useParams();
  // `key`: el cierre, el diálogo y los avisos son de un periodo; al cambiar de mes no deben heredarse.
  return periodo ? (
    <CierrePeriodo key={periodo} periodo={periodo} />
  ) : (
    <RedirigirAPeriodo titulo="Cierre de mes IMILE" abierto="abierto-mas-antiguo" destino="/consola/imile/cierre" />
  );
}
