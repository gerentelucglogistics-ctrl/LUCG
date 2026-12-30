import { Aviso, Boton, Campo, Casilla, Selector, Tarjeta } from "@lucg/ui";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Camara } from "../lib/Camara";
import { BotonImprimir } from "../lib/componentes";
import { useClasificar, useLeerParaClasificar, useYo, useZonasBodega } from "../lib/consultas";
import { senalLectura } from "../lib/senal";
import { TEXTO_RESULTADO_CLASIFICACION, textoErrorBodega, textoEstadoOperativo } from "../lib/textosBodega";
import { textoPesoEnvio, TEXTOS_PESO } from "../lib/textosTarifas";
import { useEnLinea } from "../lib/useEnLinea";
import { DialogoCorregirPeso, type PesoCorregido } from "./DialogoCorregirPeso";
import { DialogoRetener } from "./DialogosBodega";

// Clasificación por zona (D-01..D-06, D-14). La API identifica el bulto, propone la zona, dice si hay que confirmar la
// diferencia, si se puede retener y cuántos bultos van clasificados; la pantalla solo muestra y confirma (regla 5).

type LecturaOut = Awaited<ReturnType<ReturnType<typeof useLeerParaClasificar>["mutateAsync"]>>;
type Clasificado = Awaited<ReturnType<ReturnType<typeof useClasificar>["mutateAsync"]>>;
/**
 * Lo leído con su `Idempotency-Key` y la hora del dispositivo: ambas se fijan al leer y se reusan si «Confirmar zona»
 * se reintenta (regla 4, HI-01).
 */
type Lectura = { codigo: string; clave: string; hora: string };
type Ultima = { clave: string; guia: string; bulto: string; zona: string };

const SIN_RED = "La clasificación necesita conexión. Las lecturas no se guardan sin red: espera a que vuelva.";
const FALLO_LECTURA = "No pudimos consultar el código. Revisa la conexión y toca «Reintentar».";
const FALLO_CLASIFICAR = "No pudimos clasificar el bulto. Revisa la conexión y toca «Confirmar zona» de nuevo.";
const MAX_ULTIMAS = 20;

// Mapa estático para Tailwind: el color va solo en el borde izquierdo de 4 px (lucg-ui).
const BORDE: Record<LecturaOut["resultado"], string> = {
  IDENTIFICADO: "border-l-estado-info",
  AMBIGUO: "border-l-estado-alerta",
  LEER_CODIGO_BULTO: "border-l-estado-alerta",
  YA_CLASIFICADO: "border-l-estado-alerta",
  NO_CLASIFICABLE: "border-l-estado-error",
  NO_ENCONTRADO: "border-l-estado-error",
};

