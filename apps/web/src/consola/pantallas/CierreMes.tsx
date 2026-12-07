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
import { Link, Navigate, useLocation, useParams } from "react-router-dom";
import {
  pedirReporteCierreXlsx,
  periodoPorDefecto,
  useCerrarMes,
  useCuentas,
  useMunicipios,
  usePeriodos,
  useReporteCierre,
  useVerificacionCierre,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { ErrorApi } from "../lib/errores";
import { textoClaseRepartidor, textoEstadoImportacion, textoTipoArchivo, textoVerificacion } from "../lib/etiquetas";
import { fechaHora, mesTexto, pesos } from "../lib/formato";
import { useCuenta } from "../lib/useCuenta";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const SIN_CIERRE = "El cierre no está disponible sin conexión.";
const POR_CONFIRMAR = "por confirmar: gerencia";
const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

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

function SinPeriodo() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Cierre de mes IMILE</h1>
      <EstadoLista
        estado="vacio"
        titulo="Aún no hay periodos de liquidación"
        instruccion="Aún no hay periodos de liquidación. Se crean al importar entregas."
      />
    </div>
  );
}

/** `/consola/imile/cierre` sin periodo: va al ABIERTO más antiguo (el que toca cerrar en orden) o al más reciente. */
function CierreSinPeriodo() {
  const enLinea = useEnLinea();
  const { search } = useLocation();
  const periodos = usePeriodos();
  const d = periodos.data;
  if (!enLinea && !d) return <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
  if (periodos.isError) {
    return (
      <EstadoLista
        estado="error"
        mensaje="No pudimos cargar los periodos. Revisa la conexión y toca «Reintentar»."
        alReintentar={() => void periodos.refetch()}
      />
    );
  }
  if (!d) return <EstadoLista estado="cargando" forma="tabla" />;
  const destino = periodoPorDefecto(d, "abierto-mas-antiguo");
  if (destino === undefined) return <SinPeriodo />;
  return <Navigate replace to={`/consola/imile/cierre/${destino}${search}`} />;
}

function Detalle({ periodo, item, cuenta }: { periodo: string; item: Verificacion["items"][number]; cuenta?: string }) {
  const periodos = usePeriodos();
  const { search } = useLocation();
  const partes: ReactNode[] = [];
  if (cuenta) partes.push(<span key="cuenta">Cuenta: {cuenta}</span>);
  for (const i of item.detalle ?? []) {
    partes.push(
      <span key={i.id} className="block">
        {textoTipoArchivo(i.tipo)} · {textoEstadoImportacion(i.estado)} · {fechaHora(i.creado_en)}. Vuelve a subir el mismo
        archivo en «Cargar archivo» para reanudarla: no se duplica nada.
      </span>,
    );
  }
  if ((item.detalle?.length ?? 0) > 0) {
    partes.push(
      <Link key="imp" to={`/consola/imile/importaciones${search}`} className={ENLACE}>
        Ver importaciones
      </Link>,
    );
  }
  if (item.codigo === "DAS_PENDIENTES" && !item.cumplido) {
    partes.push(
      <Link key="eq" to={`/consola/imile/equivalencias${search}`} className={ENLACE}>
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

function SeccionVerificacion({ periodo, verificacion }: { periodo: string; verificacion: Verificacion }) {
  const cuentas = useCuentas();
  const nombres = new Map((cuentas.data ?? []).map((c) => [c.id, c.nombre]));
  if (verificacion.items.length === 0) return null;
  const items: ItemVerificacion[] = verificacion.items.map((i, n) => ({
    clave: `${i.codigo}-${i.cuenta_id ?? "global"}-${n}`,
    texto: textoVerificacion(i.codigo, i.cumplido, i.conteo),
    cumplido: i.cumplido,
    bloquea: i.bloquea,
    detalle: <Detalle periodo={periodo} item={i} cuenta={i.cuenta_id ? (nombres.get(i.cuenta_id) ?? i.cuenta_id) : undefined} />,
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

function textoMulta(r: Reporte["reporte"]): string {
  return r.multa.estado === "CALCULADA" && r.multa.total !== null ? pesos(r.multa.total) : POR_CONFIRMAR;
}

function ReporteMes({ reporte }: { reporte: Reporte }) {
  const municipios = useMunicipios();
  const nombres = new Map((municipios.data ?? []).map((m) => [m.codigo, m.nombre]));
  const nombreMunicipio = (codigo: string | null) => (codigo === null ? "—" : (nombres.get(codigo) ?? codigo));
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
      celda: (f) => (f.multa_estado === "CALCULADA" && f.multa_monto !== null ? pesos(f.multa_monto) : POR_CONFIRMAR),
    },
  ];
  const ultima = r.aviso.ultima_entrega_importada;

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
        <TarjetaIndicador etiqueta="Entregados tarde" cifra={String(r.tarde.length)} />
        <TarjetaIndicador etiqueta="Multa" cifra={textoMulta(r)} />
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
          <SeccionVerificacion periodo={periodo} verificacion={v} />
          <Aviso tipo="info">Esta cuenta no tiene reporte IMILE en este periodo.</Aviso>
        </>
      );
    }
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
        <SeccionVerificacion periodo={periodo} verificacion={v} />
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
          {cerrado ? null : (
            <Boton
              variante="peligro"
              ocupado={cerrar.isPending}
              disabled={!puedeCerrar || !enLinea || cerrar.isPending}
              onClick={() => setConfirmando(true)}
            >
              Cerrar mes
            </Boton>
          )}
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
        <Aviso tipo="ok">
          <span className="block font-bold">Mes cerrado ({mesTexto(periodo)}). Estado: CERRADO.</span>
          <span className="block">
            Reporte congelado{cerradoEn ? ` el ${fechaHora(cerradoEn)}` : ""}
            {cerradoPor ? `. Cerrado por ${cerradoPor}` : ""}. No se puede cerrar ni editar de nuevo.
          </span>
          {huella ? (
            <span className="block">
              Huella: <code className="break-all">{huella}</code>
            </span>
          ) : null}
        </Aviso>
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
  return periodo ? <CierrePeriodo key={periodo} periodo={periodo} /> : <CierreSinPeriodo />;
}
