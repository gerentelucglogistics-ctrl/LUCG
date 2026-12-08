import { Aviso, AreaTexto, Dialogo } from "@lucg/ui";
import { useState } from "react";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useCambiarEstadoUsuario, type AccionEstado } from "../lib/consultas";
import { MIN_MOTIVO } from "../lib/etiquetas";
import { textoFalloUsuario } from "../lib/textos";

const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";

/** Desactivar o reactivar a un usuario con motivo obligatorio (D-15). Nunca se borra. `cuentaId` usa la ruta de la cuenta. */
export default function DialogoEstadoUsuario({
  usuario,
  accion,
  cuentaId,
  alCerrar,
  alGuardado,
}: {
  usuario: { id: string; nombre: string };
  accion: AccionEstado;
  cuentaId?: string;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  const [clave] = useState(() => crypto.randomUUID());
  const cambiar = useCambiarEstadoUsuario(clave);
  const [motivo, setMotivo] = useState("");
  const motivoLimpio = motivo.trim();
  const desactivar = accion === "desactivar";

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo={desactivar ? "Desactivar usuario" : "Reactivar usuario"}
      descripcion={
        desactivar
          ? "La persona perderá el acceso en su próxima acción."
          : "La persona recuperará el acceso con su clave actual. Si no la recuerda, invítala de nuevo con su correo: recibirá un enlace para fijar una nueva."
      }
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() =>
            cambiar.mutate(
              { id: usuario.id, accion, motivo: motivoLimpio, cuentaId },
              { onSuccess: () => alGuardado(desactivar ? "Usuario desactivado." : "Usuario reactivado.") },
            )
          }
          habilitado={motivoLimpio.length >= MIN_MOTIVO}
          ocupado={cambiar.isPending}
          textoGuardar={desactivar ? "Desactivar" : "Reactivar"}
        />
      }
    >
      <p className="text-base text-ink">{usuario.nombre}</p>
      <AreaTexto
        etiqueta="Motivo"
        ayuda={`Escribe al menos ${MIN_MOTIVO} caracteres. Queda en la auditoría.`}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      <LineaSinConexion />
      {cambiar.isError ? <Aviso tipo="error">{textoFalloUsuario(cambiar.error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}
