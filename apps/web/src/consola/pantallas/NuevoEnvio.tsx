import { Aviso, Boton, Casilla, InsigniaMarca, Selector, Tarjeta } from "@lucg/ui";
import { useRef, useState } from "react";
import {
  aCuerpo,
  camposDeError,
  capturaCompleta,
  pideRemitente,
  valoresVacios,
  type ValoresCaptura,
} from "../lib/captura";
import { LineaSinConexion } from "../lib/componentes";
import { useCapturar, useCuentasRelacion, useYo } from "../lib/consultas";
import { textoRechazo } from "../lib/textosRecepcion";
import { TEXTOS_PRECIO, textoPrecioCreado } from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { CamposCaptura, ResultadoCaptura } from "./FormularioCaptura";

const FALLO_CAPTURA = "No pudimos crear el envío. Revisa la conexión e inténtalo de nuevo.";

type Captura = NonNullable<ReturnType<typeof useCapturar>["data"]>;

/** El precio del envío recién creado. La API solo lo manda a quien lo ve (D-16). */
function PrecioCreado({ precio }: { precio: Captura["precio"] }) {
  const linea = precio ? textoPrecioCreado(precio) : null;
  if (!linea) return null;
  return (
    <p className="flex flex-wrap items-center gap-2 text-base text-ink">
      {linea}
      {precio?.sin_peso ? <InsigniaMarca texto={TEXTOS_PRECIO.sinPeso} /> : null}
    </p>
  );
}

/**
 * «Nuevo envío» (D-01, D-03): captura rápida de mostrador para una cuenta sin conector. Una `Idempotency-Key` por
 * formulario: un doble toque o un reintento devuelven el mismo envío (T-2.4-41). La consola solo exige que los
 * obligatorios no estén vacíos; el resto lo valida la API y se muestra con el texto de su código (regla 5).
 */
export default function NuevoEnvio() {
  // Cambiar la clave de React reinicia el formulario entero, con una Idempotency-Key nueva («Crear otro»).
  const [formulario, setFormulario] = useState(() => crypto.randomUUID());
  return <FormularioNuevoEnvio key={formulario} alCrearOtro={() => setFormulario(crypto.randomUUID())} />;
}

function FormularioNuevoEnvio({ alCrearOtro }: { alCrearOtro: () => void }) {
  const enLinea = useEnLinea();
  const permisos = useYo().data?.permisos ?? [];
  const cuentas = useCuentasRelacion();
  const capturar = useCapturar();
  const [clave] = useState(() => crypto.randomUUID());
  // La hora del primer intento acompaña a la clave en los reintentos (regla 7, HI-01).
  const hora = useRef<string | null>(null);
  const [cuentaId, setCuentaId] = useState("");
  const [valores, setValores] = useState<ValoresCaptura>(valoresVacios);
  const [cajaAqui, setCajaAqui] = useState(true);
  const [creada, setCreada] = useState<Captura | null>(null);

  // Una vez que la API pide el remitente, sus campos no se ocultan mientras se envía ni ante otro rechazo (ME-03).
  const [pidioRemitente, setPidioRemitente] = useState(false);

  const cuenta = cuentas.data?.find((c) => c.id === cuentaId);
  const conRemitente = cuenta?.tipo === "OCASIONAL" || pidioRemitente;
  const listo = cuentaId !== "" && capturaCompleta(valores);

  /** Otra cuenta: el remitente tecleado para la anterior se borra, para que no viaje oculto (ME-03). */
  function cambiarCuenta(id: string) {
    if (id === cuentaId) return;
    setCuentaId(id);
    setPidioRemitente(false);
    setValores((v) => ({ ...v, remitente_nombre: "", remitente_telefono: "" }));
  }

  function crear() {
    hora.current ??= new Date().toISOString();
    capturar.mutate(
      { ...aCuerpo(valores), cuenta_id: cuentaId, caja_aqui: cajaAqui, hora_dispositivo: hora.current, clave },
      {
        onSuccess: setCreada,
        onError: (e) => {
          if (pideRemitente(e)) setPidioRemitente(true);
        },
      },
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Nuevo envío</h1>
      {creada ? (
        <Tarjeta className="flex flex-col gap-4">
          <ResultadoCaptura captura={creada} puedeImprimir={permisos.includes("etiquetas.imprimir")}>
            <PrecioCreado precio={creada.precio} />
          </ResultadoCaptura>
          <div>
            <Boton variante="secundario" onClick={alCrearOtro}>
              Crear otro
            </Boton>
          </div>
        </Tarjeta>
      ) : (
        <Tarjeta className="flex flex-col gap-4">
          {cuentas.isSuccess && cuentas.data.length === 0 ? (
            <Aviso tipo="alerta">No hay cuentas para capturar. Las cuentas IMILE llegan por su conector.</Aviso>
          ) : null}
          {cuentas.isError ? <Aviso tipo="error">No pudimos cargar las cuentas. Recarga la página.</Aviso> : null}
          <div className="md:w-1/2">
            <Selector
              etiqueta="Cuenta"
              valor={cuentaId}
              alCambiar={cambiarCuenta}
              opciones={(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))}
              error={camposDeError(capturar.error).cuenta_id}
            />
          </div>
          <CamposCaptura
            valores={valores}
            alCambiar={setValores}
            errores={camposDeError(capturar.error)}
            conRemitente={conRemitente}
          />
          <Casilla etiqueta="La caja está aquí" marcada={cajaAqui} alCambiar={setCajaAqui} />
          <LineaSinConexion />
          {capturar.isError ? <Aviso tipo="error">{textoRechazo(capturar.error, FALLO_CAPTURA)}</Aviso> : null}
          <div>
            <Boton ocupado={capturar.isPending} disabled={!listo || !enLinea || capturar.isPending} onClick={crear}>
              Crear envío
            </Boton>
          </div>
        </Tarjeta>
      )}
    </div>
  );
}
