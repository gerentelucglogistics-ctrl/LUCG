import { Aviso, Boton, Campo, Casilla, EstadoLista, Tabla, Tarjeta, type ColumnaTabla } from "@lucg/ui";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Camara } from "../lib/Camara";
import { EstadoConsulta, LineaSinConexion } from "../lib/componentes";
import { useIntencion } from "../lib/clave";
import { useCierre, useLegalizar, useRetornar, type useHoja } from "../lib/consultas";
import { fechaHora, pesos } from "../lib/formato";
import { senalLectura } from "../lib/senal";
import { textoEstadoOperativo } from "../lib/textosBodega";
import {
  TEXTO_RESULTADO_RETORNO,
  TEXTOS_CIERRE,
  textoErrorRutas,
  textoRetornado,
  type ResultadoRetorno,
} from "../lib/textosRutas";
import { useEnLinea } from "../lib/useEnLinea";
import { DialogoFaltante, DialogoRegreso } from "./DialogosRutas";

// Cierre de la hoja de ruta en una sola sección (3.4: D-09, D-11..D-14, R34). Bodega escanea lo que vuelve, el
// coordinador confirma los faltantes, caja legaliza el recaudo y se registra el regreso del vehículo. Los conteos, la lista de sin resolver, el aviso del teléfono y qué pasa con cada retorno
// los decide la API (regla 5); la pantalla solo los muestra. Cada lectura lleva su clave, fijada al leer (regla 4).

type Hoja = NonNullable<ReturnType<typeof useHoja>["data"]>;
type Cierre = NonNullable<ReturnType<typeof useCierre>["data"]>;
type BultoCierre = Cierre["sin_resolver"][number];
type Retorno = Awaited<ReturnType<ReturnType<typeof useRetornar>["mutateAsync"]>>;
/** Lo leído con su `Idempotency-Key` y la hora del dispositivo: se fijan al leer y se reusan al reintentar (reglas 4 y 7). */
type Lectura = { codigo: string; clave: string; hora: string };

const SIN_RED = "Escanear el retorno necesita conexión. Las lecturas no se guardan sin red: espera a que vuelva.";
const FALLO_RETORNO = "No pudimos registrar el retorno. Revisa la conexión y toca «Reintentar».";

// Mapa estático para Tailwind: el color va solo en el borde izquierdo de 4 px (lucg-ui).
const BORDE: Record<Exclude<ResultadoRetorno, "RETORNADO">, string> = {
  YA_RETORNADO: "border-l-estado-info",
  DE_OTRA_HOJA: "border-l-estado-alerta",
  AMBIGUO: "border-l-estado-alerta",
  LEER_CODIGO_BULTO: "border-l-estado-alerta",
  ENTREGADO: "border-l-estado-error",
  NO_RETORNABLE: "border-l-estado-error",
  NO_ENCONTRADO: "border-l-estado-error",
};

/** `HH:MM` en hora de Bogotá. */
function hora(iso: string): string {
  return fechaHora(iso).slice(11);
}

export function CierreRuta({ hoja, permisos }: { hoja: Hoja; permisos: string[] }) {
  const consulta = useCierre(hoja.id);
  return (
    <section className="flex flex-col gap-4" aria-labelledby="titulo-cierre">
      <h2 id="titulo-cierre" className="font-display text-xl font-bold text-navy-900">
        Cierre de ruta
      </h2>
      <EstadoConsulta consulta={consulta} queCargar="el cierre de la hoja" forma="tarjetas">
        {(cierre) => <ContenidoCierre hoja={hoja} cierre={cierre} permisos={permisos} />}
      </EstadoConsulta>
    </section>
  );
}

