import { useRef, useState } from "react";
import { useIntencion } from "./clave";
import { useConsultarCodigos, useMarcarDevoluciones } from "./consultas";
import { ErrorApi, esError4xx } from "./errores";
import { senalLectura } from "./senal";
import { TEXTOS_MARCAR as T, textoErrorDevolucion } from "./textosDevolucion";

// La lista de «Marcar envíos» (D-05): la usa la pantalla «Devoluciones», no la pestaña, porque `Pestanas` desmonta las
// inactivas. Los resultados y el tope son de la API (regla 5).

type Consultado = Awaited<ReturnType<ReturnType<typeof useConsultarCodigos>["mutateAsync"]>>["resultados"][number];
/** `peticion` junta los códigos consultados a la vez: una respuesta tardía no pisa una lectura más nueva. */
export type Fila = { codigo: string; peticion: number } & (
  | { estado: "consultando" }
  | { estado: "sin-consultar"; fallo?: string }
  | { estado: "consultado"; consultado: Consultado }
);

/** El rechazo de validación de la API (p. ej. el tope) o el texto del código. */
export function textoRechazo(e: unknown, porDefecto: string): string {
  return (e instanceof ErrorApi ? Object.values(e.campos)[0] : undefined) ?? textoErrorDevolucion(e, porDefecto);
}

export function useListaPorMarcar() {
  const [filas, setFilas] = useState<Fila[]>([]);
  const [motivo, setMotivo] = useState("");
  const [observacion, setObservacion] = useState("");
  const [exito, setExito] = useState<string | null>(null);
  const consulta = useConsultarCodigos();
  const marcado = useMarcarDevoluciones();
  // La clave sobrevive a cambiar de pestaña: reintentar el mismo marcado no duplica (regla 4, T-4.1-45).
  const intencion = useIntencion();
  const peticiones = useRef(0);

  const pedir = async (codigos: string[]) => (await consulta.mutateAsync({ codigos })).resultados;

  /** La última lectura va arriba; un código que ya estaba sube y se consulta de nuevo. */
  function ponerArriba(nuevas: Fila[]) {
    setExito(null);
    setFilas((f) => [...nuevas, ...f.filter((x) => !nuevas.some((n) => n.codigo === x.codigo))]);
  }

  async function consultarFilas(codigos: string[], peticion: number) {
    const aplicar = (cambio: (i: number) => Fila) =>
      setFilas((f) =>
        f.map((x) => {
          const i = x.peticion === peticion ? codigos.indexOf(x.codigo) : -1;
          return i < 0 ? x : cambio(i);
        }),
      );
    try {
      // La API responde en el orden recibido.
      const resultados = await pedir(codigos);
      aplicar((i) => ({ codigo: codigos[i]!, peticion, estado: "consultado", consultado: resultados[i]! }));
      return resultados;
    } catch (e) {
      const fallo = esError4xx(e) ? textoRechazo(e, "") : undefined;
      aplicar((i) => ({ codigo: codigos[i]!, peticion, estado: "sin-consultar", fallo }));
      return null;
    }
  }

  async function leer(codigo: string) {
    const peticion = ++peticiones.current;
    ponerArriba([{ codigo, peticion, estado: "consultando" }]);
    const resultados = await consultarFilas([codigo], peticion);
    senalLectura(resultados?.[0]?.resultado === "SE_PUEDE");
  }

  /** Consulta antes de agregar: un rechazo (el tope) se lanza para mostrarlo en el diálogo, sin tocar la lista. */
  async function pegar(codigos: string[], sigueAbierto: () => boolean) {
    const peticion = ++peticiones.current;
    let nuevas: Fila[];
    try {
      const resultados = await pedir(codigos);
      nuevas = codigos.map((codigo, i) => ({ codigo, peticion, estado: "consultado", consultado: resultados[i]! }));
    } catch (e) {
      if (esError4xx(e)) throw e;
      nuevas = codigos.map((codigo) => ({ codigo, peticion, estado: "sin-consultar" }));
    }
    if (sigueAbierto()) ponerArriba(nuevas);
  }

  /** Vuelve a consultar juntos los que fallaron juntos. */
  function reintentar(peticion: number) {
    const codigos = filas.filter((f) => f.peticion === peticion && f.estado === "sin-consultar").map((f) => f.codigo);
    setFilas((f) => f.map((x) => (codigos.includes(x.codigo) ? { codigo: x.codigo, peticion, estado: "consultando" } : x)));
    void consultarFilas(codigos, peticion);
  }

  const quitar = (codigo: string) => setFilas((f) => f.filter((x) => x.codigo !== codigo));

  function marcar(cuerpo: { envios: string[]; motivo_codigo?: string; observacion?: string }) {
    setExito(null);
    marcado.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      {
        onSuccess: (r) => {
          const marcas = new Map(r.envios.map((m) => [m.envio_id, m]));
          // Salen los marcados; los demás quedan con lo que dijo la API al marcar.
          setFilas((f) =>
            f.flatMap((x): Fila[] => {
              if (x.estado !== "consultado") return [x];
              const m = marcas.get(x.consultado.envio_id ?? "");
              if (!m) return [x];
              if (m.resultado === "MARCADO") return [];
              const { resultado, estado_nombre, lote_numero } = m;
              return [{ ...x, consultado: { ...x.consultado, resultado, estado_nombre, lote_numero } }];
            }),
          );
          setMotivo("");
          setObservacion("");
          setExito(T.exito(r.marcados));
        },
      },
    );
  }

  return {
    filas,
    motivo,
    setMotivo,
    observacion,
    setObservacion,
    exito,
    marcando: marcado.isPending,
    falloMarcar: marcado.isError ? textoRechazo(marcado.error, T.fallo) : null,
    leer,
    pegar,
    reintentar,
    quitar,
    marcar,
  };
}
