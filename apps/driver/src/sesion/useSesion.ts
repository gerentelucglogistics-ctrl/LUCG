// Sesión de Supabase Auth del repartidor (D-01). Solo dice si hay sesión: los permisos los decide la API.
import type { Session } from "@supabase/supabase-js";
import { useEffect, useState } from "react";
import { supabase } from "../lib";

export type EstadoSesion = { estado: "cargando" } | { estado: "sin-sesion" } | { estado: "con-sesion"; sesion: Session };

const aEstado = (sesion: Session | null): EstadoSesion =>
  sesion ? { estado: "con-sesion", sesion } : { estado: "sin-sesion" };

export function useSesion(): EstadoSesion {
  const [actual, setActual] = useState<EstadoSesion>({ estado: "cargando" });

  useEffect(() => {
    let activo = true;
    supabase.auth.getSession().then(
      ({ data }) => {
        if (activo) setActual(aEstado(data.session));
      },
      () => {
        if (activo) setActual({ estado: "sin-sesion" });
      },
    );
    const { data } = supabase.auth.onAuthStateChange((_evento, sesion) => {
      if (activo) setActual(aEstado(sesion));
    });
    return () => {
      activo = false;
      data.subscription.unsubscribe();
    };
  }, []);

  return actual;
}