export default function Clasificar() {
  const enLinea = useEnLinea();
  const permisos = useYo().data?.permisos ?? [];
  const leerApi = useLeerParaClasificar();
  const clasificar = useClasificar();
  const campo = useRef<HTMLInputElement>(null);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  const [lectura, setLectura] = useState<Lectura | null>(null);
  const [leido, setLeido] = useState<LecturaOut | null>(null);
  const [falloLectura, setFalloLectura] = useState<string | null>(null);
  const [zonaElegida, setZonaElegida] = useState<string | null>(null);
  const [confirmaDiferencia, setConfirmaDiferencia] = useState(false);
  const [falloClasificar, setFalloClasificar] = useState<string | null>(null);
  const [hecho, setHecho] = useState<Clasificado | null>(null);
  const [retenido, setRetenido] = useState<string | null>(null);
  const [ultimas, setUltimas] = useState<Ultima[]>([]);
  const [retener, setRetener] = useState(false);
  const [pesando, setPesando] = useState(false);
  const [pesoGuardado, setPesoGuardado] = useState<string | null>(null);

  const enfocar = () => setTimeout(() => campo.current?.focus(), 0);
  const identificado = leido?.resultado === "IDENTIFICADO" ? leido : null;
  const zona = zonaElegida ?? identificado?.zona_propuesta?.id ?? "";
  const puedeConfirmar =
    identificado !== null &&
    enLinea &&
    zona !== "" &&
    (!identificado.requiere_confirmar_diferencia || confirmaDiferencia) &&
    !clasificar.isPending;

  async function consultar(l: Lectura) {
    setLectura(l);
    setLeido(null);
    setFalloLectura(null);
    setZonaElegida(null);
    setConfirmaDiferencia(false);
    setFalloClasificar(null);
    setHecho(null);
    setRetenido(null);
    setPesoGuardado(null);
    try {
      const r = await leerApi.mutateAsync({ codigo: l.codigo, hora_dispositivo: l.hora });
      setLeido(r);
      senalLectura(r.resultado === "IDENTIFICADO");
    } catch {
      senalLectura(false);
      setFalloLectura(FALLO_LECTURA);
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || !enLinea) return;
    void consultar({ codigo: limpio, clave: crypto.randomUUID(), hora: new Date().toISOString() });
  }

  async function confirmar() {
    if (!identificado?.bulto_id || !lectura || !puedeConfirmar) return;
    setFalloClasificar(null);
    try {
      const r = await clasificar.mutateAsync({
        bulto_id: identificado.bulto_id,
        zona_id: zona,
        confirma_diferencia: identificado.requiere_confirmar_diferencia && confirmaDiferencia,
        hora_dispositivo: lectura.hora,
        clave: lectura.clave,
      });
      setHecho(r);
      setLeido(null);
      setUltimas((u) =>
        [
          {
            clave: lectura.clave,
            guia: identificado.guia_lucg ?? "",
            bulto: identificado.codigo_mostrado ?? identificado.posicion ?? "",
            zona: r.zona.nombre,
          },
          ...u.filter((x) => x.clave !== lectura.clave),
        ].slice(0, MAX_ULTIMAS),
      );
      senalLectura(true);
    } catch (e) {
      senalLectura(false);
      setFalloClasificar(textoErrorBodega(e, FALLO_CLASIFICAR));
    } finally {
      enfocar();
    }
  }

  useEffect(() => {
    if (!pesoGuardado) return;
    // Radix devuelve el foco al botón en una tarea posterior al cierre del diálogo: este va después, al campo del código.
    const espera = setTimeout(() => campo.current?.focus(), 0);
    return () => clearTimeout(espera);
  }, [pesoGuardado]);

  /** La lectura se queda en pantalla con el peso que dejó la API; no se vuelve a leer, así no se pierde la zona. */
  function alGuardarPeso(mensaje: string, { peso_kg }: PesoCorregido) {
    setPesando(false);
    setPesoGuardado(mensaje);
    // El origen puede haber cambiado y la respuesta no lo dice: se muestra el peso sin él.
    setLeido((l) => l && { ...l, peso_kg, peso_origen: null });
  }

  // La cámara llama con el último `leer`; con un diálogo abierto se ignoran sus lecturas.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = (codigo) => {
      if (!retener && !pesando) leer(codigo);
    };
  });

  const textoAvance = hecho ? `${hecho.clasificados} de ${hecho.total_bultos} bultos clasificados` : undefined;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">Clasificar</h1>
        <p className="text-sm text-muted">Escanea cada bulto y confirma la zona donde queda en bodega.</p>
      </div>

      {!enLinea ? <Aviso tipo="alerta">{SIN_RED}</Aviso> : null}

      <form
        className="flex flex-col gap-3 md:flex-row md:items-end"
        onSubmit={(e) => {
          e.preventDefault();
          leer(texto);
          setTexto("");
          enfocar();
        }}
      >
        <div className="flex-1">
          <Campo
            ref={campo}
            etiqueta="Código del bulto o guía"
            ayuda="Escanea con el lector o escribe el código y pulsa Enter. Con el campo vacío, Enter confirma la zona."
            autoFocus
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={!enLinea}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => {
              // Enter con el campo vacío confirma la zona del bulto en pantalla (el botón «Leer» está deshabilitado y el
              // formulario no se enviaría); con un código, el formulario lo lee.
              if (e.key === "Enter" && texto.trim() === "") {
                e.preventDefault();
                void confirmar();
              }
            }}
          />
        </div>
        <div className="flex gap-3 md:pb-7">
          <Boton type="submit" variante="secundario" disabled={!enLinea || texto.trim() === ""}>
            Leer
          </Boton>
          <Boton variante="secundario" disabled={!enLinea} onClick={() => setCamara((c) => !c)}>
            {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
            {camara ? "Cerrar cámara" : "Usar cámara"}
          </Boton>
        </div>
      </form>

      {camara && enLinea ? <Camara textoProgreso={textoAvance} alLeer={(codigo) => leerDesdeCamara.current(codigo)} /> : null}

      <div aria-live="polite" className="flex flex-col gap-2">
        {falloLectura && lectura ? (
          <Aviso
            tipo="error"
            accion={
              <Boton variante="secundario" disabled={!enLinea} onClick={() => void consultar(lectura)}>
                Reintentar
              </Boton>
            }
          >
            {lectura.codigo}: {falloLectura}
          </Aviso>
        ) : null}
        {hecho ? (
          <Aviso tipo="ok">
            <span className="font-bold">Clasificado en {hecho.zona.nombre}.</span>
            <span className="block text-sm">
              Bulto: {textoEstadoOperativo(hecho.estado_bulto)} · Envío: {textoEstadoOperativo(hecho.estado_envio)}
            </span>
            <span className="block text-sm">{textoAvance}</span>
          </Aviso>
        ) : null}
        {retenido ? <Aviso tipo="ok">{retenido}</Aviso> : null}
        {pesoGuardado ? <Aviso tipo="ok">{pesoGuardado}</Aviso> : null}
        {leido && lectura ? (
          <TarjetaLectura
            leido={leido}
            codigo={lectura.codigo}
            zona={zona}
            alElegirZona={setZonaElegida}
            confirmaDiferencia={confirmaDiferencia}
            alConfirmarDiferencia={setConfirmaDiferencia}
            puedeConfirmar={puedeConfirmar}
            ocupado={clasificar.isPending}
            fallo={falloClasificar}
            puedeRetener={permisos.includes("envios.bloquear")}
            puedeImprimir={permisos.includes("etiquetas.imprimir")}
            alConfirmar={() => void confirmar()}
            alRetener={() => setRetener(true)}
            alCorregirPeso={() => {
              setPesoGuardado(null);
              setPesando(true);
            }}
          />
        ) : null}
      </div>

      <UltimasClasificaciones ultimas={ultimas} />

      {leido?.envio_id ? (
        <DialogoRetener
          envioId={leido.envio_id}
          abierto={retener}
          alCerrar={() => {
            setRetener(false);
            enfocar();
          }}
          alRetenido={(r) => {
            setRetener(false);
            setLeido(null);
            setRetenido(`Envío ${leido.guia_lucg ?? ""} retenido: ${r.retenidos} de ${r.total_bultos} bultos.`);
            enfocar();
          }}
        />
      ) : null}

      {pesando && leido?.envio_id ? (
        <DialogoCorregirPeso
          envio={{
            id: leido.envio_id,
            guia: leido.guia_lucg ?? "",
            peso: leido.peso_kg,
            origen: leido.peso_origen,
            bultos: leido.total_bultos,
          }}
          alCerrar={() => setPesando(false)}
          alGuardado={alGuardarPeso}
        />
      ) : null}
    </div>
  );
}

