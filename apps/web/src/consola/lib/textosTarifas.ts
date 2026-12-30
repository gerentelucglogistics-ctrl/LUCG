import type { components } from "@lucg/api-client";
import { fechaCorta, kilos, pesos } from "./formato";

// Textos de las tarifas de cuenta y del precio del envío (5.1; UI-SPEC, superficie 6). Solo presentación (regla 5):
// cifras, situación y motivo vienen de la API. Los mapas van tipados con sus códigos: uno nuevo rompe el tipo.

type Esquemas = components["schemas"];
export type PrecioEnvio = Esquemas["PrecioEnvioOut"];
type LineaPrecio = Esquemas["LineaPrecioOut"];
type TarifaDelPrecio = Esquemas["TarifaDelPrecioOut"];

export const TEXTOS_PRECIO = {
  titulo: "Precio",
  sinValor: "—",
  antesDeImpuestos: "Antes de impuestos",
  total: "Total",
  tarifa: "Tarifa",
  sinTarifa: "Sin tarifa",
  sinPeso: "Sin peso",
  alLlegar: "El precio se calcula cuando llegue a bodega.",
} as const;

export const MOTIVO_SIN_TARIFA: Record<NonNullable<PrecioEnvio["motivo"]>, string> = {
  ANTERIOR_A_LA_TARIFA: "Aceptado antes de la primera tarifa",
  CUENTA_SIN_TARIFA: "La cuenta no tiene tarifa",
  SIN_TARIFA_GENERAL: "No hay tarifa general",
  SIN_DESTINO: "El envío no tiene municipio",
};

/** Los de «Precios por resolver»: los de un envío sin tarifa y el de uno sin peso (superficie 5). */
export const MOTIVO_POR_RESOLVER: Record<Esquemas["PrecioPorResolverOut"]["motivo"], string> = {
  ...MOTIVO_SIN_TARIFA,
  SIN_PESO: "Cobrado con el precio base",
};

const porUnidad = (uno: string, varios: string) => (l: LineaPrecio) =>
  `${l.cantidad} ${l.cantidad === 1 ? uno : varios} × ${pesos(l.unitario)}`;

const LINEA: Record<LineaPrecio["concepto"], (l: LineaPrecio, kilosIncluidos: number | null) => string> = {
  // Con 0 kilos incluidos, «hasta 0 kg» no dice nada.
  BASE: (_, incluidos) => (incluidos ? `Precio base, hasta ${kilos(incluidos)}` : "Precio base"),
  KILO_ADICIONAL: porUnidad("kilo adicional", "kilos adicionales"),
  BULTO_ADICIONAL: porUnidad("bulto adicional", "bultos adicionales"),
};

export const textoLinea = (l: LineaPrecio, kilosIncluidos: number | null) => LINEA[l.concepto](l, kilosIncluidos);

/** «De la cuenta, desde el 1 ene 2027 · Turbo». Sin destino aplicado (SIN_DESTINO) no lo nombra. */
export function textoTarifa({ general, vigente_desde, destino }: TarifaDelPrecio): string {
  const origen = `${general ? "General" : "De la cuenta"}, desde el ${fechaCorta(vigente_desde)}`;
  if (!destino) return origen;
  return `${origen} · ${[destino.municipio, destino.zona].filter(Boolean).join(", ") || "Todos los destinos"}`;
}

export const textoAceptado = (fecha: string, provisional: boolean) =>
  `Aceptado el ${fechaCorta(fecha)}${provisional ? ", provisional: falta la llegada." : ""}`;
