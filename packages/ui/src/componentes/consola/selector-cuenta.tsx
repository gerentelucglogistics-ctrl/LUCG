import { Selector } from "../base/selector";

export type PropsSelectorCuenta = {
  cuentas: { id: string; nombre: string; contratoVigente: boolean }[];
  valor: string;
  alCambiar: (id: string) => void;
};

/** Nombre de la cuenta en la cabecera, en el selector o como texto fijo cuando solo hay una. */
export function textoCuenta(nombre: string, contratoVigente: boolean) {
  return contratoVigente ? nombre : `${nombre} (sin contrato vigente)`;
}

/** Selector de cuenta de la cabecera. Solo presenta lo que entrega la API; no decide qué cuentas ve la persona (regla 5). */
export function SelectorCuenta({ cuentas, valor, alCambiar }: PropsSelectorCuenta) {
  return (
    <Selector
      etiqueta="Cuenta"
      valor={valor}
      alCambiar={alCambiar}
      opciones={cuentas.map((c) => ({
        valor: c.id,
        texto: textoCuenta(c.nombre, c.contratoVigente),
      }))}
    />
  );
}