function TarjetaLectura({
  leido,
  codigo,
  zona,
  alElegirZona,
  confirmaDiferencia,
  alConfirmarDiferencia,
  puedeConfirmar,
  ocupado,
  fallo,
  puedeRetener,
  puedeImprimir,
  alConfirmar,
  alRetener,
  alCorregirPeso,
}: {
  leido: LecturaOut;
  codigo: string;
  zona: string;
  alElegirZona: (zona: string) => void;
  confirmaDiferencia: boolean;
  alConfirmarDiferencia: (v: boolean) => void;
  puedeConfirmar: boolean;
  ocupado: boolean;
  fallo: string | null;
  puedeRetener: boolean;
  puedeImprimir: boolean;
  alConfirmar: () => void;
  alRetener: () => void;
  alCorregirPeso: () => void;
}) {
  const enLinea = useEnLinea();
  const r = leido;
  const conBulto = r.resultado === "IDENTIFICADO" || r.resultado === "NO_CLASIFICABLE";
  // «Retener» lo ofrece la API (`retenible`); el permiso solo decide si se ve (la API responde 403 de todos modos).
  const botonRetener =
    conBulto && r.retenible && puedeRetener ? (
      <Boton variante="secundario" disabled={!enLinea} onClick={alRetener}>
        Retener
      </Boton>
    ) : null;
  // Lo ofrece la API (`puede_corregir_peso`): el peso es del envío completo y no agrega pasos a la clasificación.
  const botonPeso =
    conBulto && r.puede_corregir_peso && r.envio_id ? (
      <Boton
        variante="secundario"
        disabled={!enLinea}
        aria-label={TEXTOS_PESO.botonGuia(r.guia_lucg ?? "")}
        onClick={alCorregirPeso}
      >
        {TEXTOS_PESO.titulo}
      </Boton>
    ) : null;

  return (
    <Tarjeta className={`flex flex-col gap-3 border-l-4 ${BORDE[r.resultado]}`}>
      <p className="text-base font-bold text-ink">{TEXTO_RESULTADO_CLASIFICACION[r.resultado] ?? r.resultado}</p>
      {conBulto ? <DatosBulto leido={r} /> : null}

      {r.resultado === "IDENTIFICADO" ? (
        <>
          {r.elegido_por_guia ? (
            <Aviso tipo="alerta">
              {`Bulto ${r.posicion ?? ""} elegido por la guía: imprima la etiqueta LUCG para distinguir las cajas.`}
            </Aviso>
          ) : null}
          {r.requiere_confirmar_diferencia ? (
            <>
              <Aviso tipo="alerta">Este bulto tiene diferencia de recepción.</Aviso>
              <Casilla
                etiqueta="Confirmo que se clasifica con la diferencia"
                marcada={confirmaDiferencia}
                alCambiar={alConfirmarDiferencia}
                disabled={!enLinea}
              />
            </>
          ) : null}
          {r.aviso_envio_con_diferencia ? (
            <Aviso tipo="info">El envío tiene otro bulto con diferencia de recepción.</Aviso>
          ) : null}
          <SelectorZona zona={zona} alElegir={alElegirZona} />
          {fallo ? <Aviso tipo="error">{fallo}</Aviso> : null}
          <div className="flex flex-wrap gap-3">
            <Boton ocupado={ocupado} disabled={!puedeConfirmar} onClick={alConfirmar}>
              Confirmar zona
            </Boton>
            {botonRetener}
            {botonPeso}
          </div>
        </>
      ) : null}

      {r.resultado === "NO_CLASIFICABLE" && (botonRetener || botonPeso) ? (
        <div className="flex flex-wrap gap-3">
          {botonRetener}
          {botonPeso}
        </div>
      ) : null}

      {r.resultado === "LEER_CODIGO_BULTO" ? <p className="text-base text-ink">Lea el rótulo de la caja.</p> : null}

      {r.resultado === "NO_ENCONTRADO" ? <p className="text-sm text-muted">Código leído: {codigo}</p> : null}

      {r.resultado === "AMBIGUO" ? <Candidatos candidatos={r.candidatos} puedeImprimir={puedeImprimir} /> : null}
    </Tarjeta>
  );
}

