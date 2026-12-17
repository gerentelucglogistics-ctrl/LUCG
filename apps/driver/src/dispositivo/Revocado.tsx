// Teléfono desactivado y sesión revocada (D-02, Guía de pantallas 5). La cola sigue subiendo con el teléfono revocado
// (la API acepta lo registrado antes de la revocación); los datos de la ruta se borran solo con la cola vacía (D-09).
import { Aviso, Boton } from "@lucg/ui";
import { useEffect, useState, type ReactNode } from "react";
import { useContadoresCola } from "../cola/contadores";
import { borrarDatosLocales } from "../cola/ruta";
import type { MotivoRevocacion } from "../cola/telefono";
import { NoSePudoSubir } from "../hoja/NoSePudoSubir";
import { supabase } from "../lib";

// eslint-disable-next-line react-refresh/only-export-components
export function textoDesactivado(motivo: MotivoRevocacion | null): string {
  if (motivo === "COORDINADOR") return "Este teléfono fue desactivado por el coordinador.";
  if (motivo === "REEMPLAZADO") return "Ingresaste en otro teléfono. Este quedó desactivado.";
  return "Este teléfono quedó desactivado.";
}

/** Cierra la sesión solo en este teléfono; la guardia lleva al ingreso. La cola no se toca. */
const salir = () => void supabase.auth.signOut({ scope: "local" });

function Pantalla({ titulo, children }: { titulo: string; children: ReactNode }) {
  return (
    <main className="flex min-h-dvh flex-col gap-4 bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))] text-ink">
      <h1 className="font-display text-2xl font-bold">{titulo}</h1>
      {children}
    </main>
  );
}

const botonIngresar = (
  <Boton tamano="pwa-principal" onClick={salir}>
    Ingresar de nuevo
  </Boton>
);

type Limpieza = "esperando" | "hecha" | "bloqueada";

/**
 * Primero sube la cola; después el repartidor ve lo que no se pudo subir (los ítems posteriores a la revocación vuelven
 * TELEFONO_DESACTIVADO) y lo marca visto con «Entendido» (WR-03): solo entonces `borrarDatosLocales` puede borrar los
 * datos personales de la ruta (D-09). La limpieza se reintenta cada vez que cambian los contadores.
 */
export function Revocado({ motivo }: { motivo: MotivoRevocacion | null }) {
  const c = useContadoresCola();
  // WR-05: las fotos y firmas por subir esperan como los ítems; las rechazadas se ven en «No se pudo subir».
  const porSincronizar = c.porSincronizar + c.fotos;
  const rechazadosNoVistos = c.rechazadosNoVistos + c.fotosRechazadas;
  const [limpieza, setLimpieza] = useState<Limpieza>("esperando");

  useEffect(() => {
    if (porSincronizar > 0 || rechazadosNoVistos > 0) return;
    let activo = true;
    // borrarDatosLocales no borra nada si queda algo por terminar (HAY_PENDIENTES): se reintenta al cambiar la cola.
    borrarDatosLocales({ conservarTelefono: true }).then(
      () => activo && setLimpieza("hecha"),
      () => activo && setLimpieza("bloqueada"),
    );
    return () => {
      activo = false;
    };
  }, [porSincronizar, rechazadosNoVistos]);

  return (
    <Pantalla titulo="Teléfono desactivado">
      <Aviso tipo="alerta">{textoDesactivado(motivo)}</Aviso>
      {porSincronizar > 0 ? (
        <>
          <p role="status" className="text-lg font-bold">{`Subiendo ${porSincronizar} pendientes…`}</p>
          <p className="text-base">Deja la app abierta y con señal hasta que terminen de subir.</p>
        </>
      ) : rechazadosNoVistos > 0 ? (
        <>
          <p className="text-base">Revisa lo que no se pudo subir y toca «Entendido» en cada uno. Después se borran los datos de la ruta de este teléfono.</p>
          <NoSePudoSubir />
        </>
      ) : limpieza === "hecha" ? (
        <>
          <p role="status" className="text-lg font-bold">Ya puedes ingresar en otro teléfono</p>
          {botonIngresar}
        </>
      ) : limpieza === "bloqueada" ? (
        <>
          <p className="text-base">Quedan recepciones sin terminar en este teléfono. Los datos de la ruta se borran cuando terminen.</p>
          {botonIngresar}
        </>
      ) : null}
    </Pantalla>
  );
}

/**
 * 403 de GET /dispositivos/mio: el usuario no tiene acceso a la app de reparto (texto de 3.1). No es un problema de
 * señal: se ofrece salir para entrar con otro usuario. La cola no se toca.
 */
export function SinAcceso() {
  return (
    <Pantalla titulo="Sin acceso">
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" tamano="pwa" onClick={salir}>
            Salir
          </Boton>
        }
      >
        Tu usuario no tiene acceso a la app de reparto. Pregunta al coordinador o entra con otro usuario.
      </Aviso>
    </Pantalla>
  );
}

const textoSinSubir = (n: number) =>
  `Tienes ${n} ${n === 1 ? "recepción" : "recepciones"} sin subir. Se suben cuando vuelvas a ingresar con tu usuario en este teléfono.`;

/**
 * 409 SESION_REVOCADA: este ingreso ya no sirve; hay que volver a ingresar con la clave. La cola se conserva: con esta
 * sesión ya no sube, así que «Ingresar de nuevo» es la única salida. Si entra otra persona, los ítems siguen en la cola
 * esperando a su dueño y no le impiden salir (CR-01).
 */
export function SesionRevocada() {
  const { porSincronizar, rechazadosNoVistos } = useContadoresCola();
  const pendientes = porSincronizar + rechazadosNoVistos;
  return (
    <Pantalla titulo="Vuelve a ingresar">
      <Aviso tipo="alerta">Este ingreso ya no sirve. Vuelve a ingresar con tu clave.</Aviso>
      {pendientes > 0 ? <p className="text-base">{textoSinSubir(pendientes)}</p> : null}
      {botonIngresar}
    </Pantalla>
  );
}
