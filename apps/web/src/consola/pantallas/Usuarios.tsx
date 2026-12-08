import { Aviso, Boton, Casilla, Dialogo, EstadoLista, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { EstadoConsulta, LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useCambiarRoles, useUsuariosInternos, useYo, type AccionEstado, type EstadoUsuario } from "../lib/consultas";
import { textoRol } from "../lib/etiquetas";
import { SIN_ACCIONES, TODOS, textoFalloUsuario } from "../lib/textos";
import { useEnLinea } from "../lib/useEnLinea";
import { useFichaRepartidor } from "../lib/useFichaRepartidor";
import { useParamsUrl } from "../lib/useParamsUrl";
import DialogoEstadoUsuario from "./DialogoEstadoUsuario";
import DialogoInvitar from "./DialogoInvitar";

const ROLES = ["superadministrador", "coordinador", "bodega", "repartidor"];
const ROLES_SUPERIORES = ["superadministrador", "coordinador"];
const ESTADOS: EstadoUsuario[] = ["ACTIVO", "INACTIVO"];
const TEXTO_ESTADO: Record<EstadoUsuario, string> = { ACTIVO: "Activo", INACTIVO: "Inactivo" };
const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";

type Usuario = NonNullable<ReturnType<typeof useUsuariosInternos>["data"]>[number];

/** Roles de un usuario interno (D-03: varios a la vez). La API decide quién puede dar cuáles; aquí solo se oculta lo que no aplica. */
function DialogoRoles({
  usuario,
  alCerrar,
  alGuardado,
}: {
  usuario: Usuario;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  const [clave] = useState(() => crypto.randomUUID());
  const cambiar = useCambiarRoles(clave);
  const yo = useYo();
  const puedeSuperior = yo.data?.permisos.includes("usuarios.invitar_superior") ?? false;
  const [roles, setRoles] = useState<string[]>(usuario.roles);
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const necesitaFicha = roles.includes("repartidor") && usuario.repartidor_id === null;
  const { ficha, setFicha, opciones, resolver } = useFichaRepartidor(usuario.nombre, necesitaFicha);

  async function guardar() {
    setFallo(null);
    setOcupado(true);
    try {
      const repartidorId = necesitaFicha ? await resolver() : undefined;
      await cambiar.mutateAsync({ id: usuario.id, cambios: { roles, repartidor_id: repartidorId } });
      alGuardado("Roles actualizados.");
    } catch (e) {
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
      titulo="Roles del usuario"
      descripcion="Sus permisos son la suma de todos sus roles."
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={() => void guardar()}
          habilitado={roles.length > 0 && (!necesitaFicha || ficha !== "")}
          ocupado={ocupado}
          textoGuardar="Guardar roles"
        />
      }
    >
      <p className="text-base text-ink">{usuario.nombre}</p>
      <fieldset className="flex flex-col gap-1 rounded-control border border-line p-3">
        <legend className="px-1 text-sm font-bold text-ink">Roles</legend>
        {ROLES.map((r) => (
          <Casilla
            key={r}
            etiqueta={textoRol(r)}
            marcada={roles.includes(r)}
            disabled={!puedeSuperior && ROLES_SUPERIORES.includes(r)}
            alCambiar={(m) => setRoles((act) => (m ? [...act, r] : act.filter((x) => x !== r)))}
          />
        ))}
      </fieldset>
      {necesitaFicha ? (
        <Selector
          etiqueta="Ficha de repartidor"
          ayuda="Elige una ficha sin usuario o crea una nueva con el nombre de la persona."
          valor={ficha}
          alCambiar={setFicha}
          opciones={opciones}
        />
      ) : null}
      <LineaSinConexion />
      {fallo ? <Aviso tipo="error">{textoFalloUsuario(fallo, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

/** Usuarios internos de LUCG (R03): nunca muestran correos. Se desactiva y reactiva con motivo; nunca se borra (D-15). */
export default function Usuarios() {
  const enLinea = useEnLinea();
  const { params, poner } = useParamsUrl();
  const rol = ROLES.find((r) => r === params.get("rol"));
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useUsuariosInternos({ rol, estado });
  const [invitando, setInvitando] = useState(false);
  const [rolesDe, setRolesDe] = useState<Usuario | null>(null);
  const [cambio, setCambio] = useState<{ usuario: Usuario; accion: AccionEstado } | null>(null);
  const [exito, setExito] = useState<string | null>(null);

  const terminar = (texto: string) => {
    setExito(texto);
    setInvitando(false);
    setRolesDe(null);
    setCambio(null);
  };

  const columnas: ColumnaTabla<Usuario>[] = [
    { clave: "nombre", titulo: "Nombre", celda: (u) => u.nombre },
    { clave: "roles", titulo: "Roles", celda: (u) => u.roles.map(textoRol).join(", ") },
    { clave: "estado", titulo: "Estado", celda: (u) => TEXTO_ESTADO[u.estado] },
    {
      clave: "acciones",
      titulo: "Acciones",
      celda: (u) => {
        const accion: AccionEstado = u.estado === "ACTIVO" ? "desactivar" : "reactivar";
        return (
          <div className="flex flex-wrap gap-2">
            <Boton
              variante="secundario"
              disabled={!enLinea}
              aria-label={"Roles de " + u.nombre}
              onClick={() => {
                setExito(null);
                setRolesDe(u);
              }}
            >
              Roles
            </Boton>
            <Boton
              variante="secundario"
              disabled={!enLinea}
              aria-label={(accion === "desactivar" ? "Desactivar " : "Reactivar ") + u.nombre}
              onClick={() => {
                setExito(null);
                setCambio({ usuario: u, accion });
              }}
            >
              {accion === "desactivar" ? "Desactivar" : "Reactivar"}
            </Boton>
          </div>
        );
      },
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Usuarios</h1>
        <Boton
          disabled={!enLinea}
          onClick={() => {
            setExito(null);
            setInvitando(true);
          }}
        >
          Invitar usuario
        </Boton>
      </div>
      <div className="grid gap-3 md:max-w-xl md:grid-cols-2">
        <Selector
          etiqueta="Rol"
          valor={rol ?? TODOS}
          alCambiar={(v) => poner({ rol: v === TODOS ? null : v })}
          opciones={[{ valor: TODOS, texto: "Todos los roles" }, ...ROLES.map((r) => ({ valor: r, texto: textoRol(r) }))]}
        />
        <Selector
          etiqueta="Estado"
          valor={estado ?? TODOS}
          alCambiar={(v) => poner({ estado: v === TODOS ? null : v })}
          opciones={[{ valor: TODOS, texto: "Todos los estados" }, ...ESTADOS.map((e) => ({ valor: e, texto: TEXTO_ESTADO[e] }))]}
        />
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_ACCIONES}</p> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <EstadoConsulta consulta={consulta} queCargar="los usuarios">
        {(d) =>
          d.length === 0 ? (
            <EstadoLista
              estado="vacio"
              titulo="No hay usuarios con esos filtros"
              instruccion="Cambia los filtros o invita a alguien con “Invitar usuario”."
            />
          ) : (
            <Tabla etiqueta="Usuarios" columnas={columnas} filas={d} claveFila={(u) => u.id} />
          )
        }
      </EstadoConsulta>
      {invitando ? <DialogoInvitar ambito="lucg" alCerrar={() => setInvitando(false)} alInvitar={terminar} /> : null}
      {rolesDe ? <DialogoRoles usuario={rolesDe} alCerrar={() => setRolesDe(null)} alGuardado={terminar} /> : null}
      {cambio ? (
        <DialogoEstadoUsuario usuario={cambio.usuario} accion={cambio.accion} alCerrar={() => setCambio(null)} alGuardado={terminar} />
      ) : null}
    </div>
  );
}
