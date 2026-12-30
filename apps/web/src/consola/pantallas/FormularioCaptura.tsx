import { AreaTexto, Aviso, Campo } from "@lucg/ui";
import type { ReactNode } from "react";
import type { components } from "@lucg/api-client";
import type { ValoresCaptura } from "../lib/captura";
import { BotonImprimir } from "../lib/componentes";
import { TEXTOS_PESO } from "../lib/textosTarifas";

/**
 * Campos de la captura rápida (D-04), compartidos por «Nuevo envío» y el envío de un sobrante. Controlado: la pantalla
 * guarda los valores. `conRemitente` es presentación (cuenta OCASIONAL); quien exige el remitente es la API.
 */
export function CamposCaptura({
  valores,
  alCambiar,
  errores,
  conRemitente,
  etiquetaBultos = "Bultos",
}: {
  valores: ValoresCaptura;
  alCambiar: (v: ValoresCaptura) => void;
  errores: Readonly<Record<string, string>>;
  conRemitente: boolean;
  etiquetaBultos?: string;
}) {
  const campo = (clave: keyof ValoresCaptura) => ({
    value: valores[clave],
    error: errores[clave],
    onChange: (e: { target: { value: string } }) => alCambiar({ ...valores, [clave]: e.target.value }),
  });
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 md:grid-cols-2">
        <Campo etiqueta={etiquetaBultos} type="number" inputMode="numeric" required {...campo("bultos")} />
        <Campo etiqueta={TEXTOS_PESO.campoCaptura} ayuda={TEXTOS_PESO.ayudaCaptura} inputMode="decimal" {...campo("peso")} />
        <Campo etiqueta="Destinatario" autoComplete="off" required {...campo("destinatario")} />
        <Campo etiqueta="Teléfono" type="tel" autoComplete="off" required {...campo("telefono")} />
        <Campo etiqueta="Dirección" autoComplete="off" required {...campo("direccion")} />
        <Campo etiqueta="Municipio" autoComplete="off" required {...campo("municipio")} />
        <Campo etiqueta="Referencia de la cuenta (opcional)" autoComplete="off" {...campo("referencia")} />
        <Campo etiqueta="Valor declarado (opcional)" inputMode="decimal" {...campo("valor_declarado")} />
        <Campo etiqueta="Recaudo (opcional)" inputMode="decimal" {...campo("recaudo")} />
      </div>
      <AreaTexto etiqueta="Observaciones (opcional)" {...campo("observaciones")} />
      {conRemitente ? (
        <div className="grid gap-3 md:grid-cols-2">
          <Campo etiqueta="Nombre del remitente" autoComplete="off" {...campo("remitente_nombre")} />
          <Campo etiqueta="Teléfono del remitente" type="tel" autoComplete="off" {...campo("remitente_telefono")} />
        </div>
      ) : null}
    </div>
  );
}

type Captura = components["schemas"]["CapturaOut"];

/**
 * Resultado de una captura: guía, cada bulto con su código de etiqueta, si quedó recibido e «Imprimir etiquetas».
 * No pinta el precio: el del sobrante lo usa bodega (D-16). «Nuevo envío» lo pasa como `children`.
 */
export function ResultadoCaptura({
  captura,
  puedeImprimir,
  children,
}: {
  captura: Captura;
  puedeImprimir: boolean;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3" data-testid="resultado-captura">
      <Aviso tipo="ok">
        <span className="block font-bold">Envío creado: guía LUCG {captura.guia_lucg}</span>
        <span className="block text-sm">
          {captura.recibido
            ? "Recibido en bodega."
            : "Pendiente de recibir: imprime las etiquetas y léelas en la recepción."}
        </span>
      </Aviso>
      {children}
      <ul className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
        {captura.bultos.map((b) => (
          <li key={b.bulto_id} className="px-3 py-2 text-base text-ink">
            Bulto {b.posicion} de {b.total} · <span className="font-bold">{b.codigo_etiqueta}</span>
          </li>
        ))}
      </ul>
      {puedeImprimir ? <BotonImprimir pedido={{ envio_id: captura.id }}>Imprimir etiquetas</BotonImprimir> : null}
    </div>
  );
}
