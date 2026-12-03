// Lee de Dexie la parada y los catálogos de la ruta descargada (D-05, D-08). Las pantallas de campo nunca llaman a la red.
import { useCallback, useEffect, useState } from "react";
import { leerRutaLocal, type ParadaOut, type RutaOut } from "../cola/ruta";

export type CargaParada = { tipo: "cargando" } | { tipo: "error" } | { tipo: "ok"; parada: ParadaOut; catalogos: RutaOut["catalogos"] };

export function useParada(id: string | undefined): { carga: CargaParada; releer: () => void } {
  const [carga, setCarga] = useState<CargaParada>({ tipo: "cargando" });

  const cargar = useCallback(
    () =>
      leerRutaLocal().then(
        (r) => {
          const ruta = r?.datos as RutaOut | undefined;
          const parada = ruta?.paradas.find((p) => p.id === id);
          setCarga(ruta && parada ? { tipo: "ok", parada, catalogos: ruta.catalogos } : { tipo: "error" });
        },
        () => setCarga({ tipo: "error" }),
      ),
    [id],
  );
  useEffect(() => {
    void cargar();
  }, [cargar]);

  return {
    carga,
    releer: () => {
      setCarga({ tipo: "cargando" });
      void cargar();
    },
  };
}
