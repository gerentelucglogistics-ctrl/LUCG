import { useState } from "react";
import { useCrearRepartidor, useRepartidoresLibres } from "./consultas";

const NUEVA_FICHA = "__nueva__";

/**
 * Elección de la ficha de repartidor de un usuario (D-17): una ficha libre o «Crear ficha». `resolver` devuelve el
 * id a enviar; las fichas libres solo se piden cuando `habilitado` (hay rol repartidor) para no consultar de más; si hay que crearla la crea una sola vez, así un reintento tras un fallo de la invitación no abre otra.
 */
export function useFichaRepartidor(nombre: string, habilitado: boolean) {
  const libres = useRepartidoresLibres(habilitado);
  const crear = useCrearRepartidor();
  const [ficha, setFicha] = useState("");
  const [creada, setCreada] = useState<string | null>(null);

  const opciones = [
    { valor: NUEVA_FICHA, texto: "Crear ficha" },
    ...(libres.data ?? []).map((r) => ({ valor: r.id, texto: r.nombre })),
  ];

  async function resolver(): Promise<string> {
    if (ficha !== NUEVA_FICHA) return ficha;
    const id = creada ?? (await crear.mutateAsync({ nombre: nombre.trim(), activo: true })).id;
    setCreada(id);
    return id;
  }

  return { ficha, setFicha, opciones, resolver };
}
