import { Campo, Selector } from "@lucg/ui";
import { textoModalidad } from "./etiquetas";

export type ValoresModalidad = { modalidad: string; razonSocial: string; nit: string };

/**
 * Modalidad legal y, para el subcontratista, el operador postal responsable (D-21). Compartido por el alta de cuenta y
 * los contratos. Las modalidades vienen de la API (`opciones.modalidades`); quién es válido y quién no lo decide la API
 * y sus errores llegan por campo en `campos` (`prefijo` antepone el nombre del objeto padre, p. ej. `contrato_inicial.`).
 */
export function CamposModalidad({
  valores,
  modalidades,
  alCambiar,
  campos = {},
  prefijo = "",
  deshabilitado = false,
}: {
  valores: ValoresModalidad;
  modalidades: readonly string[];
  alCambiar: (cambios: Partial<ValoresModalidad>) => void;
  campos?: Readonly<Record<string, string>>;
  prefijo?: string;
  deshabilitado?: boolean;
}) {
  const error = (campo: string) => campos[prefijo + campo];
  // Un error sobre todo el operador (sin subcampo) se pinta en la razón social, el primer campo del grupo.
  const errorOperador = error("operador_responsable");
  return (
    <>
      <Selector
        etiqueta="Modalidad legal"
        valor={valores.modalidad}
        alCambiar={(modalidad) => alCambiar({ modalidad })}
        opciones={modalidades.map((m) => ({ valor: m, texto: textoModalidad(m) }))}
        error={error("modalidad_legal")}
        disabled={deshabilitado}
      />
      {valores.modalidad === "SUBCONTRATISTA" ? (
        <>
          <Campo
            etiqueta="Razón social del operador"
            value={valores.razonSocial}
            onChange={(e) => alCambiar({ razonSocial: e.target.value })}
            error={error("operador_responsable.razon_social") ?? errorOperador}
            disabled={deshabilitado}
          />
          <Campo
            etiqueta="NIT del operador"
            value={valores.nit}
            onChange={(e) => alCambiar({ nit: e.target.value })}
            error={error("operador_responsable.nit")}
            disabled={deshabilitado}
          />
        </>
      ) : null}
    </>
  );
}
