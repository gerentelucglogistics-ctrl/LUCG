import { Aviso, Boton, EstadoLista, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { EstadoConsulta } from "../lib/componentes";
import { useUsuariosCuenta, type AccionEstado } from "../lib/consultas";
import { textoRol } from "../lib/etiquetas";
import { SIN_ACCIONES } from "../lib/textos";
import { useEnLinea } from "../lib/useEnLinea";
import DialogoEstadoUsuario from "./DialogoEstadoUsuario";
import DialogoInvitar from "./DialogoInvitar";

const TEXTO_ESTADO = { ACTIVO: "Activo", INACTIVO: "Inactivo" } as const;

type Usuario = NonNullable<ReturnType<typeof useUsuariosCuenta>["data"]>[number];

/**
 * Pestaña «Usuarios» de la ficha de cuenta (D-14, D-22): LUCG invita al primer administrador y al equipo, y da de baja
 * o reactiva con motivo. Nunca muestra correos. Con la cuenta inactiva no se invita (sus usuarios no tienen acceso).
 */
export default function UsuariosCuenta({ cuentaId, cuentaActiva }: { cuentaId: string; cuentaActiva: boolean }) {
  const enLinea = useEnLinea();
  const consulta = useUsuariosCuenta(cuentaId);
  const [invitando, setInvitando] = useState(false);
  const [cambio, setCambio] = useState<{ usuario: Usuario; accion: AccionEstado } | null>(null);
  const [exito, setExito] = useState<string | null>(null);

  const terminar = (texto: string) => {
    setExito(texto);
    setInvitando(false);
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
        );
      },
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h2 className="text-lg font-bold text-navy-900">Usuarios de la cuenta</h2>
        <Boton
          disabled={!enLinea || !cuentaActiva}
          onClick={() => {
            setExito(null);
            setInvitando(true);
          }}
        >
          Invitar usuario
        </Boton>
      </div>
      {!cuentaActiva ? <Aviso tipo="alerta">La cuenta está inactiva: sus usuarios no tienen acceso.</Aviso> : null}
      {!enLinea ? <p className="text-sm text-ink">{SIN_ACCIONES}</p> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      <EstadoConsulta consulta={consulta} queCargar="los usuarios de la cuenta">
        {(d) =>
          d.length === 0 ? (
            <EstadoLista
              estado="vacio"
              titulo="Sin usuarios"
              instruccion="Esta cuenta aún no tiene usuarios. Invita a su administrador con “Invitar usuario”."
            />
          ) : (
            <Tabla etiqueta="Usuarios de la cuenta" columnas={columnas} filas={d} claveFila={(u) => u.id} />
          )
        }
      </EstadoConsulta>
      {invitando ? <DialogoInvitar ambito="cuenta" cuentaId={cuentaId} alCerrar={() => setInvitando(false)} alInvitar={terminar} /> : null}
      {cambio ? (
        <DialogoEstadoUsuario
          usuario={cambio.usuario}
          accion={cambio.accion}
          cuentaId={cuentaId}
          alCerrar={() => setCambio(null)}
          alGuardado={terminar}
        />
      ) : null}
    </div>
  );
}
