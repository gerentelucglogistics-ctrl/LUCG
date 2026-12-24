import { Aviso, Boton, InsigniaEstado, InsigniaMarca, type ColumnaTabla } from "@lucg/ui";
import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { AvisoCerrado, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import {
  pedirLoteXlsx,
  useAccionesDevolucion,
  useBultosLote,
  useReenviarCorreoLote,
  useUrlActaDevolucion,
  useYo,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { fechaHora } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  MARCA_BULTO,
  MODALIDAD_SALIDA,
  TEXTOS_CERRADO,
  TEXTOS_CORREO,
  TEXTOS_LOTE,
  TEXTO_ESTADO_CORREO,
  textoErrorDevolucion,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoSalidaLote } from "./DialogosDevolucion";
import type { FichaLote } from "./LoteAbierto";

// Lote cerrado (4.1; UI-SPEC, superficie 4): acta, salida, correo y la situación de cada bulto. La acción principal y lo
// que se puede hacer salen de las acciones de la API cruzadas con los permisos (regla 5).

const T = TEXTOS_CERRADO;

type Bulto = FichaLote["entregados_por_imile"][number];

export function LoteCerrado({ lote }: { lote: FichaLote }) {
  const imile = [...new Set(lote.entregados_por_imile.map((b) => b.guia))];

  return (
    <>
      {lote.estado === "SIN_RECIBO" ? <Aviso tipo="info">{T.sinPendientes}</Aviso> : null}
      {imile.length > 0 ? <Aviso tipo="alerta">{T.entregadosPorImile(imile.join(", "))}</Aviso> : null}
      {lote.acta ? <Acta acta={lote.acta} /> : null}
      {lote.salida ? <Salida salida={lote.salida} /> : null}
      <Correo lote={lote} />
      <Bultos lote={lote} />
    </>
  );
}

/** Una sola acción principal por estado, a la derecha del h1; el PDF y el Excel van de secundarias. */
export function AccionesLoteCerrado({ lote }: { lote: FichaLote }) {
  const enLinea = useEnLinea();
  const { conCuenta } = useParamsUrl();
  const { permitidas } = useAccionesDevolucion();
  // Mientras no llega el perfil no se dice que falte nadie.
  const conPerfil = useYo().data !== undefined;
  const acciones = permitidas(lote.acciones_permitidas);
  const pdf = useUrlActaDevolucion(lote.id);
  const idPdf = useId();
  const [falloExcel, setFalloExcel] = useState<unknown>(null);
  // La salida se abre con el estado de ese momento: la ficha se refresca antes de que el diálogo se cierre.
  const [salida, setSalida] = useState<Pick<FichaLote, "id" | "estado"> | null>(null);
  const recibo = lote.acciones_permitidas.includes("CONFIRMAR_RECIBO");

  function bajarExcel() {
    setFalloExcel(null);
    descargar(pedirLoteXlsx(lote.id), T.nombreExcel(lote.numero)).catch(setFalloExcel);
  }

  return (
    <div className="flex flex-col gap-2 md:items-end">
      <div className="flex flex-wrap gap-3 md:justify-end">
        <Boton
          variante="secundario"
          ocupado={pdf.isPending}
          disabled={!lote.pdf_listo || !enLinea || pdf.isPending}
          aria-describedby={lote.pdf_listo ? undefined : idPdf}
          // La URL firmada se pide en el clic y se abre sin darle acceso a la consola.
          onClick={() =>
            pdf.mutate(undefined, { onSuccess: (d) => window.open(d.url, "_blank", "noopener,noreferrer") })
          }
        >
          {T.verPdf}
        </Boton>
        <Boton variante="secundario" disabled={!enLinea} onClick={bajarExcel}>
          {T.excel}
        </Boton>
        {acciones.includes("REGISTRAR_SALIDA") ? (
          <Boton disabled={!enLinea} onClick={() => setSalida({ id: lote.id, estado: lote.estado })}>
            {T.registrarSalida}
          </Boton>
        ) : null}
        {acciones.includes("CONFIRMAR_RECIBO") ? (
          <Boton asChild>
            <Link to={`/consola/bodega/devoluciones/lotes/${lote.id}/recibo${conCuenta}`}>
              {lote.estado === "CON_DIFERENCIAS" ? T.confirmarAparecido : T.confirmarRecibo}
            </Link>
          </Boton>
        ) : null}
      </div>
      {recibo && conPerfil && !acciones.includes("CONFIRMAR_RECIBO") ? (
        <p className="text-base text-ink">{T.faltaConfirmar}</p>
      ) : null}
      {lote.pdf_listo ? null : (
        <p id={idPdf} className="text-sm text-ink">
          {T.pdfEnProceso}
        </p>
      )}
      {pdf.isError ? <Aviso tipo="error">{textoErrorDevolucion(pdf.error, T.falloPdf)}</Aviso> : null}
      {falloExcel ? <Aviso tipo="error">{textoErrorDevolucion(falloExcel, T.falloExcel)}</Aviso> : null}
      <LineaSinConexion />
      <DialogoSalidaLote
        lote={salida ?? lote}
        abierto={salida !== null}
        alCerrar={() => setSalida(null)}
        alRegistrada={() => setSalida(null)}
      />
    </div>
  );
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-3 rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta"
    >
      <h2 id={id} className="font-display text-xl font-bold text-navy-900">
        {titulo}
      </h2>
      {children}
    </section>
  );
}

/** Lista de datos; los que no hay (`null`) no se pintan. */
function Datos({ datos }: { datos: [string, ReactNode][] }) {
  return (
    <dl className="grid gap-4 sm:grid-cols-3">
      {datos.map(([termino, valor]) =>
        valor === null ? null : (
          <div key={termino} className="flex flex-col gap-1">
            <dt className="text-sm text-muted">{termino}</dt>
            <dd className="text-base font-bold text-ink">{valor}</dd>
          </div>
        ),
      )}
    </dl>
  );
}