function DatosBulto({ leido }: { leido: LecturaOut }) {
  return (
    <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
      <Dato etiqueta="Guía" valor={leido.guia_lucg ?? "—"} />
      <Dato etiqueta="Bulto" valor={leido.posicion ? `Bulto ${leido.posicion}` : (leido.codigo_mostrado ?? "—")} />
      <Dato etiqueta="Cuenta" valor={leido.cuenta ?? "—"} />
      <Dato etiqueta="Municipio" valor={leido.municipio ?? leido.municipio_codigo ?? "—"} />
      <Dato etiqueta="Estado del bulto" valor={leido.estado_bulto ? textoEstadoOperativo(leido.estado_bulto) : "—"} />
      <Dato etiqueta="Estado del envío" valor={leido.estado_envio ? textoEstadoOperativo(leido.estado_envio) : "—"} />
      <Dato etiqueta={TEXTOS_PESO.dato} valor={textoPesoEnvio(leido.peso_kg, leido.peso_origen)} />
    </dl>
  );
}

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

function SelectorZona({ zona, alElegir }: { zona: string; alElegir: (zona: string) => void }) {
  const zonas = useZonasBodega();
  if (zonas.isError) {
    return (
      <Aviso
        tipo="error"
        accion={
          <Boton variante="secundario" onClick={() => void zonas.refetch()}>
            Reintentar
          </Boton>
        }
      >
        No pudimos cargar las zonas.
      </Aviso>
    );
  }
  return (
    <Selector
      etiqueta="Zona"
      valor={zona}
      alCambiar={alElegir}
      disabled={zonas.isPending}
      ayuda={zonas.isPending ? "Cargando zonas…" : "La zona propuesta viene marcada; cámbiala si el bulto va a otra."}
      opciones={(zonas.data ?? []).map((z) => ({ valor: z.id, texto: z.nombre }))}
    />
  );
}

