import { AreaTexto, Aviso, Boton, Campo, Dialogo, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useMutation } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../../lib";
import { AvisoCerrado, EstadoConsulta, LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  useActa,
  useCuentasRelacion,
  useObjetarActa,
  useReenviarActa,
  useResolverActa,
  useUrlPdfActa,
  useYo,
} from "../lib/consultas";
import { datos, ErrorApi } from "../lib/errores";
import { fechaHora } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import { EstadoActaInsignia, TipoActa } from "./Actas";

// Solo presentación (regla 5): estado, plazo, huella y notificación los decide la API; aquí solo se muestran.

type Ficha = NonNullable<ReturnType<typeof useActa>["data"]>;
type Renglon = Ficha["renglones"][number];

const TEXTO_RENGLON: Record<Renglon["tipo"], string> = {
  RECIBIDO: "Recibido",
  FALTANTE: "Faltante",
  SOBRANTE: "Sobrante",
  DANADO: "Dañado",
};

const TEXTO_ORIGEN: Record<string, string> = {
  DESTINATARIO: "Destinatario",
  REMITENTE: "Remitente",
  EXTERNO: "Externo (aliado o tercero)",
  LUCG: "LUCG",
  OTRO: "Otro",
};

const FALLO_ACTA: Record<string, string> = {
  OBJECION_TARDIA: "La respuesta llegó después del plazo de 24 horas. Ya no se puede registrar la objeción.",
  OBJECION_FUTURA: "La fecha y hora de la respuesta no pueden ser posteriores a este momento.",
  TRANSICION_ACTA_INVALIDA: "El acta ya cambió de estado. Recarga la página para ver cómo quedó.",
  SIN_DESTINATARIOS: "La cuenta sigue sin correos de notificación. Agrégalos en la ficha de la cuenta y vuelve a reenviar.",
  NOTIFICACION_YA_ENVIADA: "La notificación ya se envió.",
  PDF_ACTA_NO_LISTO: "El PDF todavía se está generando. Inténtalo de nuevo en unos segundos.",
  FOTO_NO_ENCONTRADA: "No encontramos la foto.",
};

/** El código estable de la API (`title`) decide el texto; nunca se muestra el cuerpo del error. */
function textoFalloActa(e: unknown, porDefecto: string): string {
  if (e instanceof ErrorApi) {
    if (e.status === 403) return "Tu usuario no puede hacer esta acción.";
    const texto = FALLO_ACTA[e.message];
    if (texto) return texto;
  }
  return porDefecto;
}

/**
 * Hora local de Bogotá de un `<input type="datetime-local">` (`2026-12-09T14:30`) a ISO con zona. Colombia no tiene
 * horario de verano: el desfase es siempre -05:00. Un texto con otra forma da `null` y no se envía.
 */
function horaBogotaAIso(local: string): string | null {
  const m = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(:\d{2})?$/.exec(local);
  return m ? `${m[1]}${m[2] ?? ":00"}-05:00` : null;
}

/** Abre una URL firmada en una pestaña nueva sin darle acceso a la consola; no se guarda (T-2.3-68). */
function abrir(url: string) {
  window.open(url, "_blank", "noopener,noreferrer");
}

/** URL firmada (300 s) de una foto de la relación, pedida al hacer clic y sin caché, como el PDF del acta. */
function useUrlFoto(relacionId: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (fotoId: string) =>
      datos(
        await api.GET("/api/v1/relaciones/{relacion_id}/fotos/{sha256}/url", {
          params: { path: { relacion_id: relacionId, sha256: fotoId } },
        }),
      ),
  });
}

function Dato({ termino, children }: { termino: string; children: ReactNode }) {
  return (
    <div className="flex flex-col gap-1">
      <dt className="text-sm text-muted">{termino}</dt>
      <dd className="text-base font-bold text-ink">{children}</dd>
    </div>
  );
}

function Seccion({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3 rounded-tarjeta border border-line bg-white p-4 shadow-tarjeta">
      <h2 className="font-display text-xl font-bold text-navy-900">{titulo}</h2>
      {children}
    </section>
  );
}

