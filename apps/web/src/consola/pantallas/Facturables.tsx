import {
  Aviso,
  Boton,
  DialogoConfirmacion,
  EstadoLista,
  ListaVerificacion,
  Selector,
  Tabla,
  TarjetaIndicador,
  type ColumnaTabla,
} from "@lucg/ui";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { AvisoCerrado, ErrorCuentas, EstadoConsulta, LineaSinConexion, ListaPaginada, SinPermiso } from "../lib/componentes";
import {
  pedirFacturablesXlsx,
  useConfirmarFacturables,
  useCuentasFacturables,
  useFacturables,
  useMesesFacturables,
  usePorRevisar,
  useYo,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { ErrorApi } from "../lib/errores";
import { fechaHora, mesTexto, pesos } from "../lib/formato";
import { ENLACE, SIN_CONEXION } from "../lib/textos";
import {
  TEXTOS_FACTURABLES as T,
  textoConfirmacion,
  textoErrorFacturables,
  textosSegunHecho,
  textoVerificacion,
  type CodigoVerificacion,
} from "../lib/textosFacturables";
import { TEXTOS_TARIFAS } from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";
import EnviosFacturables from "./EnviosFacturables";

// Solo presentación (regla 5): cifras, verificación, qué bloquea, si se puede confirmar y la huella los da la API.

type Lista = NonNullable<ReturnType<typeof useFacturables>["data"]>;
type Municipio = Lista["por_municipio"][number];
type Revision = Lista["corregidos_despues"][number];

/** Valor de «Elige una cuenta»: `Selector` no tiene texto para el vacío. Nunca viaja a la API. */
const SIN_CUENTA = "ninguna";
/** La forma de un periodo que la API acepta; otra cosa en la URL se ignora. */
const PERIODO = /^20[2-9]\d-(0[1-9]|1[0-2])$/;

/** La página y el filtro de cada lista son de su cuenta y su mes: al cambiarlos se quitan de la URL. */
const SIN_PAGINAS = { posicion: null, pagina_envios: null, aviso_envios: null };
/** Ítems de la verificación que se resuelven en «Precios por resolver», con el aviso por el que se filtra. */
const AVISO_DE: Partial<Record<CodigoVerificacion, string>> = {
  ENVIOS_SIN_TARIFA: "SIN_TARIFA",
  ENVIOS_SIN_PESO: "SIN_PESO",
};

const C = T.columnas;
const columnasMunicipio: ColumnaTabla<Municipio>[] = [
  { clave: "municipio", titulo: C.municipio, celda: (f) => T.municipio(f.municipio) },
  { clave: "envios", titulo: C.envios, numerica: true, celda: (f) => String(f.envios) },
  { clave: "bultos", titulo: C.bultosEntregados, numerica: true, celda: (f) => String(f.bultos_entregados) },
];

const hora = (iso: string | null) => (iso ? fechaHora(iso) : "—");

/** Columnas de un envío que no suma o que se corrigió; el enlace conserva la cuenta del encabezado. */
function columnasRevision(conCuenta: string) {
  const guia: ColumnaTabla<Revision> = {
    clave: "guia",
    titulo: C.guia,
    celda: (f) => (
      <Link to={`/consola/envios/${f.envio_id}${conCuenta}`} className={`${ENLACE} tabular-nums`}>
        {f.guia_lucg}
      </Link>
    ),
  };
  const corregido: ColumnaTabla<Revision> = { clave: "corregido", titulo: C.corregidoEn, celda: (f) => hora(f.corregido_en) };
  const motivo: ColumnaTabla<Revision> = { clave: "motivo", titulo: C.motivo, celda: (f) => f.motivo_texto };
  return { guia, corregido, motivo };
}

function Titulo({ children }: { children: string }) {
  return <h2 className="font-display text-xl font-bold text-navy-900">{children}</h2>;
}

function PorRevisar({ cuentaId, periodo, total }: { cuentaId: string; periodo: string; total: number }) {
  const { poner, posicion, conCuenta } = useParamsUrl();
  const consulta = usePorRevisar(cuentaId, periodo, posicion);
  const irA = (p: number) => poner({ posicion: String(p) });
  useNoQuedarEnPaginaVacia(consulta.data, posicion, irA);
  const { guia, corregido, motivo } = columnasRevision(conCuenta);
  return (
    <section className="flex flex-col gap-3">
      <Titulo>{T.porRevisarTitulo(total)}</Titulo>
      <p className="text-sm text-ink">{T.ayudaPorRevisar}</p>
      <ListaPaginada
        consulta={consulta}
        etiqueta={T.tarjetas.porRevisar}
        queCargar={T.queCargar}
        columnas={[
          guia,
          { clave: "referencia", titulo: C.referencia, celda: (f) => f.referencia ?? "—" },
          { clave: "hecho", titulo: C.hechoEn, celda: (f) => hora(f.hecho_en) },
          corregido,
          motivo,
        ]}
        claveFila={(f) => f.envio_id}
        alPaginar={irA}
        vacio={{
          titulo: textoVerificacion({ codigo: "ENVIOS_POR_REVISAR", cumplido: true, conteo: 0 }),
          instruccion: T.ayudaPorRevisar,
        }}
      />
    </section>
  );
}

function Corregidos({ filas }: { filas: Revision[] }) {
  const { conCuenta } = useParamsUrl();
  const { guia, corregido, motivo } = columnasRevision(conCuenta);
  const titulo = T.corregidosTitulo(filas.length);
  return (
    <section className="flex flex-col gap-3">
      <Titulo>{titulo}</Titulo>
      <Aviso tipo="alerta">{T.avisoCorregidos(filas.length)}</Aviso>
      <Tabla etiqueta={titulo} columnas={[guia, corregido, motivo]} filas={filas} claveFila={(f) => f.envio_id} />
    </section>
  );
}

const columnaValor: ColumnaTabla<Municipio> = {
  clave: "valor",
  titulo: C.valorEntregas,
  numerica: true,
  celda: (f) => (f.valor_entregas === null ? "—" : pesos(f.valor_entregas)),
};

/** «Total» va primera y ocupa dos columnas; la cifra es la de la API, «—» si ningún envío tiene valor. */
function TarjetaTotal({ totales: t }: { totales: Lista["totales"] }) {
  return (
    <div className="grid sm:col-span-2">
      <TarjetaIndicador
        etiqueta={T.tarjetas.total}
        cifra={t.total === null ? "—" : pesos(t.total)}
        detalle={T.detalleTotal({
          sinTarifa: t.sin_tarifa,
          devueltosCobrados: t.devueltos_cobrados,
          entregas: t.total_entregas,
          devoluciones: t.total_devoluciones,
        })}
      />
    </div>
  );
}

/** Las cifras y sus secciones; sin nada que mostrar, el vacío del mes. Con `con_valores`, además los precios. */
function Cifras({ lista }: { lista: Lista }) {
  const t = lista.totales;
  if (t.envios === 0 && t.devueltos === 0 && t.por_revisar === 0 && lista.corregidos_despues.length === 0) {
    return (
      <EstadoLista
        estado="vacio"
        titulo={T.vacioMesTitulo(lista.periodo)}
        instruccion={textosSegunHecho(lista.hecho_facturado).vacioInstruccion}
      />
    );
  }
  return (
    <>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {lista.con_valores ? <TarjetaTotal totales={t} /> : null}
        <TarjetaIndicador etiqueta={T.tarjetas.envios} cifra={String(t.envios)} />
        <TarjetaIndicador
          etiqueta={T.tarjetas.bultos}
          cifra={String(t.bultos_entregados)}
          detalle={T.deBultos(t.bultos_totales)}
        />
        <TarjetaIndicador etiqueta={T.tarjetas.periodoAnterior} cifra={String(t.de_periodo_anterior)} detalle={T.incluidos} />
        <TarjetaIndicador etiqueta={T.tarjetas.porRevisar} cifra={String(t.por_revisar)} detalle={T.noSuman} />
        <TarjetaIndicador
          etiqueta={T.tarjetas.devueltos}
          cifra={String(t.devueltos)}
          detalle={lista.con_valores ? T.devueltosCobrados(t.devueltos_cobrados ?? 0) : T.seInforman}
        />
        {lista.con_valores ? (
          <>
            <TarjetaIndicador etiqueta={T.tarjetas.sinTarifa} cifra={String(t.sin_tarifa ?? 0)} detalle={T.sinValor} />
            <TarjetaIndicador etiqueta={T.tarjetas.sinPeso} cifra={String(t.sin_peso ?? 0)} detalle={T.conPrecioBase} />
          </>
        ) : null}
      </div>
      {lista.por_municipio.length > 0 ? (
        <section className="flex flex-col gap-3">
          <Titulo>{T.porMunicipio}</Titulo>
          <Tabla
            etiqueta={T.porMunicipio}
            columnas={lista.con_valores ? [...columnasMunicipio, columnaValor] : columnasMunicipio}
            filas={lista.por_municipio}
            claveFila={(f) => f.municipio}
          />
        </section>
      ) : null}
      {lista.con_valores ? <EnviosFacturables cuentaId={lista.cuenta.id} periodo={lista.periodo} /> : null}
      {t.por_revisar > 0 ? <PorRevisar cuentaId={lista.cuenta.id} periodo={lista.periodo} total={t.por_revisar} /> : null}
      {lista.corregidos_despues.length > 0 ? <Corregidos filas={lista.corregidos_despues} /> : null}
    </>
  );
}

/** Los enlaces de un ítem pendiente; el de importaciones lleva la cuenta elegida aquí, no la del encabezado. */
function EnlaceVerificacion({ cuentaId, item }: { cuentaId: string; item: Lista["verificacion"][number] }) {
  const { params, conCuenta } = useParamsUrl();
  let destino: { a: string; texto: string };
  if (item.codigo === "MES_ANTERIOR_SIN_CONFIRMAR" && item.periodo) {
    const siguiente = new URLSearchParams(params);
    siguiente.set("periodo", item.periodo);
    for (const clave of Object.keys(SIN_PAGINAS)) siguiente.delete(clave);
    destino = { a: `/consola/reportes/facturables?${siguiente}`, texto: T.irAMes(item.periodo) };
  } else if (item.codigo === "IMPORTACIONES_SIN_TERMINAR") {
    destino = { a: `/consola/imile/importaciones?${new URLSearchParams({ cuenta: cuentaId })}`, texto: T.verImportaciones };
  } else if (AVISO_DE[item.codigo]) {
    const filtro = new URLSearchParams({ cuenta_id: cuentaId, aviso: AVISO_DE[item.codigo]! });
    const cuenta = params.get("cuenta");
    if (cuenta) filtro.set("cuenta", cuenta);
    destino = { a: `/consola/reportes/precios?${filtro}`, texto: TEXTOS_TARIFAS.verPorResolver };
  } else if (item.codigo === "CONFLICTOS_ABIERTOS") {
    destino = { a: `/consola/rutas/conflictos${conCuenta}`, texto: T.verConflictos };
  } else {
    return null;
  }
  return (
    <Link to={destino.a} className={ENLACE}>
      {destino.texto}
    </Link>
  );
}

function Verificacion({ lista }: { lista: Lista }) {
  return (
    <section className="flex flex-col gap-3">
      <Titulo>{T.verificacion}</Titulo>
      <ListaVerificacion
        etiqueta={T.verificacion}
        textoBloqueo={T.bloqueaConfirmacion}
        items={lista.verificacion.map((i) => ({
          clave: i.codigo,
          texto: textoVerificacion(i),
          cumplido: i.cumplido,
          bloquea: i.bloquea,
          detalle: i.cumplido ? undefined : <EnlaceVerificacion cuentaId={lista.cuenta.id} item={i} />,
        }))}
      />
    </section>
  );
}

/** Bloqueos del 409 (`extra.bloqueos`); una forma inesperada se ignora. */
function bloqueosDe(e: unknown): { codigo: CodigoVerificacion; conteo: number }[] {
  const lista = e instanceof ErrorApi && e.message === "LISTA_BLOQUEADA" ? e.extra?.bloqueos : undefined;
  if (!Array.isArray(lista)) return [];
  return lista.filter((b) => typeof b?.codigo === "string" && typeof b.conteo === "number");
}

function FalloConfirmar({ error }: { error: unknown }) {
  const bloqueos = bloqueosDe(error);
  return (
    <Aviso tipo="error">
      <span className="block">{textoErrorFacturables(error, T.falloConfirmar)}</span>
      {bloqueos.length > 0 ? (
        <ul className="mt-1 list-disc pl-5">
          {bloqueos.map((b) => (
            <li key={b.codigo}>{textoVerificacion({ ...b, cumplido: false })}</li>
          ))}
        </ul>
      ) : null}
    </Aviso>
  );
}

/** Un mes de una cuenta. Se monta con `key`: avisos y diálogo no se heredan a otro mes ni a otra cuenta. */
function Mes({ cuentaId, periodo }: { cuentaId: string; periodo: string }) {
  const enLinea = useEnLinea();
  const puedeConfirmar = useYo().data?.permisos.includes("facturables.confirmar") ?? false;
  const consulta = useFacturables(cuentaId, periodo);
  const confirmar = useConfirmarFacturables(cuentaId, periodo);
  const intencion = useIntencion();
  const [falloDescarga, setFalloDescarga] = useState<string | null>(null);
  const [descargando, setDescargando] = useState(false);
  /** La lista que la persona está viendo en el diálogo: su huella es la que viaja, aunque detrás llegue otra. */
  const [aConfirmar, setAConfirmar] = useState<Lista | null>(null);

  // La respuesta de confirmar manda mientras la consulta se refresca; cuando ella ya dice «confirmada», manda ella.
  const lista = consulta.data?.estado === "CONFIRMADA" ? consulta.data : (confirmar.data ?? consulta.data);
  // Si la lista ya quedó confirmada (también por otra persona), el fallo del intento no viene al caso.
  const fallo = confirmar.isError && lista?.estado !== "CONFIRMADA" ? <FalloConfirmar error={confirmar.error} /> : null;

  // Con un refresco fallido el diálogo no puede volver a abrirse solo con las cifras de antes.
  if (consulta.isError && aConfirmar) setAConfirmar(null);
  // Confirmar quita su botón de la pantalla: el foco pasa al resultado.
  const resultado = useRef<HTMLDivElement>(null);
  const resuelto = confirmar.isSuccess || confirmar.isError;
  useEffect(() => {
    if (resuelto) resultado.current?.focus();
  }, [resuelto]);

  if (consulta.error instanceof ErrorApi && consulta.error.message === "INTEGRIDAD_REPORTE") {
    return <Aviso tipo="error">{T.huellaNoCoincide}</Aviso>;
  }
  // Con un refresco fallido no se descarga ni se confirma sobre cifras viejas.
  if (!lista || (consulta.isError && !confirmar.data)) {
    return (
      <>
        {fallo}
        <EstadoConsulta consulta={{ ...consulta, data: undefined }} queCargar={T.queCargar} forma="tarjetas">
          {() => null}
        </EstadoConsulta>
      </>
    );
  }
  const confirmada = lista.estado === "CONFIRMADA";
  const conConfirmar = puedeConfirmar && !confirmada;
  const vista = aConfirmar ?? lista;

  function enviar() {
    // La misma clave al reintentar la misma huella; otra huella es otra intención (regla 4).
    const { huella } = vista;
    confirmar.mutate({ huella, clave: intencion(huella).clave });
  }

  function bajar() {
    setFalloDescarga(null);
    setDescargando(true);
    descargar(pedirFacturablesXlsx(cuentaId, periodo), `facturables-${periodo}${confirmada ? "" : "-borrador"}.xlsx`)
      .catch((e: unknown) => setFalloDescarga(textoErrorFacturables(e, T.falloDescarga)))
      .finally(() => setDescargando(false));
  }

  return (
    <>
      <div className="flex flex-col gap-2 sm:flex-row sm:justify-end">
        <Boton variante="secundario" ocupado={descargando} disabled={!enLinea || descargando} onClick={bajar}>
          {confirmada ? T.descargarExcel : T.descargarBorrador}
        </Boton>
        {conConfirmar ? (
          <Boton
            ocupado={confirmar.isPending}
            disabled={!lista.puede_confirmar || !enLinea || confirmar.isPending}
            onClick={() => setAConfirmar(lista)}
          >
            {T.confirmar}
          </Boton>
        ) : null}
      </div>
      {conConfirmar && !lista.puede_confirmar ? (
        <div className="text-sm text-ink sm:text-right">
          {lista.verificacion.some((i) => i.bloquea && !i.cumplido) ? <p>{T.resuelveBloqueos}</p> : null}
          {lista.totales.envios === 0 ? <p>{T.sinFacturables}</p> : null}
        </div>
      ) : null}
      <LineaSinConexion />
      {falloDescarga ? <Aviso tipo="error">{falloDescarga}</Aviso> : null}
      <div ref={resultado} tabIndex={-1} className="flex flex-col gap-4">
        {fallo}
        {/* Con otra huella, la API devolvió la lista que ya había confirmado otra persona. */}
        {confirmar.isSuccess ? (
          confirmar.data.huella === confirmar.variables.huella ? (
            <Aviso tipo="ok">{T.exito}</Aviso>
          ) : (
            <Aviso tipo="alerta">{T.confirmadaConOtraLista}</Aviso>
          )
        ) : null}
        {confirmada && lista.confirmacion ? (
          <AvisoCerrado huella={lista.huella}>
            {T.confirmada(lista.confirmacion.confirmada_en, lista.confirmacion.confirmada_por_nombre)}
          </AvisoCerrado>
        ) : (
          <Aviso tipo="info">{T.borrador}</Aviso>
        )}
      </div>
      {lista.verificacion.length > 0 ? <Verificacion lista={lista} /> : null}
      <Cifras lista={lista} />
      <DialogoConfirmacion
        abierto={aConfirmar !== null}
        // Solo el botón de la pantalla lo abre: aquí solo llega el cierre.
        alCambiarAbierto={() => setAConfirmar(null)}
        titulo={T.tituloConfirmar(vista.periodo)}
        cuerpo={textoConfirmacion({
          cuenta: vista.cuenta.nombre,
          envios: vista.totales.envios,
          bultos: vista.totales.bultos_entregados,
          porRevisar: vista.totales.por_revisar,
          hecho: vista.hecho_facturado,
          ...(vista.con_valores ? { total: vista.totales.total, sinTarifa: vista.totales.sin_tarifa } : {}),
        })}
        textoVolver={T.seguirRevisando}
        textoConfirmar={T.confirmar}
        variante="principal"
        alConfirmar={enviar}
      />
    </>
  );
}

/** Facturables (D-10 a D-16): una pantalla para el borrador y la confirmada de una cuenta y un mes. */
export default function Facturables() {
  const enLinea = useEnLinea();
  const { params, poner } = useParamsUrl();
  const cuentas = useCuentasFacturables();
  const todas = cuentas.data ?? [];
  // `cuenta_id` y no `cuenta` (la del marco). Sin elegir salvo que haya una sola: confirmar la equivocada no se deshace.
  const cuentaId = (todas.find((c) => c.id === params.get("cuenta_id")) ?? (todas.length === 1 ? todas[0] : undefined))?.id;
  const meses = useMesesFacturables(cuentaId);
  // El mes de la URL se respeta aunque `meses` no lo traiga todavía (la lista en caché puede ser más vieja que el enlace).
  const pedido = params.get("periodo");
  const periodo =
    cuentaId && meses.data ? (pedido && PERIODO.test(pedido) ? pedido : meses.data.periodo_inicial) : undefined;
  const { data: lista } = useFacturables(cuentaId, periodo);
  const opcionesMes: { periodo: string; texto: string }[] = (meses.data?.meses ?? []).map((m) => ({
    periodo: m.periodo,
    texto: T.opcionMes(m.periodo, m.estado),
  }));
  const falta = periodo !== undefined && !opcionesMes.some((m) => m.periodo === periodo);
  if (falta) {
    opcionesMes.push({ periodo, texto: lista ? T.opcionMes(periodo, lista.estado) : mesTexto(periodo) });
    opcionesMes.sort((a, b) => a.periodo.localeCompare(b.periodo));
  }
  const { refetch: pedirMeses } = meses;
  useEffect(() => {
    if (falta) void pedirMeses();
  }, [falta, periodo, pedirMeses]);

  // El mes en pantalla queda en la URL: confirmarlo cambia el `periodo_inicial` y no debe saltar a otro.
  useEffect(() => {
    if (periodo && (params.get("periodo") !== periodo || params.get("cuenta_id") !== cuentaId)) {
      poner({ cuenta_id: cuentaId!, periodo });
    }
  });

  function cuerpo() {
    // Con las cuentas ya en pantalla, un refresco fallido no desmonta el mes.
    if (cuentas.isError && !cuentas.data) {
      return cuentas.error instanceof ErrorApi && cuentas.error.status === 403 ? (
        <SinPermiso />
      ) : (
        <ErrorCuentas alReintentar={() => void cuentas.refetch()} />
      );
    }
    if (!cuentas.data) return enLinea ? null : <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />;
    if (!cuentaId) {
      return <EstadoLista estado="vacio" titulo={T.sinCuentaTitulo} instruccion={T.sinCuentaInstruccion} />;
    }
    if (!periodo) {
      return (
        <EstadoConsulta consulta={meses} queCargar={T.queCargar} forma="tarjetas">
          {() => null}
        </EstadoConsulta>
      );
    }
    return <Mes key={`${cuentaId}-${periodo}`} cuentaId={cuentaId} periodo={periodo} />;
  }

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{textosSegunHecho(lista?.hecho_facturado, lista?.con_valores).descripcion}</p>
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={T.cuenta}
            valor={cuentaId ?? SIN_CUENTA}
            disabled={!cuentas.data}
            alCambiar={(v) => poner({ cuenta_id: v === SIN_CUENTA ? null : v, periodo: null, ...SIN_PAGINAS })}
            opciones={[
              ...(todas.length === 1 ? [] : [{ valor: SIN_CUENTA, texto: T.eligeCuenta }]),
              ...todas.map((c) => ({ valor: c.id, texto: c.nombre })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.mes}
            valor={periodo ?? ""}
            disabled={!periodo}
            alCambiar={(v) => poner({ periodo: v, ...SIN_PAGINAS })}
            opciones={opcionesMes.map((m) => ({ valor: m.periodo, texto: m.texto }))}
          />
        </div>
      </div>
      {cuerpo()}
    </div>
  );
}
