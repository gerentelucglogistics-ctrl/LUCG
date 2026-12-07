import { useQueryClient } from "@tanstack/react-query";
import { supabase } from "../../lib";

/** Cierra la sesión y vacía la caché: la siguiente persona que entre en este navegador no ve datos de la anterior. */
export function useSalir() {
  const cliente = useQueryClient();
  return async () => {
    await supabase.auth.signOut();
    cliente.clear();
  };
}