/** Plazo y desenlace del acta tal como los dio la API (D-12). */
function Plazo({ acta }: { acta: Ficha }) {
  const objecion = acta.objecion_recibida_en ? (
    <p>
      La cuenta respondió el {fechaHora(acta.objecion_recibida_en)}: {acta.objecion_motivo}
    </p>
  ) : null;
  switch (acta.estado) {
    case "EMITIDA":
      return (
        <Aviso tipo="info">
          {acta.vence_en
            ? `Se acepta sola el ${fechaHora(acta.vence_en)} si la cuenta no responde.`
            : "El plazo de 24 horas para responder empieza cuando salga el correo a la cuenta."}
        </Aviso>
      );
    case "ACEPTADA_TACITA":
      return (
        <Aviso tipo="ok">
          {acta.aceptada_en ? `Aceptada tácitamente el ${fechaHora(acta.aceptada_en)}.` : "Aceptada tácitamente."}
        </Aviso>
      );
    case "OBJETADA":
      return (
        <Aviso tipo="alerta">
          <p className="font-bold">Objetada: falta registrar la resolución.</p>
          {objecion}
        </Aviso>
      );
    case "RESUELTA":
      return (
        <Aviso tipo="ok">
          {objecion}
          <p>
            Resuelta{acta.resuelta_en ? ` el ${fechaHora(acta.resuelta_en)}` : ""}: {acta.resolucion}
          </p>
        </Aviso>
      );
  }
}

/** Estado del correo a la cuenta (D-13) y reenvío cuando falló. */
function Notificacion({ acta, puedeGestionar }: { acta: Ficha; puedeGestionar: boolean }) {
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const reenviar = useReenviarActa(acta.id);
  // Misma clave al reintentar el mismo reenvío; uno nuevo tras un éxito usa otra (regla 4).
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const n = acta.notificacion;

  if (!n) return <p className="text-base text-ink">Aún no hay notificación registrada para esta acta.</p>;
  if (n.estado === "PENDIENTE") return <p className="text-base text-ink">El correo a la cuenta está pendiente de envío.</p>;
  if (n.estado === "ENVIADA") {
    return (
      <p className="text-base text-ink">
        Correo enviado a la cuenta{n.enviada_en ? ` el ${fechaHora(n.enviada_en)}` : ""}.
      </p>
    );
  }

  const sinCorreos = n.codigo_error === "SIN_DESTINATARIOS";
  return (
    <div className="flex flex-col gap-3">
      <Aviso
        tipo="error"
        accion={
          puedeGestionar ? (
            <Boton
              variante="secundario"
              ocupado={reenviar.isPending}
              disabled={!enLinea || reenviar.isPending}
              onClick={() => reenviar.mutate({ clave }, { onSuccess: () => setClave(crypto.randomUUID()) })}
            >
              Reenviar
            </Boton>
          ) : undefined
        }
      >
        <p className="font-bold">No se pudo enviar el correo.</p>
        {sinCorreos ? (
          <p>
            La cuenta no tiene correos de notificación.{" "}
            <Link to={`/consola/cuentas/${acta.cuenta_id}${conCuenta}`} className={ENLACE}>
              Agregar correos en la ficha de la cuenta
            </Link>
          </p>
        ) : (
          <p>El servicio de correo no respondió después de varios intentos.</p>
        )}
      </Aviso>
      {reenviar.isSuccess ? <Aviso tipo="ok">Reenvío en curso. El estado se actualiza al salir el correo.</Aviso> : null}
      {reenviar.isError ? (
        <Aviso tipo="error">{textoFalloActa(reenviar.error, "No pudimos reenviar. Revisa la conexión e inténtalo de nuevo.")}</Aviso>
      ) : null}
    </div>
  );
}

const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";

