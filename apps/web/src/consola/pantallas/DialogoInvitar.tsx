import { Aviso, Campo, Casilla, Dialogo, Selector } from "@lucg/ui";
import { useState } from "react";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useInvitarUsuario, useInvitarUsuarioCuenta, useYo } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { textoRol } from "../lib/etiquetas";
import { textoFalloUsuario } from "../lib/textos";
import { useFichaRepartidor } from "../lib/useFichaRepartidor";

const FALLO_INVITAR = "No pudimos invitar a la persona. Revisa la conexión e inténtalo de nuevo.";
const ROLES_INTERNOS = ["superadministrador", "coordinador", "bodega", "repartidor"];
const ROLES_SUPERIORES = ["superadministrador", "coordinador"];
const ROLES_CUENTA = ["administrador", "operador", "consulta"];
const PERMISO_SUPERIOR = "usuarios.invitar_superior";

type Props = {
  ambito: "lucg" | "cuenta";
  cuentaId?: string;
  alCerrar: () => void;
  alInvitar: (texto: string) => void;
};

/**
 * Invitación de un usuario (D-13), de LUCG o de una cuenta. Los roles que se ofrecen son comodidad (D-16):
 * la API decide quién puede dar cuáles. El correo vive solo en este diálogo y se descarta al cerrarlo (T-2.1-69).
 */
export default function DialogoInvitar({ ambito, cuentaId = "", alCerrar, alInvitar }: Props) {
  // Una clave por apertura; solo se rota tras CORREO_NO_ENVIADO, porque repetir la clave devolvería la respuesta guardada (T-2.1-71).
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const interno = useInvitarUsuario(clave);
  const deCuenta = useInvitarUsuarioCuenta(cuentaId, clave);
  const yo = useYo();
  const [nombre, setNombre] = useState("");
  const [correo, setCorreo] = useState("");
  const [roles, setRoles] = useState<string[]>([]);
  const [fallo, setFallo] = useState<unknown>(null);
  const [ocupado, setOcupado] = useState(false);

  const puedeSuperior = yo.data?.permisos.includes(PERMISO_SUPERIOR) ?? false;
  const ofrecidos =
    ambito === "cuenta" ? ROLES_CUENTA : ROLES_INTERNOS.filter((r) => puedeSuperior || !ROLES_SUPERIORES.includes(r));
  const esRepartidor = ambito === "lucg" && roles.includes("repartidor");
  const { ficha, setFicha, opciones, resolver } = useFichaRepartidor(nombre, esRepartidor);
  const campos = fallo instanceof ErrorApi ? fallo.campos : {};
  const valido = nombre.trim() !== "" && correo.trim() !== "" && roles.length > 0 && (!esRepartidor || ficha !== "");

  function alternar(rol: string, marcada: boolean) {
    setRoles((actuales) => (marcada ? [...actuales, rol] : actuales.filter((r) => r !== rol)));
  }

  async function invitar() {
    setFallo(null);
    setOcupado(true);
    try {
      const base = { nombre: nombre.trim(), correo: correo.trim(), roles };
      if (ambito === "cuenta") {
        await deCuenta.mutateAsync(base);
      } else {
        // Si la invitación falla después de crear la ficha, el reintento la reutiliza.
        const repartidorId = esRepartidor ? await resolver() : undefined;
        await interno.mutateAsync({ ...base, repartidor_id: repartidorId });
      }
      alInvitar("Invitación enviada. La persona fija su clave desde el correo.");
    } catch (e) {
      if (e instanceof ErrorApi && e.message === "CORREO_NO_ENVIADO") setClave(crypto.randomUUID());
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo="Invitar usuario"
      descripcion="La persona recibe un correo para fijar su clave. El correo no se vuelve a mostrar."
      pie={<PieFormulario alCerrar={alCerrar} alGuardar={() => void invitar()} habilitado={valido} ocupado={ocupado} textoGuardar="Invitar" />}
    >
      <Campo etiqueta="Nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} required error={campos.nombre} />
      <Campo
        etiqueta="Correo"
        type="email"
        autoComplete="off"
        value={correo}
        onChange={(e) => setCorreo(e.target.value)}
        required
        error={campos.correo}
      />
      <fieldset className="flex flex-col gap-1 rounded-control border border-line p-3">
        <legend className="px-1 text-sm font-bold text-ink">Roles</legend>
        {ofrecidos.map((r) => (
          <Casilla key={r} etiqueta={textoRol(r)} marcada={roles.includes(r)} alCambiar={(m) => alternar(r, m)} />
        ))}
        {campos.roles ? <p className="text-sm text-estado-error">{campos.roles}</p> : null}
      </fieldset>
      {esRepartidor ? (
        <Selector
          etiqueta="Ficha de repartidor"
          ayuda="Elige una ficha sin usuario o crea una nueva con el nombre de la persona."
          valor={ficha}
          alCambiar={setFicha}
          opciones={opciones}
          error={campos.repartidor_id}
        />
      ) : null}
      <LineaSinConexion />
      {fallo ? <Aviso tipo="error">{textoFalloUsuario(fallo, FALLO_INVITAR)}</Aviso> : null}
    </Dialogo>
  );
}
