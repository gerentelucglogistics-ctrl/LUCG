import {
  AreaTexto,
  Aviso,
  Boton,
  Campo,
  Dialogo,
  InsigniaEstado,
  InsigniaMarca,
  Tabla,
  type ColumnaTabla,
} from "@lucg/ui";
import { useId, useRef, useState, type ReactNode, type Ref, type RefObject } from "react";
import { Link } from "react-router-dom";
import { useIntencion } from "../lib/clave";
import { AvisoCerrado, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import {
  pedirLoteXlsx,
  useAccionesDevolucion,
  useBultosLote,
  useDeclararSiniestro,
  useReenviarCorreoLote,
  useUrlActaDevolucion,
  useUrlActaFirmada,
  useYo,
} from "../lib/consultas";
import { descargar } from "../lib/descargar";
import { ErrorApi } from "../lib/errores";
import { MIN_MOTIVO } from "../lib/etiquetas";
import { fechaCorta, fechaHora } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import {
  MARCA_BULTO,
  MODALIDAD_SALIDA,
  TEXTOS_CERRADO,
  TEXTOS_CORREO,
  TEXTOS_LOTE,
  TEXTOS_SINIESTRO,
  TEXTO_ESTADO_CORREO,
  textoErrorDevolucion,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoSalidaLote } from "./DialogosDevolucion";
import type { FichaLote } from "./LoteAbierto";

// Lote cerrado (4.1; UI-SPEC, superficie 4): acta, salida, correo, recibos, diferencias y la situación de cada bulto. La acción principal y lo
// que se puede hacer salen de las acciones de la API cruzadas con los permisos (regla 5).

const T = TEXTOS_CERRADO;

type Bulto = FichaLote["entregados_por_imile"][number];
type Diferencia = FichaLote["diferencias"][number];
/** El bulto a declarar, lo que dice el diálogo según la tabla desde la que se pide y el título de esa tabla. */
type Siniestro = { bulto: Bulto; cuerpo: string; titulo: RefObject<HTMLHeadingElement | null> };

export function LoteCerrado({ lote }: { lote: FichaLote }) {
  const imile = [...new Set(lote.entregados_por_imile.map((b) => b.guia))];
  // El diálogo vive aquí: al declarar, la fila (y hasta la tabla) desaparece con el refresco de la ficha.
  const [siniestro, setSiniestro] = useState<Siniestro | null>(null);
  const tituloDiferencias = useRef<HTMLHeadingElement>(null);
  const tituloBultos = useRef<HTMLHeadingElement>(null);

  /** El botón que abrió el diálogo ya no está: el foco va al título de su sección, o al de los bultos si se fue. */
  function declarado({ titulo }: Siniestro) {
    setSiniestro(null);
    setTimeout(() => (titulo.current ?? tituloBultos.current)?.focus(), 0);
  }

  return (
    <>
      {lote.estado === "SIN_RECIBO" ? <Aviso tipo="info">{T.sinPendientes}</Aviso> : null}
      {imile.length > 0 ? <Aviso tipo="alerta">{T.entregadosPorImile(imile.join(", "))}</Aviso> : null}
      {lote.diferencias.length > 0 ? (
        <>
          <Aviso tipo="alerta">{T.avisoDiferencias(lote.diferencias.length)}</Aviso>
          <Diferencias
            filas={lote.diferencias}
            refTitulo={tituloDiferencias}
            alDeclarar={(bulto) =>
              setSiniestro({
                bulto,
                cuerpo: TEXTOS_SINIESTRO.cuerpoDiferencia(bulto.codigo_mostrado),
                titulo: tituloDiferencias,
              })
            }
          />
        </>
      ) : null}
      {lote.acta ? <Acta acta={lote.acta} /> : null}
      {lote.salida ? <Salida salida={lote.salida} /> : null}
      <Correo lote={lote} />
      <Recibos recibos={lote.recibos} />
      <Bultos
        loteId={lote.id}
        refTitulo={tituloBultos}
        alDeclarar={(bulto) =>
          setSiniestro({
            bulto,
            cuerpo: TEXTOS_SINIESTRO.cuerpoSinRecibo(bulto.codigo_mostrado),
            titulo: tituloBultos,
          })
        }
      />
      {siniestro ? (
        <DialogoSiniestro
          key={siniestro.bulto.bulto_id}
          loteId={lote.id}
          siniestro={siniestro}
          alCerrar={() => setSiniestro(null)}
          alDeclarado={() => declarado(siniestro)}
        />
      ) : null}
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

function Seccion({
  titulo,
  refTitulo,
  children,
}: {
  titulo: string;
  /** Con él, el título puede recibir el foco. */
  refTitulo?: Ref<HTMLHeadingElement>;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section
      aria-labelledby={id}
      className="flex flex-col gap-3 rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta"
    >
      <h2 id={id} ref={refTitulo} tabIndex={refTitulo ? -1 : undefined} className="font-display text-xl font-bold text-navy-900">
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
  // «La cuenta no tiene correos» ya está en pantalla: el rechazo por lo mismo no lo repite.
  const yaDicho =
    correo?.estado === "FALLIDA" &&
    correo.sin_correos &&
    reenviar.error instanceof ErrorApi &&
    reenviar.error.message === "SIN_DESTINATARIOS";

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
      {reenviar.isSuccess && correo?.estado === "PENDIENTE" ? <Aviso tipo="ok">{TEXTOS_CORREO.reenviando}</Aviso> : null}
      {reenviar.isError && !yaDicho ? (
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

/** «Declarar siniestro» en las filas donde la API la manda; sin ninguna que ofrecer no hay columna. */
function useColumnaSiniestro<F extends Bulto>(filas: F[], alDeclarar: (bulto: F) => void): ColumnaTabla<F>[] {
  const enLinea = useEnLinea();
  const { permitidas } = useAccionesDevolucion();
  const ofrece = (b: F) => permitidas(b.acciones).includes("DECLARAR_SINIESTRO");
  if (!filas.some(ofrece)) return [];
  return [
    {
      clave: "acciones",
      titulo: T.columnas.acciones,
      celda: (b) =>
        ofrece(b) ? (
          <Boton
            variante="secundario"
            disabled={!enLinea}
            aria-label={TEXTOS_SINIESTRO.nombreAccion(b.codigo_mostrado)}
            onClick={() => alDeclarar(b)}
          >
            {TEXTOS_SINIESTRO.accion}
          </Boton>
        ) : null,
    },
  ];
}

const columnaGuia: ColumnaTabla<Bulto> = {
  clave: "guia",
  titulo: T.columnas.guia,
  celda: (b) => <EnlaceEnvio bulto={b} />,
};
const columnaBulto: ColumnaTabla<Bulto> = { clave: "bulto", titulo: T.columnas.bulto, celda: (b) => b.codigo_mostrado };
const columnaMotivo: ColumnaTabla<Bulto> = { clave: "motivo", titulo: T.columnas.motivo, celda: (b) => b.motivo };

function Diferencias({
  filas,
  refTitulo,
  alDeclarar,
}: {
  filas: Diferencia[];
  refTitulo: Ref<HTMLHeadingElement>;
  alDeclarar: (bulto: Diferencia) => void;
}) {
  const acciones = useColumnaSiniestro(filas, alDeclarar);
  return (
    <Seccion titulo={T.diferencias(filas.length)} refTitulo={refTitulo}>
      <Tabla<Diferencia>
        etiqueta={T.diferenciasTitulo}
        columnas={[
          columnaGuia,
          columnaBulto,
          columnaMotivo,
          { clave: "desde", titulo: T.columnas.desde, celda: (d) => fechaHora(d.desde) },
          ...acciones,
        ]}
        filas={filas}
        claveFila={(d) => d.bulto_id}
      />
    </Seccion>
  );
}

/** Uno por registro. Sin permiso la API manda el nombre y la fecha en null y no se ofrece el acta firmada. */
function Recibos({ recibos }: { recibos: FichaLote["recibos"] }) {
  const enLinea = useEnLinea();
  const { puede } = useAccionesDevolucion();
  const firmada = useUrlActaFirmada();
  return (
    <Seccion titulo={T.recibos}>
      {recibos.length === 0 ? <p className="text-base text-ink">{T.sinRecibos}</p> : null}
      <ul className="flex flex-col divide-y divide-line">
        {recibos.map((r) => (
          <li key={r.id} className="flex flex-col gap-3 py-3 first:pt-0 last:pb-0">
            <Datos
              datos={[
                [T.recibio, r.recibio_nombre],
                [T.fecha, r.fecha_recibo ? fechaCorta(r.fecha_recibo) : null],
                [T.bultos, r.bultos],
              ]}
            />
            {puede("devoluciones.confirmar") ? (
              <Boton
                variante="secundario"
                className="self-start"
                disabled={!enLinea || firmada.isPending}
                onClick={() =>
                  firmada.mutate(r.id, { onSuccess: (d) => window.open(d.url, "_blank", "noopener,noreferrer") })
                }
              >
                {T.verActaFirmada}
              </Boton>
            ) : null}
          </li>
        ))}
      </ul>
      {firmada.isError ? (
        <Aviso tipo="error">{textoErrorDevolucion(firmada.error, T.falloActaFirmada)}</Aviso>
      ) : null}
    </Seccion>
  );
}

/** Confirmación destructiva con el valor que la cuenta cobró: nace vacío y el 0 es un valor. */
function DialogoSiniestro({
  loteId,
  siniestro: { bulto, cuerpo },
  alCerrar,
  alDeclarado,
}: {
  loteId: string;
  siniestro: Siniestro;
  alCerrar: () => void;
  alDeclarado: () => void;
}) {
  const S = TEXTOS_SINIESTRO;
  const enLinea = useEnLinea();
  const intencion = useIntencion();
  const declarar = useDeclararSiniestro(loteId);
  const [valor, setValor] = useState("");
  const [motivo, setMotivo] = useState("");
  const soporte = motivo.trim();
  // Solo pesos enteros: «1.500» no se adivina. La API valida el resto.
  const valorValido = /^\d{1,10}$/.test(valor);
  const valido = valorValido && soporte.length >= MIN_MOTIVO;

  function enviar() {
    const datos = { bulto_id: bulto.bulto_id, valor_cobrado: valor, motivo: soporte };
    // Con `mutateAsync`: el refresco de la ficha cambia el estado del lote antes de los avisos de `mutate`.
    declarar.mutateAsync({ ...datos, clave: intencion(datos).clave }).then(alDeclarado, () => undefined);
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(abierto) => (abierto ? undefined : alCerrar())}
      titulo={S.titulo}
      descripcion={cuerpo}
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            {S.volver}
          </Boton>
          <Boton
            variante="peligro"
            ocupado={declarar.isPending}
            disabled={!valido || !enLinea || declarar.isPending}
            onClick={enviar}
          >
            {S.confirmar}
          </Boton>
        </>
      }
    >
      <Campo
        etiqueta={S.valor}
        inputMode="numeric"
        autoComplete="off"
        value={valor}
        error={valor !== "" && !valorValido ? S.valorInvalido : undefined}
        onChange={(e) => setValor(e.target.value)}
      />
      <AreaTexto
        etiqueta={S.motivo}
        ayuda={S.ayudaMotivo(MIN_MOTIVO)}
        maxLength={500}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      <LineaSinConexion />
      {declarar.isError ? <Aviso tipo="error">{textoErrorDevolucion(declarar.error, S.fallo)}</Aviso> : null}
    </Dialogo>
  );
}

/** La situación de hoy de cada bulto; lo que el acta congeló no cambia. */
function Bultos({
  loteId,
  refTitulo,
  alDeclarar,
}: {
  loteId: string;
  refTitulo: Ref<HTMLHeadingElement>;
  alDeclarar: (bulto: Bulto) => void;
}) {
  const [posicion, setPosicion] = useState(0);
  const consulta = useBultosLote(loteId, posicion);
  const acciones = useColumnaSiniestro(consulta.data?.items ?? [], alDeclarar);
  const columnas: ColumnaTabla<Bulto>[] = [
    columnaGuia,
    { clave: "referencia", titulo: T.columnas.referencia, celda: (b) => b.referencia ?? "—" },
    columnaBulto,
    columnaMotivo,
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
    ...acciones,
  ];
  return (
    <Seccion titulo={T.bultosDelLote} refTitulo={refTitulo}>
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
