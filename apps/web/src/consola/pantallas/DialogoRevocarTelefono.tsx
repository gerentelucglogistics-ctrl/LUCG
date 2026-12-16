import { Aviso, AreaTexto, Dialogo } from "@lucg/ui";
import { useState } from "react";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useRevocarTelefono } from "../lib/consultas";
import { MIN_MOTIVO } from "../lib/etiquetas";
import { TEXTOS_TELEFONO, textoErrorRutas } from "../lib/textosRutas";

/**
 * Revocar el teléfono activo de un repartidor con motivo obligatorio (3.2, D-02). Es una tarea operativa (cambio o
 * pérdida del equipo), con textos neutros (PR-11). La `Idempotency-Key` es fija por apertura: un doble clic no revoca dos veces.
 */
export default function DialogoRevocarTelefono({
  repartidor,
  alCerrar,
  alRevocado,
}: {
  repartidor: { id: string; nombre: string };
  alCerrar: () => void;
  alRevocado: () => void;
}) {
  const [clave] = useState(() => crypto.randomUUID());
  const revocar = useRevocarTelefono(clave);
  const [motivo, setMotivo] = useState("");
  const motivoLimpio = motivo.trim();

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo={TEXTOS_TELEFONO.tituloDialogo}
      descripcion={TEXTOS_TELEFONO.descripcionDialogo}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() =>
            revocar.mutate({ repartidorId: repartidor.id, motivo: motivoLimpio }, { onSuccess: alRevocado })
          }
          habilitado={motivoLimpio.length >= MIN_MOTIVO}
          ocupado={revocar.isPending}
          textoGuardar={TEXTOS_TELEFONO.confirmar}
        />
      }
    >
      <p className="text-base text-ink">{repartidor.nombre}</p>
      <AreaTexto
        etiqueta={TEXTOS_TELEFONO.etiquetaMotivo}
        ayuda={`Escribe al menos ${MIN_MOTIVO} caracteres. ${TEXTOS_TELEFONO.ayudaMotivo}`}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      <LineaSinConexion />
      {revocar.isError ? (
        <Aviso tipo="error">{textoErrorRutas(revocar.error, TEXTOS_TELEFONO.falloRevocar)}</Aviso>
      ) : null}
    </Dialogo>
  );
}