function ContenidoCierre({ hoja, cierre, permisos }: { hoja: Hoja; cierre: Cierre; permisos: string[] }) {
  const enCurso = hoja.estado === "EN_CURSO";
  const cerrada = hoja.estado === "CERRADA";
  // Con la hoja CERRADA se leyó un retorno: el lector sigue montado para mostrar su resultado aunque ya no queden
  // faltantes (al volver el último, la API deja de listarlo).
  const [leidoCerrada, setLeidoCerrada] = useState(false);
  // Con la hoja CERRADA solo vuelve a bodega lo que quedó FALTANTE (la API lo vuelve a comprobar).
  const conLector = enCurso || (cerrada && (cierre.faltantes.length > 0 || leidoCerrada));
  // `?? []`: la web y la API se despliegan por separado.
  const siniestrados = cierre.siniestrados ?? [];

  return (
    <div className="flex flex-col gap-4">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Dato etiqueta="Entregados" valor={String(cierre.entregados.length)} />
        <Dato etiqueta="Retornados" valor={String(cierre.retornados.length)} />
        <Dato etiqueta="Sin resolver" valor={String(cierre.sin_resolver.length)} />
        <Dato etiqueta="Faltantes" valor={String(cierre.faltantes.length)} />
        {siniestrados.length > 0 ? <Dato etiqueta="Siniestrados" valor={String(siniestrados.length)} /> : null}
      </dl>
      {enCurso ? <AvisoTelefono telefono={cierre.telefono} sinResolver={cierre.sin_resolver.length} /> : null}
      {conLector ? <EscanearRetorno hojaId={hoja.id} alLeer={() => setLeidoCerrada(cerrada)} /> : null}
      <SinResolver
        hojaId={hoja.id}
        bultos={cierre.sin_resolver}
        puedeFaltante={enCurso && permisos.includes("hojas_ruta.faltante")}
      />
      {cierre.faltantes.length > 0 ? (
        <ListaBultos titulo="Faltantes" etiqueta="Bultos faltantes" bultos={cierre.faltantes} />
      ) : null}
      {siniestrados.length > 0 ? (
        <ListaBultos titulo="Siniestrados" etiqueta="Bultos siniestrados" bultos={siniestrados} />
      ) : null}
      {enCurso && cierre.asignados_sin_recoger.length > 0 ? (
        <ListaBultos
          titulo={TEXTOS_CIERRE.seDesasignan}
          etiqueta="Bultos asignados sin recoger"
          bultos={cierre.asignados_sin_recoger}
        />
      ) : null}
      {/* D-13, D-14: el recaudo pendiente se legaliza también con la hoja CERRADA; sin `recaudo.ver` la API no lo manda. */}
      {/* Montada aunque la lista quede vacía: tras legalizar todo, la API ya no manda recaudo y la confirmación debe seguir. */}
      {conLegalizacion(permisos) && cierre.recaudo ? (
        <RecaudoALegalizar hojaId={hoja.id} recaudo={cierre.recaudo} total={cierre.recaudo_total ?? null} />
      ) : null}
      <Regreso hoja={hoja} cierre={cierre} />
    </div>
  );
}

const conLegalizacion = (permisos: string[]) =>
  permisos.includes("recaudo.ver") && permisos.includes("hojas_ruta.legalizar");

