import { Selector } from "../base/selector";

export type PropsSelectorCuenta = {
  cuentas: { id: string; nombre: string; contratoVigente: boolean }[];
  valor: string;
  alCambiar: (id: string) => void;
};

/** Selector de cuenta de la cabecera. Solo presenta lo que entrega la API; no decide qué cuentas ve la persona (regla 5). */
export function SelectorCuenta({ cuentas, valor, alCambiar }: PropsSelectorCuenta) {
  return (
    <Selector
      etiqueta="Cuenta"
      valor={valor}
      alCambiar={alCambiar}
      opciones={cuentas.map((c) => ({
        valor: c.id,
        texto: c.contratoVigente ? c.nombre : `${c.nombre} (sin contrato vigente)`,
      }))}
    />
  );
}