/** Objeción que la cuenta mandó por correo: el coordinador registra cuándo llegó (hora de Bogotá) y el motivo. */
function DialogoObjecion({ actaId, alCerrar, alGuardado }: { actaId: string; alCerrar: () => void; alGuardado: () => void }) {
  // Una clave por diálogo: un doble clic o un reintento no duplica la objeción (regla 4).
  const [clave] = useState(() => crypto.randomUUID());
  const objetar = useObjetarActa(actaId);
  const [hora, setHora] = useState("");
  const [motivo, setMotivo] = useState("");
  const recibidaEn = horaBogotaAIso(hora);
  const motivoLimpio = motivo.trim();

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo="Registrar objeción"
      descripcion="Copia la fecha y hora en que llegó la respuesta de la cuenta y lo que objeta."
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() =>
            recibidaEn && objetar.mutate({ recibida_en: recibidaEn, motivo: motivoLimpio, clave }, { onSuccess: alGuardado })
          }
          habilitado={recibidaEn !== null && motivoLimpio.length > 0}
          ocupado={objetar.isPending}
          textoGuardar="Registrar objeción"
        />
      }
    >
      <Campo
        etiqueta="Llegó la respuesta (hora de Bogotá)"
        type="datetime-local"
        value={hora}
        onChange={(e) => setHora(e.target.value)}
      />
      <AreaTexto etiqueta="Motivo" maxLength={1000} value={motivo} onChange={(e) => setMotivo(e.target.value)} />
      <LineaSinConexion />
      {objetar.isError ? <Aviso tipo="error">{textoFalloActa(objetar.error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

function DialogoResolucion({ actaId, alCerrar, alGuardado }: { actaId: string; alCerrar: () => void; alGuardado: () => void }) {
  const [clave] = useState(() => crypto.randomUUID());
  const resolver = useResolverActa(actaId);
  const [resolucion, setResolucion] = useState("");
  const limpia = resolucion.trim();

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo="Resolver objeción"
      descripcion="Escribe cómo se resolvió la objeción con la cuenta. Queda en el acta y en la auditoría."
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() => resolver.mutate({ resolucion: limpia, clave }, { onSuccess: alGuardado })}
          habilitado={limpia.length > 0}
          ocupado={resolver.isPending}
          textoGuardar="Resolver"
        />
      }
    >
      <AreaTexto etiqueta="Resolución" maxLength={1000} value={resolucion} onChange={(e) => setResolucion(e.target.value)} />
      <LineaSinConexion />
      {resolver.isError ? <Aviso tipo="error">{textoFalloActa(resolver.error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

function Renglones({ acta }: { acta: Ficha }) {
  const foto = useUrlFoto(acta.relacion_id);
  const enLinea = useEnLinea();
  const columnas: ColumnaTabla<Renglon>[] = [
    { clave: "tipo", titulo: "Resultado", celda: (r) => TEXTO_RENGLON[r.tipo] },
    { clave: "referencia", titulo: "Referencia", celda: (r) => r.referencia ?? "—" },
    { clave: "bulto", titulo: "Bulto", celda: (r) => r.codigo_bulto ?? "—" },
    { clave: "causa", titulo: "Causa", celda: (r) => r.causa ?? "—" },
    { clave: "origen", titulo: "Origen", celda: (r) => (r.origen ? (TEXTO_ORIGEN[r.origen] ?? r.origen) : "—") },
    { clave: "observacion", titulo: "Observación", celda: (r) => r.observacion ?? "—" },
    {
      clave: "foto",
      titulo: "Foto",
      celda: (r) =>
        r.foto_id ? (
          <Boton
            variante="secundario"
            disabled={!enLinea || foto.isPending}
            aria-label={`Ver foto del bulto ${r.codigo_bulto ?? ""}`.trim()}
            onClick={() => foto.mutate(r.foto_id!, { onSuccess: (d) => abrir(d.url) })}
          >
            Ver foto
          </Boton>
        ) : (
          "—"
        ),
    },
  ];
  return (
    <div className="flex flex-col gap-3">
      {foto.isError ? <Aviso tipo="error">{textoFalloActa(foto.error, "No pudimos abrir la foto. Inténtalo de nuevo.")}</Aviso> : null}
      {acta.renglones.length === 0 ? (
        <p className="text-base text-ink">El acta no tiene renglones.</p>
      ) : (
        <Tabla
          etiqueta="Renglones del acta"
          columnas={columnas}
          filas={acta.renglones}
          claveFila={(r) => `${r.tipo}-${r.referencia ?? ""}-${r.codigo_bulto ?? ""}`}
        />
      )}
    </div>
  );
}

type DialogoAbierto = "objecion" | "resolucion" | null;

function FichaActa({ acta }: { acta: Ficha }) {
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const puedeGestionar = useYo().data?.permisos.includes("actas.gestionar") ?? false;
  const cuenta = useCuentasRelacion().data?.find((c) => c.id === acta.cuenta_id);
  const pdf = useUrlPdfActa(acta.id);
  const [dialogo, setDialogo] = useState<DialogoAbierto>(null);
  const [hecho, setHecho] = useState<string | null>(null);
  const t = acta.totales;

  const guardado = (texto: string) => () => {
    setDialogo(null);
    setHecho(texto);
  };

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">Acta de recepción N.º {acta.numero}</h1>
          <div className="flex flex-wrap items-center gap-3 text-sm text-ink">
            <EstadoActaInsignia estado={acta.estado} />
            <span>
              Acta <TipoActa tipo={acta.tipo} />
            </span>
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          <Boton
            variante="secundario"
            ocupado={pdf.isPending}
            disabled={!acta.pdf_listo || !enLinea || pdf.isPending}
            onClick={() => pdf.mutate(undefined, { onSuccess: (d) => abrir(d.url) })}
          >
            Ver PDF
          </Boton>
          {puedeGestionar && acta.estado === "EMITIDA" ? (
            <Boton variante="secundario" disabled={!enLinea} onClick={() => setDialogo("objecion")}>
              Registrar objeción
            </Boton>
          ) : null}
          {puedeGestionar && acta.estado === "OBJETADA" ? (
            <Boton disabled={!enLinea} onClick={() => setDialogo("resolucion")}>
              Resolver
            </Boton>
          ) : null}
        </div>
      </div>
      {acta.pdf_listo ? null : <p className="text-sm text-ink">El PDF se está generando. Se habilita en unos segundos.</p>}
      {pdf.isError ? <Aviso tipo="error">{textoFalloActa(pdf.error, "No pudimos abrir el PDF. Inténtalo de nuevo.")}</Aviso> : null}
      {hecho ? <Aviso tipo="ok">{hecho}</Aviso> : null}
      <LineaSinConexion />

      <Plazo acta={acta} />

      <Seccion titulo="Datos del acta">
        <dl className="grid gap-4 sm:grid-cols-3">
          <Dato termino="Cuenta">{cuenta?.nombre ?? "—"}</Dato>
          <Dato termino="Relación de llegada">
            <Link to={`/consola/relaciones/${acta.relacion_id}${conCuenta}`} className={ENLACE}>
              Ver la relación
            </Link>
          </Dato>
          <Dato termino="Cerrada en">{fechaHora(acta.cerrada_en)}</Dato>
        </dl>
        <AvisoCerrado huella={acta.huella}>Huella verificada por la API: el acta no cambió desde que se emitió.</AvisoCerrado>
      </Seccion>

      <Seccion titulo="Totales">
        <dl className="grid grid-cols-2 gap-4 sm:grid-cols-5">
          <Dato termino="Esperados">{t.esperados}</Dato>
          <Dato termino="Recibidos">{t.recibidos}</Dato>
          <Dato termino="Faltantes">{t.faltantes}</Dato>
          <Dato termino="Sobrantes">{t.sobrantes}</Dato>
          <Dato termino="Dañados">{t.danados}</Dato>
        </dl>
      </Seccion>

      <Seccion titulo="Notificación a la cuenta">
        <Notificacion acta={acta} puedeGestionar={puedeGestionar} />
      </Seccion>

      <Seccion titulo="Renglones">
        <Renglones acta={acta} />
      </Seccion>

      {dialogo === "objecion" ? (
        <DialogoObjecion actaId={acta.id} alCerrar={() => setDialogo(null)} alGuardado={guardado("Objeción registrada.")} />
      ) : null}
      {dialogo === "resolucion" ? (
        <DialogoResolucion actaId={acta.id} alCerrar={() => setDialogo(null)} alGuardado={guardado("Objeción resuelta.")} />
      ) : null}
    </div>
  );
}

/** Ficha del acta de recepción (D-11..D-13): renglones, huella, PDF, fotos, notificación, objeción y resolución. */
export function DetalleActa() {
  const { id } = useParams();
  const { conCuenta } = useParamsUrl();
  const consulta = useActa(id);
  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/actas${conCuenta}`} className={ENLACE}>
        Volver a las actas
      </Link>
      <EstadoConsulta consulta={consulta} queCargar="el acta" forma="tarjetas">
        {(acta) => <FichaActa acta={acta} />}
      </EstadoConsulta>
    </div>
  );
}
