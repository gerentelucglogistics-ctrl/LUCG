import type { components } from "@lucg/api-client";
import { Aviso, Campo, Dialogo } from "@lucg/ui";
import { useState } from "react";
import { useIntencion } from "../lib/clave";
import { LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useCorregirPeso } from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import {
  FALLOS_TARIFAS,
  textoErrorTarifas,
  textoPesoGuardado,
  TEXTOS_PESO as T,
} from "../lib/textosTarifas";

export type PesoCorregido = components["schemas"]["PesoCorregidoOut"];
export type EnvioDelPeso = {
  id: string;
  guia: string;
  peso: string | null | undefined;
  origen: components["schemas"]["EnvioOut"]["peso_origen"];
  /** Bultos del envío: el peso es el de todos juntos. */
  bultos: number | null | undefined;
};

/** El peso de la API como se escribe: con coma y sin separador de miles, que la API leería como decimal. */
const comoSeEscribe = (peso: string | null | undefined) => (peso ? String(Number(peso)).replace(".", ",") : "");

/**
 * Corregir el peso del envío completo (5.1, D-10). Se monta al abrir. Lo usa bodega, así que no habla de precio (D-16,
 * T-5.1-50): el resultado solo lo nombra si la API lo mandó. La API valida el peso (regla 5).
 */
export function DialogoCorregirPeso({
  envio,
  alCerrar,
  alGuardado,
}: {
  envio: EnvioDelPeso;
  alCerrar: () => void;
  alGuardado: (mensaje: string, salida: PesoCorregido) => void;
}) {
  const corregir = useCorregirPeso();
  const intencion = useIntencion();
  const [peso, setPeso] = useState(() => comoSeEscribe(envio.peso));
  const [falta, setFalta] = useState(false);
  const fallo = corregir.error;
  const invalido = fallo instanceof ErrorApi && fallo.message === "PESO_INVALIDO";

  function guardar() {
    const cuerpo = { envio_id: envio.id, peso: peso.trim() };
    setFalta(cuerpo.peso === "");
    if (cuerpo.peso === "") return;
    corregir.mutate(
      { ...cuerpo, clave: intencion(cuerpo).clave },
      { onSuccess: (s) => alGuardado(textoPesoGuardado(s.peso_kg, s.precio), s) },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a || corregir.isPending ? undefined : alCerrar())}
      titulo={T.titulo}
      descripcion={T.guia(envio.guia)}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado
          ocupado={corregir.isPending}
          textoGuardar={T.guardar}
          textoVolver={T.cancelar}
          esperarAlGuardar
        />
      }
    >
      {(envio.bultos ?? 0) > 1 ? <p className="text-base text-ink">{T.variosBultos(envio.bultos!)}</p> : null}
      <Campo
        etiqueta={T.campo}
        ayuda={T.actual(envio.peso, envio.origen)}
        inputMode="decimal"
        autoComplete="off"
        value={peso}
        onChange={(e) => {
          setPeso(e.target.value);
          setFalta(false);
          if (corregir.isError) corregir.reset();
        }}
        error={falta || invalido ? T.falta : undefined}
        disabled={corregir.isPending}
      />
      {corregir.isError && !invalido ? (
        <Aviso tipo="error">{textoErrorTarifas(fallo, FALLOS_TARIFAS.peso)}</Aviso>
      ) : null}
      <LineaSinConexion />
    </Dialogo>
  );
}
