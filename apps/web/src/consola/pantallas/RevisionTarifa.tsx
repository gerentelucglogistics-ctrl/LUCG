import type { components } from "@lucg/api-client";
import { Aviso, Dialogo } from "@lucg/ui";
import { CambioValor, LineaSinConexion, PieFormulario } from "../lib/componentes";
import { useTarifaGeneral } from "../lib/consultas";
import { fechaCorta } from "../lib/formato";
import {
  CAMPO_TARIFA,
  nombreDestino,
  TEXTOS_REVISION as R,
  TEXTOS_TARIFAS as T,
  textoCambioDestino,
  textoCambioValor,
  textoEfecto,
  textoValorTarifa,
} from "../lib/textosTarifas";

type Esquemas = components["schemas"];
type Valores = Esquemas["ValoresTarifaOut"];
type CambioDestino = Esquemas["CambioDestinoOut"];

export type ValoresDestino = { clave: string; nombre: string; valores: Valores };

/** Lo que se está por guardar, fijado al abrir el diálogo. */
export type CasoRevision =
  | { tipo: "primera"; desde: string; destinos: ValoresDestino[] }
  | { tipo: "siguiente"; desde: string; cambios: CambioDestino[] }
  | { tipo: "conProgramada"; programada: string; desde: string; cambios: CambioDestino[] }
  | { tipo: "editar"; fecha: { antes: string; despues: string } | null; hayAnterior: boolean; cambios: CambioDestino[] }
  | { tipo: "corregir"; efecto: Esquemas["EfectoCorreccionOut"] };

/** Los cinco valores en el orden del formulario. */
const CAMPOS_TARIFA = [
  ["BASE", "base"],
  ["BULTO_ADICIONAL", "bulto_adicional"],
  ["KILO_ADICIONAL", "kilo_adicional"],
  ["KILOS_INCLUIDOS", "kilos_incluidos"],
  ["DEVOLUCION", "devolucion"],
] as const;

function encabezado(caso: CasoRevision): { titulo: string; boton: string; texto: string | null } {
  switch (caso.tipo) {
    case "primera":
      return { titulo: R.primera.titulo, boton: R.primera.boton, texto: R.primera.cuerpo(caso.desde) };
    case "siguiente":
      return { titulo: R.siguiente.titulo, boton: R.siguiente.boton, texto: R.siguiente.cuerpo(caso.desde) };
    case "conProgramada":
      return {
        titulo: R.conProgramada.titulo,
        boton: R.conProgramada.boton,
        texto: R.conProgramada.cuerpo(caso.programada, caso.desde),
      };
    case "editar":
      return { titulo: R.editar.titulo, boton: R.editar.boton, texto: null };
    case "corregir":
      return { titulo: R.corregir.titulo, boton: textoEfecto(caso.efecto).boton, texto: null };
  }
}

function Linea({ children }: { children: string }) {
  return <p className="text-base wrap-anywhere text-ink">{children}</p>;
}

/** Una excepción nueva dice además sus valores: un cero de más también se ve ahí (T-5.1-48). */
function Destino({ cambio }: { cambio: CambioDestino }) {
  const linea = textoCambioDestino(cambio);
  return (
    <li className="flex flex-col gap-1">
      {linea ? <Linea>{linea}</Linea> : null}
      {cambio.tipo === "QUITADO"
        ? null
        : cambio.valores.map((v) => {
            const { etiqueta, antes, despues } = textoCambioValor(v);
            return linea ? (
              <Linea key={v.campo}>{`${etiqueta}: ${despues}`}</Linea>
            ) : (
              <CambioValor
                key={v.campo}
                etiqueta={`${nombreDestino(cambio.municipio, cambio.zona)} · ${etiqueta}`}
                antes={antes}
                despues={despues}
              />
            );
          })}
    </li>
  );
}

function Cambios({ cambios }: { cambios: CambioDestino[] }) {
  return (
    <ul className="flex flex-col gap-2">
      {cambios.map((c) => (
        <Destino key={`${c.municipio}:${c.zona}`} cambio={c} />
      ))}
    </ul>
  );
}

function Cuerpo({ caso }: { caso: CasoRevision }) {
  if (caso.tipo === "primera") {
    return (
      <ul className="flex flex-col gap-3">
        {caso.destinos.map((d) => (
          <li key={d.clave}>
            <p className="text-base font-bold wrap-anywhere text-ink">{d.nombre}</p>
            {CAMPOS_TARIFA.map(([campo, columna]) => (
              <Linea key={campo}>{`${CAMPO_TARIFA[campo]}: ${textoValorTarifa(campo, d.valores[columna])}`}</Linea>
            ))}
          </li>
        ))}
      </ul>
    );
  }
  if (caso.tipo === "editar") {
    const { fecha, hayAnterior, cambios } = caso;
    return (
      <>
        {fecha ? (
          <CambioValor etiqueta={R.fecha} antes={fechaCorta(fecha.antes)} despues={fechaCorta(fecha.despues)} />
        ) : null}
        <Cambios cambios={cambios} />
        {fecha && hayAnterior ? <Linea>{R.editar.cierraAnterior(fecha.despues)}</Linea> : null}
      </>
    );
  }
  if (caso.tipo === "corregir") {
    const efecto = textoEfecto(caso.efecto);
    return (
      <>
        <Cambios cambios={caso.efecto.cambios} />
        <p className="text-base font-bold text-ink">{efecto.titulo}</p>
        {[efecto.total, efecto.congelados, efecto.historial].map((texto) =>
          texto ? <Linea key={texto}>{texto}</Linea> : null,
        )}
      </>
    );
  }
  return <Cambios cambios={caso.cambios} />;
}

/** Solo en la general: a cuántas cuentas les toca hoy. */
function AplicaGeneral() {
  const cuentas = useTarifaGeneral().data?.cuentas_que_la_usan;
  return cuentas == null ? null : <Linea>{T.aplicaGeneral(cuentas)}</Linea>;
}

/** «Revisar»: cada valor nuevo junto al anterior antes de guardar (D-09, UI-SPEC, superficie 4). */
export default function RevisionTarifa({
  caso,
  general,
  ocupado,
  error,
  alVolver,
  alConfirmar,
}: {
  caso: CasoRevision;
  general: boolean;
  ocupado: boolean;
  error: string | null;
  alVolver: () => void;
  alConfirmar: () => void;
}) {
  const { titulo, boton, texto } = encabezado(caso);
  return (
    <Dialogo
      abierto
      alCambiarAbierto={(abierto) => {
        if (!abierto && !ocupado) alVolver();
      }}
      titulo={titulo}
      pie={
        <PieFormulario
          alCerrar={alVolver}
          alGuardar={alConfirmar}
          habilitado
          ocupado={ocupado}
          textoGuardar={boton}
          textoVolver={R.volver}
          esperarAlGuardar
        />
      }
    >
      {/* Se desplaza el cuerpo y no el pie. */}
      <div className="flex min-h-0 flex-col gap-3 overflow-y-auto">
        {texto ? <Linea>{texto}</Linea> : null}
        <Cuerpo caso={caso} />
        {general ? <AplicaGeneral /> : null}
      </div>
      {error ? <Aviso tipo="error">{error}</Aviso> : null}
      <LineaSinConexion />
    </Dialogo>
  );
}
