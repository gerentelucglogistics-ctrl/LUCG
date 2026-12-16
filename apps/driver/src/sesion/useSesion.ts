// Sesión de Supabase Auth del repartidor (D-01). Solo dice si hay sesión: los permisos los decide la API.
import { isAuthRetryableFetchError, type Session } from "@supabase/supabase-js";
import { useEffect, useState } from "react";
import { supabase } from "../lib";

/**
 * `sin-red` (D-03, Pitfall 1): el token venció y no se pudo renovar por falta de señal, pero la sesión sigue guardada
 * en el teléfono. La app sigue funcionando con la copia local; la API vuelve a exigir el token al recuperar señal.
 */
export type EstadoSesion =
  | { estado: "cargando" }
  | { estado: "sin-sesion" }
  | { estado: "sin-red" }
  | { estado: "con-sesion"; sesion: Session };

/** Supabase guarda la sesión en localStorage bajo `sb-<ref>-auth-token`. */
export function haySesionGuardada(): boolean {
  for (let i = 0; i < localStorage.length; i++) {
    const clave = localStorage.key(i);
    if (clave?.startsWith("sb-") && clave.endsWith("-auth-token")) return true;
  }
  return false;
}

const seConserva = (previo: EstadoSesion): boolean =>
  previo.estado === "cargando" || (previo.estado === "sin-red" && haySesionGuardada());

export function useSesion(): EstadoSesion {
  // Sin red al abrir y con la sesión guardada se entra de una vez en `sin-red`: con el token vencido, getSession
  // reintenta el refresco unos 30 s antes de responder y el repartidor vería solo «Cargando». getSession decide después.
  const [actual, setActual] = useState<EstadoSesion>(() =>
    !navigator.onLine && haySesionGuardada() ? { estado: "sin-red" } : { estado: "cargando" },
  );

  useEffect(() => {
    let activo = true;
    supabase.auth.getSession().then(
      ({ data, error }) => {
        if (!activo) return;
        if (data.session) setActual({ estado: "con-sesion", sesion: data.session });
        else if (error && isAuthRetryableFetchError(error) && haySesionGuardada()) setActual({ estado: "sin-red" });
        else setActual({ estado: "sin-sesion" });
      },
      () => {
        if (activo) setActual({ estado: "sin-sesion" });
      },
    );
    const { data } = supabase.auth.onAuthStateChange((_evento, sesion) => {
      if (!activo) return;
      if (sesion) setActual({ estado: "con-sesion", sesion });
      // Sin sesión: mientras carga decide getSession (INITIAL_SESSION puede llegar antes), y un SIGNED_OUT por un
      // refresco fallido sin señal no expulsa mientras la sesión siga guardada.
      else setActual((previo) => (seConserva(previo) ? previo : { estado: "sin-sesion" }));
    });
    return () => {
      activo = false;
      data.subscription.unsubscribe();
    };
  }, []);

  return actual;
}
