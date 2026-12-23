import { AreaTexto, Aviso, Boton, Dialogo } from "@lucg/ui";
import { useState } from "react";
import { useIntencion } from "../lib/clave";
import { useConflicto, useResolverConflicto, type AccionConflicto } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { TEXTOS_CONFLICTOS as T, textoErrorConflictos, textosAvisosBultos } from "../lib/textosConflictos";
import { useEnLinea } from "../lib/useEnLinea";

// Aplicar o descartar un conflicto con motivo (D-05). Los diálogos solo recogen el motivo y muestran lo que responde la
// API: si la acción procede, los avisos por bulto y el aviso de recaudo los decide ella (regla 5). Cada apertura monta el
// contenido de nuevo; la `Idempotency-Key` sale del cuerpo (`useIntencion`): fija al reintentar el mismo motivo y nueva
// si el coordinador lo cambia (regla 4, T-3.5-39).

export type ConflictoDialogo = { id: string; guia: string };

export type PropsDialogoConflicto = {
  conflicto: ConflictoDialogo;
  abierto: boolean;
  alCerrar: () => void;
  /** Con los textos del éxito para la pantalla: el resultado, los bultos que no cambiaron y el aviso de recaudo. */
  alResolver: (mensajes: string[]) => void;
};

function ContenidoResolucion({
  conflicto,
  alCerrar,
  alResolver,
  accion,
  descripcion,
}: PropsDialogoConflicto & { accion: AccionConflicto; descripcion: string }) {
  const intencion = useIntencion();
  const resolver = useResolverConflicto();
  // El detalle da los avisos que se muestran antes de aplicar y el código mostrado de cada bulto.
  const ficha = useConflicto(conflicto.id).data;
  const enLinea = useEnLinea();
  const [motivo, setMotivo] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [falta, setFalta] = useState<string | null>(null);

  async function guardar() {
    const texto = motivo.trim();
    // Campo vacío: formato, no regla de negocio; la API también lo rechaza.
    if (texto === "") {
      setFalta(T.dialogos.motivoFalta);
      return;
    }
    setFalta(null);
    setOcupado(true);
    setFallo(null);
    try {
      const datos = { conflicto_id: conflicto.id, accion, motivo: texto };
      const r = await resolver.mutateAsync({ ...datos, clave: intencion(datos).clave });
      alResolver([
        T.exito[accion](conflicto.guia),
        ...textosAvisosBultos(r.avisos, ficha?.bultos),
        ...(r.aviso_recaudo ? [r.aviso_recaudo] : []),
      ]);
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  const api = fallo instanceof ErrorApi ? fallo : undefined;
  const errorMotivo = falta ?? api?.campos.motivo;
  const errorGeneral = fallo !== null && !errorMotivo ? textoErrorConflictos(fallo) : null;
  const avisos = accion === "APLICAR" && ficha ? textosAvisosBultos(ficha.avisos, ficha.bultos) : [];

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo={T.acciones[accion]}
      descripcion={descripcion}
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={ocupado} disabled={!enLinea || ocupado} onClick={() => void guardar()}>
            {T.acciones[accion]}
          </Boton>
        </>
      }
    >
      <AreaTexto
        etiqueta={T.dialogos.motivo}
        ayuda={T.dialogos.motivoAyuda}
        maxLength={500}
        value={motivo}
        error={errorMotivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      {avisos.map((a) => (
        <Aviso key={a} tipo="alerta">
          {a}
        </Aviso>
      ))}
      {enLinea ? null : <Aviso tipo="alerta">{T.sinRed}</Aviso>}
      {errorGeneral ? <Aviso tipo="error">{errorGeneral}</Aviso> : null}
    </Dialogo>
  );
}

export function DialogoAplicar(props: PropsDialogoConflicto) {
  return props.abierto ? (
    <ContenidoResolucion {...props} accion="APLICAR" descripcion={T.dialogos.aplicarDescripcion(props.conflicto.guia)} />
  ) : null;
}

export function DialogoDescartar(props: PropsDialogoConflicto) {
  return props.abierto ? (
    <ContenidoResolucion {...props} accion="DESCARTAR" descripcion={T.dialogos.descartarDescripcion(props.conflicto.guia)} />
  ) : null;
}