function Dato({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-sm text-muted">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

/**
 * Lo que el teléfono del repartidor reportó sin subir (D-11): antes de escanear o de marcar un faltante conviene que
 * suba su cola. La API dice si hay aviso; sin aviso y con bultos sin resolver se muestra la última sincronización.
 */
function AvisoTelefono({ telefono, sinResolver }: { telefono: Cierre["telefono"]; sinResolver: number }) {
  if (!telefono) return null;
  const ultima = telefono.ultima_sincronizacion_en;
  if (telefono.aviso === "ITEMS_SIN_SUBIR") {
    return (
      <Aviso tipo="alerta">
        <p>{TEXTOS_CIERRE.telefonoSinSubir(telefono.pendientes_reportados ?? 0, ultima ? hora(ultima) : "—")}</p>
        <p>{TEXTOS_CIERRE.instruccionTelefono}</p>
      </Aviso>
    );
  }
  if (sinResolver === 0) return null;
  return (
    <Aviso tipo="info">
      <p>{ultima ? TEXTOS_CIERRE.sinSincronizar(hora(ultima)) : TEXTOS_CIERRE.telefonoNunca}</p>
      <p>{TEXTOS_CIERRE.instruccionTelefono}</p>
    </Aviso>
  );
}

// --- escaneo del retorno ---

function EscanearRetorno({ hojaId, alLeer }: { hojaId: string; alLeer: () => void }) {
  const enLinea = useEnLinea();
  const retornar = useRetornar(hojaId);
  const campo = useRef<HTMLInputElement>(null);
  // Clave de la lectura en pantalla: una respuesta tardía de una lectura anterior no pisa la nueva.
  const actual = useRef<string | null>(null);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  const [lectura, setLectura] = useState<Lectura | null>(null);
  const [respuesta, setRespuesta] = useState<Retorno | null>(null);
  const [fallo, setFallo] = useState<string | null>(null);

  const enfocar = () => setTimeout(() => campo.current?.focus(), 0);

  async function enviar(l: Lectura) {
    alLeer();
    actual.current = l.clave;
    setLectura(l);
    setRespuesta(null);
    setFallo(null);
    try {
      const r = await retornar.mutateAsync({ codigo: l.codigo, hora_dispositivo: l.hora, clave: l.clave });
      // IN-07: solo la lectura en pantalla suena o vibra; una respuesta tardía de otra no confunde al operador.
      if (actual.current === l.clave) {
        senalLectura(r.resultado === "RETORNADO");
        setRespuesta(r);
      }
    } catch (e) {
      if (actual.current === l.clave) {
        senalLectura(false);
        setFallo(textoErrorRutas(e, FALLO_RETORNO));
      }
    } finally {
      enfocar();
    }
  }

  function leer(codigo: string) {
    const limpio = codigo.trim();
    if (!limpio || !enLinea) return;
    void enviar({ codigo: limpio, clave: crypto.randomUUID(), hora: new Date().toISOString() });
  }

  // La cámara llama siempre con el último `leer`.
  const leerDesdeCamara = useRef<(codigo: string) => void>(() => undefined);
  useEffect(() => {
    leerDesdeCamara.current = leer;
  });

  return (
    <div className="flex flex-col gap-4">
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
            etiqueta="Bulto que vuelve"
            ayuda="Escanea cada bulto que vuelve a bodega con el lector o escribe el código y pulsa Enter."
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={!enLinea}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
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

      {camara && enLinea ? <Camara alLeer={(codigo) => leerDesdeCamara.current(codigo)} /> : null}

      <div aria-live="polite" className="flex flex-col gap-2">
        {fallo && lectura ? (
          <Aviso
            tipo="error"
            accion={
              <Boton
                variante="secundario"
                ocupado={retornar.isPending}
                disabled={!enLinea || retornar.isPending}
                onClick={() => void enviar(lectura)}
              >
                Reintentar
              </Boton>
            }
          >
            {lectura.codigo}: {fallo}
          </Aviso>
        ) : null}
        {respuesta && lectura ? <TarjetaRetorno r={respuesta} codigo={lectura.codigo} /> : null}
      </div>
    </div>
  );
}

function TarjetaRetorno({ r, codigo }: { r: Retorno; codigo: string }) {
  const [borde, titulo] =
    r.resultado === "RETORNADO"
      ? [
          r.decision_automatica ? "border-l-estado-ok" : "border-l-estado-alerta",
          textoRetornado(r.decision_automatica, r.motivo_sin_decision),
        ]
      : [BORDE[r.resultado], TEXTO_RESULTADO_RETORNO[r.resultado]];
  return (
    <Tarjeta className={`flex flex-col gap-2 border-l-4 ${borde}`}>
      <p className="text-base font-bold text-ink">{titulo}</p>
      <p className="text-sm text-muted">
        {r.codigo_mostrado ? `Bulto ${r.codigo_mostrado}` : `Código leído: ${codigo}`}
        {r.estado_bulto ? ` · ${textoEstadoOperativo(r.estado_bulto)}` : ""}
      </p>
      {r.aviso_telefono === "ITEMS_SIN_SUBIR" ? (
        <Aviso tipo="alerta">{`El teléfono tiene registros sin subir. ${TEXTOS_CIERRE.instruccionTelefono}`}</Aviso>
      ) : null}
    </Tarjeta>
  );
}

// --- sin resolver y faltantes ---

function columnasBulto(): ColumnaTabla<BultoCierre>[] {
  return [
    { clave: "guia", titulo: "Guía", celda: (b) => b.guia },
    { clave: "bulto", titulo: "Bulto", celda: (b) => `${b.codigo_mostrado} · ${b.posicion}` },
    { clave: "estado", titulo: "Estado", celda: (b) => textoEstadoOperativo(b.estado) },
  ];
}

function ListaBultos({ titulo, etiqueta, bultos }: { titulo: string; etiqueta: string; bultos: BultoCierre[] }) {
  return (
    <div className="flex flex-col gap-2">
      <h3 className="font-display text-base font-bold text-navy-900">{`${titulo} (${bultos.length})`}</h3>
      <Tabla etiqueta={etiqueta} columnas={columnasBulto()} filas={bultos} claveFila={(b) => b.bulto_id} />
    </div>
  );
}

function SinResolver({ hojaId, bultos, puedeFaltante }: { hojaId: string; bultos: BultoCierre[]; puedeFaltante: boolean }) {
  const enLinea = useEnLinea();
  const [marcando, setMarcando] = useState<BultoCierre | null>(null);

  const columnas: ColumnaTabla<BultoCierre>[] = [
    ...columnasBulto(),
    ...(puedeFaltante
      ? [
          {
            clave: "accion",
            titulo: "Acción",
            celda: (b: BultoCierre) => (
              <Boton variante="secundario" disabled={!enLinea} onClick={() => setMarcando(b)}>
                Marcar faltante
                <span className="sr-only"> {b.codigo_mostrado}</span>
              </Boton>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="flex flex-col gap-2">
      <h3 className="font-display text-base font-bold text-navy-900">{`Sin resolver (${bultos.length})`}</h3>
      {bultos.length === 0 ? (
        <EstadoLista
          estado="vacio"
          titulo="No hay bultos sin resolver"
          instruccion="Cada bulto de la hoja está entregado, retornado, confirmado como faltante o declarado siniestrado."
        />
      ) : (
        <>
          <LineaSinConexion />
          <Tabla etiqueta="Bultos sin resolver" columnas={columnas} filas={bultos} claveFila={(b) => b.bulto_id} />
        </>
      )}
      {marcando ? (
        <DialogoFaltante hojaId={hojaId} bulto={marcando} abierto alCerrar={() => setMarcando(null)} />
      ) : null}
    </div>
  );
}

// --- legalización del recaudo (D-13, D-14) ---

type FilaRecaudo = NonNullable<Cierre["recaudo"]>[number];
type Legalizacion = Awaited<ReturnType<ReturnType<typeof useLegalizar>["mutateAsync"]>>;

const TEXTO_NO_LEGALIZADO: Record<string, string> = {
  YA_LEGALIZADO: "ya estaba legalizado",
  NO_ES_DE_ESTA_HOJA: "no se cobró en esta hoja",
};

/**
 * Quien recibe el efectivo desmarca lo que no recibió (todo va marcado por defecto). Lo no marcado sigue en poder del
 * repartidor; las sumas son solo de lo que se ve en pantalla y la API responde cuánto quedó legalizado y en poder.
 */
function RecaudoALegalizar({ hojaId, recaudo, total }: { hojaId: string; recaudo: FilaRecaudo[]; total: string | null }) {
  const enLinea = useEnLinea();
  const intencion = useIntencion();
  const legalizar = useLegalizar(hojaId);
  const [desmarcados, setDesmarcados] = useState<ReadonlySet<string>>(new Set());
  const [ocupado, setOcupado] = useState(false);
  const [fallo, setFallo] = useState<unknown>(null);
  const [hecho, setHecho] = useState<{ r: Legalizacion; guias: Record<string, string> } | null>(null);

  const marcados = recaudo.filter((f) => !desmarcados.has(f.envio_id));
  const suma = (filas: FilaRecaudo[]) => filas.reduce((s, f) => s + Number(f.valor), 0);
  const aLegalizar = suma(marcados);
  const queda = suma(recaudo) - aLegalizar;

  function alternar(envioId: string, marcada: boolean) {
    setDesmarcados((t) => {
      const nuevo = new Set(t);
      if (marcada) nuevo.delete(envioId);
      else nuevo.add(envioId);
      return nuevo;
    });
  }

  async function guardar() {
    setOcupado(true);
    setFallo(null);
    setHecho(null);
    try {
      const cuerpo = { envios: marcados.map((f) => f.envio_id).sort() };
      const { clave } = intencion(cuerpo);
      const r = await legalizar.mutateAsync({ ...cuerpo, clave });
      // La sección sigue montada: volver a legalizar los mismos envíos es otra intención.
      intencion.olvidar(clave);
      setHecho({ r, guias: Object.fromEntries(recaudo.map((f) => [f.envio_id, f.guia])) });
    } catch (e) {
      setFallo(e);
    } finally {
      setOcupado(false);
    }
  }

  const columnas: ColumnaTabla<FilaRecaudo>[] = [
    {
      clave: "marca",
      titulo: "Recibido",
      celda: (f) => (
        <Casilla
          etiqueta={`Recibido ${f.guia}`}
          marcada={!desmarcados.has(f.envio_id)}
          alCambiar={(m) => alternar(f.envio_id, m)}
        />
      ),
    },
    { clave: "guia", titulo: "Guía", celda: (f) => f.guia },
    { clave: "valor", titulo: "Valor cobrado", numerica: true, celda: (f) => pesos(f.valor) },
  ];

  // Nada por legalizar: la sección solo aparece para confirmar lo que se acaba de legalizar.
  if (recaudo.length === 0 && !hecho) return null;
  const pendiente = recaudo.length > 0;

  return (
    <div className="flex flex-col gap-3">
      <h3 className="font-display text-base font-bold text-navy-900">Recaudo a legalizar</h3>
      {pendiente ? (
        <>
          <Tabla etiqueta="Recaudo a legalizar" columnas={columnas} filas={recaudo} claveFila={(f) => f.envio_id} />
          <dl className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            {total != null ? <Dato etiqueta="Total cobrado en la hoja" valor={pesos(total)} /> : null}
            <Dato etiqueta="Total a legalizar" valor={pesos(aLegalizar)} />
            {queda > 0 ? <Dato etiqueta="Queda en poder del repartidor" valor={pesos(queda)} /> : null}
          </dl>
          <div>
            <Boton
              ocupado={ocupado}
              disabled={!enLinea || ocupado || marcados.length === 0}
              onClick={() => void guardar()}
            >
              Legalizar
            </Boton>
          </div>
          <LineaSinConexion />
        </>
      ) : null}
      <div aria-live="polite" className="flex flex-col gap-2">
        {hecho ? (
          <Aviso tipo="ok">
            {`Legalizado: ${pesos(hecho.r.total_legalizado)}. Queda en poder del repartidor por esta hoja: ${pesos(hecho.r.en_poder_restante)}.`}
          </Aviso>
        ) : null}
        {hecho?.r.resultados
          .filter((x) => x.resultado !== "LEGALIZADO")
          .map((x) => (
            <Aviso key={x.envio_id} tipo="alerta">
              {`${hecho.guias[x.envio_id] ?? x.envio_id}: ${TEXTO_NO_LEGALIZADO[x.resultado] ?? x.resultado}.`}
            </Aviso>
          ))}
        {fallo !== null ? (
          <Aviso tipo="error">
            {textoErrorRutas(fallo, "No pudimos legalizar el recaudo. Revisa la conexión e inténtalo de nuevo.")}
          </Aviso>
        ) : null}
      </div>
    </div>
  );
}

// --- regreso del vehículo (D-12, R34) ---

function Regreso({ hoja, cierre }: { hoja: Hoja; cierre: Cierre }) {
  const enLinea = useEnLinea();
  const [abierto, setAbierto] = useState(false);

  const pendientes = cierre.sin_resolver.length;
  // El diálogo queda fuera de las dos ramas: al registrar el regreso la hoja pasa a CERRADA y el diálogo debe seguir
  // montado para mostrar la confirmación.
  return (
    <div className="flex flex-col gap-2">
      {hoja.estado === "CERRADA" ? (
        <HojaCerrada hoja={hoja} />
      ) : (
        <>
          <h3 className="font-display text-base font-bold text-navy-900">Regreso del vehículo</h3>
          {pendientes > 0 ? <p className="text-base text-ink">{TEXTOS_CIERRE.faltanPorResolver(pendientes)}</p> : null}
          <div>
            {/* La API dice si la hoja se puede cerrar (regla 5) y lo vuelve a exigir al registrar. */}
            <Boton disabled={!cierre.puede_cerrar || !enLinea} onClick={() => setAbierto(true)}>
              Registrar regreso
            </Boton>
          </div>
        </>
      )}
      <DialogoRegreso
        hoja={hoja}
        sinRecoger={cierre.asignados_sin_recoger.length}
        abierto={abierto}
        alCerrar={() => setAbierto(false)}
      />
    </div>
  );
}

function HojaCerrada({ hoja }: { hoja: Hoja }) {
  const detalle = [
    hoja.regreso_recibido_por_nombre ? `Recibió ${hoja.regreso_recibido_por_nombre}` : null,
    hoja.regreso_en ? fechaHora(hoja.regreso_en) : null,
    hoja.regreso_km != null ? `${hoja.regreso_km} km` : null,
  ].filter(Boolean);
  return (
    <Aviso tipo="info">
      <p className="font-bold">Hoja cerrada</p>
      {detalle.length > 0 ? <p>{detalle.join(" · ")}</p> : null}
    </Aviso>
  );
}