function Acta({ acta }: { acta: NonNullable<FichaLote["acta"]> }) {
  return (
    <Seccion titulo={T.acta(acta.numero)}>
      <Datos
        datos={[
          [T.cerradaEl, fechaHora(acta.cerrada_en)],
          [T.cerradaPor, acta.cerrada_por_nombre ?? "—"],
          [T.envios, acta.envios],
          [T.bultos, acta.bultos],
        ]}
      />
      <AvisoCerrado huella={acta.huella}>{T.actaSinCambios}</AvisoCerrado>
    </Seccion>
  );
}

function Salida({ salida }: { salida: NonNullable<FichaLote["salida"]> }) {
  return (
    <Seccion titulo={T.salida}>
      <Datos
        datos={[
          [T.modalidad, MODALIDAD_SALIDA[salida.modalidad].texto],
          [T.transportador, salida.transportador],
          [T.placa, salida.placa],
          [T.guiaTransportador, salida.guia_transportador],
          [T.listoEl, salida.listo_en ? fechaHora(salida.listo_en) : null],
          [T.hora, salida.salida_en ? fechaHora(salida.salida_en) : null],
          [T.registradaPor, salida.registrada_por_nombre],
        ]}
      />
    </Seccion>
  );
}

/** Estado del correo a la cuenta (D-13) y reenvío cuando falló. */
function Correo({ lote }: { lote: FichaLote }) {
  const enLinea = useEnLinea();
  const { conCuenta } = useParamsUrl();
  const { permitidas } = useAccionesDevolucion();
  const reenviar = useReenviarCorreoLote(lote.id);
  // Misma clave al reintentar el mismo reenvío; uno nuevo tras un éxito usa otra (regla 4).
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const correo = lote.correo;

  let estado: ReactNode;
  if (correo?.estado !== "FALLIDA") {
    estado = (
      <p className="text-base text-ink">
        {correo ? TEXTO_ESTADO_CORREO[correo.estado](correo.enviada_en) : TEXTOS_CORREO.sinCorreo}
      </p>
    );
  } else {
    estado = (
      <Aviso
        tipo="error"
        accion={
          permitidas(lote.acciones_permitidas).includes("REENVIAR_CORREO") ? (
            <Boton
              variante="secundario"
              ocupado={reenviar.isPending}
              disabled={!enLinea || reenviar.isPending}
              onClick={() => reenviar.mutate({ clave }, { onSuccess: () => setClave(crypto.randomUUID()) })}
            >
              {TEXTOS_CORREO.reenviar}
            </Boton>
          ) : undefined
        }
      >
        <p className="font-bold">{TEXTOS_CORREO.fallido}</p>
        {correo.sin_correos ? (
          <p>
            {TEXTOS_CORREO.sinDestinatarios}{" "}
            <Link to={`/consola/cuentas/${lote.cuenta_id}${conCuenta}`} className={ENLACE}>
              {TEXTOS_CORREO.agregarCorreos}
            </Link>
          </p>
        ) : (
          <p>{TEXTOS_CORREO.sinRespuesta}</p>
        )}
      </Aviso>
    );
  }

  return (
    <Seccion titulo={T.correo}>
      {estado}
      {reenviar.isSuccess ? <Aviso tipo="ok">{TEXTOS_CORREO.reenviando}</Aviso> : null}
      {reenviar.isError ? (
        <Aviso tipo="error">{textoErrorDevolucion(reenviar.error, TEXTOS_CORREO.falloReenviar)}</Aviso>
      ) : null}
    </Seccion>
  );
}

function EnlaceEnvio({ bulto }: { bulto: Bulto }) {
  const { conCuenta } = useParamsUrl();
  return (
    <Link to={`/consola/envios/${bulto.envio_id}${conCuenta}`} className={ENLACE}>
      {bulto.guia}
    </Link>
  );
}

/** La situación de hoy de cada bulto; lo que el acta congeló no cambia. */
function Bultos({ lote }: { lote: FichaLote }) {
  const [posicion, setPosicion] = useState(0);
  const consulta = useBultosLote(lote.id, posicion);
  const columnas: ColumnaTabla<Bulto>[] = [
    { clave: "guia", titulo: T.columnas.guia, celda: (b) => <EnlaceEnvio bulto={b} /> },
    { clave: "referencia", titulo: T.columnas.referencia, celda: (b) => b.referencia ?? "—" },
    { clave: "bulto", titulo: T.columnas.bulto, celda: (b) => b.codigo_mostrado },
    { clave: "motivo", titulo: T.columnas.motivo, celda: (b) => b.motivo },
    {
      clave: "situacion",
      titulo: T.columnas.situacion,
      celda: (b) => (
        <span className="flex flex-wrap items-center gap-2">
          <InsigniaEstado nombre={b.estado_nombre} grupo={b.grupo_panel} />
          {b.marcas.map((m) => (
            <InsigniaMarca key={m} texto={MARCA_BULTO[m]} />
          ))}
        </span>
      ),
    },
  ];
  return (
    <Seccion titulo={T.bultosDelLote}>
      <p className="text-sm text-muted">{T.notaSituacion}</p>
      <ListaPaginada<Bulto>
        consulta={consulta}
        etiqueta={T.bultosDelLote}
        queCargar={TEXTOS_LOTE.queCargar.bultos}
        vacio={{ titulo: TEXTOS_LOTE.vacioTitulo, instruccion: "" }}
        columnas={columnas}
        claveFila={(b) => b.bulto_id}
        alPaginar={setPosicion}
      />
    </Seccion>
  );
}
