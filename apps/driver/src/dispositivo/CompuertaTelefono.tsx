// Compuerta del teléfono (D-01..D-03, ADR-030): después del ingreso decide entre registrar el teléfono, la pantalla de
// teléfono desactivado o la app. El estado lo da la API (GET /dispositivos/mio) y se guarda en `meta` para trabajar sin
// red: con un estado ACTIVO guardado, o sin red con una ruta guardada, la app sigue (sin PIN ni ingreso diario).
import { Aviso, AvisoSinConexion, Boton, Esqueleto } from "@lucg/ui";
import { useEffect, useState, type ReactNode } from "react";
import { useContadoresCola, useEnLinea } from "../cola/contadores";
import { asegurarUsuario, leerRutaActual } from "../cola/ruta";
import { iniciarDisparadores } from "../cola/sync";
import { consultarTelefono, useTelefono, type EstadoTelefono } from "../cola/telefono";
import { useSesion } from "../sesion/useSesion";
import { Registro } from "./Registro";
import { Revocado, SesionRevocada, SinAcceso } from "./Revocado";

/** Resultado de la primera consulta al montar: el estado que dio (o el guardado) y si hay una ruta en el teléfono. */
type Consulta = { estado: EstadoTelefono; hayRuta: boolean };

// Cuenta por subir y rechazados sin ver (CR-01): unos se suben y otros los ve su dueño al volver a ingresar.
const textoOtraPersona = (n: number) =>
  n === 1
    ? "Hay 1 recepción de otra persona guardada en este teléfono. Queda esperando a que esa persona vuelva a ingresar aquí."
    : `Hay ${n} recepciones de otra persona guardadas en este teléfono. Quedan esperando a que esa persona vuelva a ingresar aquí.`;

// WR-05: fotos y firmas de entregas de otra persona que aún no suben.
const textoFotosOtraPersona = (n: number) =>
  n === 1
    ? "Hay 1 foto de una entrega de otra persona sin subir. Sube cuando esa persona vuelva a ingresar aquí."
    : `Hay ${n} fotos de entregas de otra persona sin subir. Suben cuando esa persona vuelva a ingresar aquí.`;

/** `asegurarUsuario` falló: no se muestra nada del usuario anterior (WR-04). Un uuid de Supabase nunca vale esto. */
const FALLO = "fallo";

const PANTALLA ="flex min-h-dvh flex-col gap-4 bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))] text-ink";

const cargando = (
  <div role="status" aria-label="Cargando" className="flex flex-col gap-4 p-4">
    <Esqueleto className="h-14 w-full" />
    <Esqueleto className="h-24 w-full" />
  </div>
);

export function CompuertaTelefono({ children }: { children: ReactNode }) {
  const sesion = useSesion();
  const telefono = useTelefono();
  const enLinea = useEnLinea();
  const { deOtroUsuario, fotosDeOtroUsuario } = useContadoresCola();
  const [consulta, setConsulta] = useState<Consulta | null>(null);
  const [intento, setIntento] = useState(0);
  // Usuario para el que `asegurarUsuario` ya terminó bien, o "fallo" (WR-04).
  const [fijado, setFijado] = useState<string | null>(null);

  const cargandoSesion = sesion.estado === "cargando";
  // En `sin-red` no se conoce el usuario: se conserva el `meta.usuario_id` guardado (no se borra la ruta).
  const usuarioId = sesion.estado === "con-sesion" ? sesion.sesion.user.id : null;
  // Con otro usuario, nada se muestra ni se sincroniza hasta borrar lo del anterior (su ruta y el estado de su teléfono).
  const listo = !usuarioId || fijado === usuarioId;

  useEffect(() => {
    if (cargandoSesion) return;
    let activo = true;
    (async () => {
      if (usuarioId) {
        try {
          await asegurarUsuario(usuarioId);
        } catch {
          if (activo) setFijado(FALLO);
          return;
        }
        if (activo) setFijado(usuarioId);
      }
      const estado = await consultarTelefono().catch((): EstadoTelefono => "DESCONOCIDO");
      const hayRuta = Boolean(await leerRutaActual().catch(() => undefined));
      if (activo) setConsulta({ estado, hayRuta });
    })();
    return () => {
      activo = false;
    };
  }, [cargandoSesion, usuarioId, intento]);

  // useTelefono puede llegar un instante después de la consulta: mientras tanto vale lo que devolvió la consulta.
  const estado = telefono.estado !== "DESCONOCIDO" ? telefono.estado : (consulta?.estado ?? "DESCONOCIDO");
  // La cola sube con el teléfono activo o revocado (D-02); los disparadores consultan el teléfono en cada ciclo.
  const sincroniza = listo && consulta?.estado !== "SIN_ACCESO" && (estado === "ACTIVO" || estado === "REVOCADO");

  useEffect(() => {
    if (!sincroniza) return;
    return iniciarDisparadores();
  }, [sincroniza]);

  if (fijado === FALLO) {
    return (
      <Reintentar alReintentar={() => { setFijado(null); setIntento((n) => n + 1); }}>
        No pudimos preparar el teléfono para tu usuario. Toca «Reintentar».
      </Reintentar>
    );
  }
  if (!listo) return cargando;

  // El 403 de la consulta manda sobre lo guardado: con este usuario no hay app de reparto (3.1, WR-08).
  if (consulta?.estado === "SIN_ACCESO") return <SinAcceso />;
  if (estado === "SESION_REVOCADA") return <SesionRevocada />;
  if (estado === "REVOCADO") return <Revocado motivo={telefono.motivo_revocacion} />;

  if (estado === "ACTIVO" || (estado === "DESCONOCIDO" && consulta?.hayRuta)) {
    return (
      <>
        {deOtroUsuario > 0 || fotosDeOtroUsuario > 0 ? (
          <div className="flex flex-col gap-2 bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))]">
            {deOtroUsuario > 0 ? <Aviso tipo="info">{textoOtraPersona(deOtroUsuario)}</Aviso> : null}
            {fotosDeOtroUsuario > 0 ? <Aviso tipo="info">{textoFotosOtraPersona(fotosDeOtroUsuario)}</Aviso> : null}
          </div>
        ) : null}
        {children}
      </>
    );
  }

  if (!consulta) return cargando;

  if (!enLinea) {
    return (
      <main className={PANTALLA}>
        <AvisoSinConexion>Conéctate para registrar este teléfono</AvisoSinConexion>
      </main>
    );
  }

  // La autorización llega de `meta` junto con el estado: hasta leerla no se sabe si la casilla es obligatoria.
  if (estado === "NO_REGISTRADO") return telefono.estado === "NO_REGISTRADO" ? <Registro autorizacion={telefono.autorizacion} /> : cargando;

  // Con red pero sin respuesta de la API.
  return <Reintentar alReintentar={() => setIntento((n) => n + 1)}>No se pudo revisar este teléfono. Toca «Reintentar».</Reintentar>;
}

function Reintentar({ alReintentar, children }: { alReintentar: () => void; children: ReactNode }) {
  return (
    <main className={PANTALLA}>
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" tamano="pwa" onClick={alReintentar}>
            Reintentar
          </Boton>
        }
      >
        {children}
      </Aviso>
    </main>
  );
}