/**
 * AMBIGUO (D-02, D-04): la pantalla nunca elige el bulto. Si la API dice que un candidato admite la etiqueta LUCG (nunca
 * en IMILE), se ofrece imprimirla para leerla después; si no, hay que leer el rótulo de la caja.
 */
function Candidatos({ candidatos, puedeImprimir }: { candidatos: LecturaOut["candidatos"]; puedeImprimir: boolean }) {
  const conEtiqueta = puedeImprimir && candidatos.some((c) => c.admite_etiqueta);
  return (
    <div className="flex flex-col gap-2">
      <p className="text-base text-ink">
        {conEtiqueta ? "Imprima la etiqueta LUCG y léala." : "Lea el rótulo de la caja."}
      </p>
      <ul className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
        {candidatos.map((c) => (
          <li key={c.bulto_id} className="flex flex-col gap-2 px-3 py-2 md:flex-row md:items-center md:justify-between">
            <span className="text-base text-ink">
              <span className="font-bold">{c.guia_lucg}</span> · {c.cuenta}
              {c.posicion ? ` · bulto ${c.posicion}` : ""}
            </span>
            {puedeImprimir && c.admite_etiqueta ? (
              <BotonImprimir pedido={{ envio_id: c.envio_id, bulto_ids: [c.bulto_id], a_pedido: true }}>
                Imprimir etiqueta LUCG
                <span className="sr-only">
                  {" "}
                  {c.guia_lucg}
                  {c.posicion ? `, bulto ${c.posicion}` : ""}
                </span>
              </BotonImprimir>
            ) : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function UltimasClasificaciones({ ultimas }: { ultimas: Ultima[] }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="font-display text-xl font-bold text-navy-900">Últimas clasificaciones</h2>
      {ultimas.length === 0 ? (
        <p className="text-base text-muted">Aún no hay clasificaciones. Escanea el primer bulto.</p>
      ) : (
        <ul className="flex flex-col divide-y divide-line rounded-tarjeta border border-line bg-white">
          {ultimas.map((u) => (
            <li key={u.clave} className="flex items-center justify-between gap-3 px-3 py-2">
              <div className="flex flex-col">
                <span className="text-base font-bold text-ink">{u.guia}</span>
                <span className="text-sm text-muted">{u.bulto}</span>
              </div>
              <span className="text-base text-ink">{u.zona}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
