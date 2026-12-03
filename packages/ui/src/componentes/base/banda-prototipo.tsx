import { useSyncExternalStore } from "react";

export type EstadoDemo = "normal" | "cargando" | "vacio" | "error" | "sin-conexion";

// Lista cerrada: cualquier otro valor de ?demo= se trata como "normal" (T-00.3-03).
const OPCIONES: { valor: EstadoDemo; texto: string }[] = [
  { valor: "normal", texto: "Normal" },
  { valor: "cargando", texto: "Cargando" },
  { valor: "vacio", texto: "Vacío" },
  { valor: "error", texto: "Error" },
  { valor: "sin-conexion", texto: "Sin conexión" },
];

function leerDemo(): EstadoDemo {
  const v = new URLSearchParams(window.location.search).get("demo");
  return OPCIONES.find((o) => o.valor === v)?.valor ?? "normal";
}

function suscribir(avisar: () => void): () => void {
  window.addEventListener("popstate", avisar);
  return () => window.removeEventListener("popstate", avisar);
}

/** Estado de demostración leído de `?demo=`; no depende de react-router. */
export function useEstadoDemo(): EstadoDemo {
  return useSyncExternalStore(suscribir, leerDemo, () => "normal");
}

export function BandaPrototipo() {
  const actual = useEstadoDemo();

  function elegir(valor: string) {
    const url = new URL(window.location.href);
    if (valor === "normal") url.searchParams.delete("demo");
    else url.searchParams.set("demo", valor);
    window.history.replaceState(window.history.state, "", url);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }

  return (
    <div
      data-prototipo="lucg"
      className="flex h-8 items-center justify-between gap-3 bg-estado-info-fondo px-4 text-sm text-ink"
    >
      <span className="font-bold">Prototipo · datos de prueba</span>
      <label className="flex items-center gap-2">
        <span>Ver estado</span>
        <select
          value={actual}
          onChange={(e) => elegir(e.target.value)}
          className="h-6 rounded-control border border-borde-campo bg-white px-1 text-sm text-ink focus-visible:outline-2 focus-visible:outline-foco"
        >
          {OPCIONES.map((o) => (
            <option key={o.valor} value={o.valor}>
              {o.texto}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
