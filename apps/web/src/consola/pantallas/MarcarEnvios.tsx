import {
  AreaTexto,
  Aviso,
  Boton,
  Campo,
  Dialogo,
  DialogoConfirmacion,
  EstadoLista,
  Selector,
  Tabla,
  type ColumnaTabla,
} from "@lucg/ui";
import { Camera, CameraOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Camara } from "../lib/Camara";
import { PieFormulario } from "../lib/componentes";
import { useMotivosDevolucion } from "../lib/consultas";
import {
  TEXTOS_DEVOLVER,
  TEXTOS_LOTE,
  TEXTOS_MARCAR,
  textoErrorDevolucion,
  textoResultadoConsulta,
} from "../lib/textosDevolucion";
import { useEnLinea } from "../lib/useEnLinea";
import type { Fila, useListaPorMarcar } from "../lib/useListaPorMarcar";

// «Marcar envíos» (D-05; UI-SPEC, superficie 2): se leen o pegan guías, la API dice qué pasaría con cada una y se marcan
// juntas. El navegador solo separa el texto, recorta y quita repetidos exactos: el tope, los resultados y el motivo
// derivado son de la API (regla 5). La lista llega de `useListaPorMarcar`, que usa la pantalla.

const T = TEXTOS_MARCAR;

const separar = (texto: string) => [
  ...new Set(
    texto
      .split(/[\n\r,;\t]+/)
      .map((c) => c.trim())
      .filter(Boolean),
  ),
];

export function MarcarEnvios({ lista }: { lista: ReturnType<typeof useListaPorMarcar> }) {
  const { filas, motivo, observacion } = lista;
  const enLinea = useEnLinea();
  const campo = useRef<HTMLInputElement>(null);
  const [texto, setTexto] = useState("");
  const [camara, setCamara] = useState(false);
  const [pegando, setPegando] = useState(false);
  const [porConfirmar, setPorConfirmar] = useState<Parameters<typeof lista.marcar>[0] | null>(null);
  const [falta, setFalta] = useState<{ motivo?: string; observacion?: string }>({});
  const motivos = useMotivosDevolucion();
  const enfocar = () => campo.current?.focus();

  const consultados = filas.flatMap((f) => (f.estado === "consultado" ? [f.consultado] : []));
  const sePueden = consultados.filter((c) => c.resultado === "SE_PUEDE" && c.envio_id);
  // Ordenados: releer un código no cambia el cuerpo, ni por tanto la clave.
  const envios = [...new Set(sePueden.map((c) => c.envio_id!))].sort();
  const noSePueden = new Set(consultados.filter((c) => c.resultado !== "SE_PUEDE").map((c) => c.envio_id ?? c.codigo)).size;
  const sinMotivo = sePueden.some((c) => !c.motivo);
  const consultando = filas.some((f) => f.estado === "consultando");

  function leer(codigo: string) {
    const limpio = codigo.trim();
    // Con un diálogo abierto se ignoran las lecturas de la cámara.
    if (!limpio || !enLinea || pegando || porConfirmar) return;
    void lista.leer(limpio);
  }
  // La cámara llama siempre con el último `leer`.
  const leerDesdeCamara = useRef(leer);
  useEffect(() => {
    leerDesdeCamara.current = leer;
  });

  function pedirConfirmacion() {
    const elegido = sinMotivo ? motivos.data?.find((m) => m.codigo === motivo) : undefined;
    const nota = sinMotivo ? observacion.trim() || undefined : undefined;
    const faltan = {
      motivo: sinMotivo && !elegido ? TEXTOS_DEVOLVER.faltaMotivo : undefined,
      observacion: elegido?.exige_observacion && !nota ? TEXTOS_DEVOLVER.faltaObservacion : undefined,
    };
    setFalta(faltan);
    if (faltan.motivo || faltan.observacion) return;
    // El diálogo devuelve el foco a quien lo tenía al abrirse.
    enfocar();
    setPorConfirmar({ envios, motivo_codigo: elegido?.codigo, observacion: nota });
  }

  const columnas: ColumnaTabla<Fila>[] = [
    { clave: "codigo", titulo: T.columnas.codigo, celda: (f) => f.codigo },
    { clave: "guia", titulo: T.columnas.guia, celda: (f) => dato(f)?.guia ?? "—" },
    { clave: "cuenta", titulo: T.columnas.cuenta, celda: (f) => dato(f)?.cuenta ?? "—" },
    { clave: "bultos", titulo: T.columnas.bultos, numerica: true, celda: (f) => dato(f)?.bultos ?? "—" },
    { clave: "motivo", titulo: T.columnas.motivo, celda: (f) => dato(f)?.motivo ?? "—" },
    {
      clave: "resultado",
      titulo: T.columnas.resultado,
      celda: (f) => {
        if (f.estado === "consultando") return T.consultando;
        if (f.estado === "consultado") return textoResultadoConsulta(f.consultado);
        return (
          <span className="flex flex-col items-start gap-1">
            <span className="font-bold">{T.sinConsultar}</span>
            {f.fallo ? <span>{f.fallo}</span> : null}
            <Boton
              variante="secundario"
              disabled={!enLinea}
              aria-label={`${TEXTOS_LOTE.reintentar} ${f.codigo}`}
              onClick={() => {
                lista.reintentar(f.peticion);
                enfocar();
              }}
            >
              {TEXTOS_LOTE.reintentar}
            </Boton>
          </span>
        );
      },
    },
    {
      clave: "quitar",
      titulo: "",
      celda: (f) => (
        <Boton
          variante="fantasma"
          aria-label={TEXTOS_LOTE.nombreQuitar(f.codigo)}
          onClick={() => {
            lista.quitar(f.codigo);
            enfocar();
          }}
        >
          {T.quitar}
        </Boton>
      ),
    },
  ];
  const ultima = filas[0];

  return (
    <div className="flex flex-col gap-4">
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
            etiqueta={T.campo}
            ayuda={T.ayudaCampo}
            autoFocus
            autoComplete="off"
            spellCheck={false}
            maxLength={200}
            disabled={!enLinea}
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-3 md:pb-7">
          <Boton type="submit" variante="secundario" disabled={!enLinea || texto.trim() === ""}>
            {T.agregar}
          </Boton>
          <Boton variante="secundario" disabled={!enLinea} onClick={() => setCamara((c) => !c)}>
            {camara ? <CameraOff className="size-4" aria-hidden="true" /> : <Camera className="size-4" aria-hidden="true" />}
            {camara ? T.cerrarCamara : T.camara}
          </Boton>
          <Boton
            variante="secundario"
            disabled={!enLinea}
            onClick={() => {
              enfocar();
              setPegando(true);
            }}
          >
            {T.pegar}
          </Boton>
        </div>
      </form>

      {camara && enLinea ? <Camara alLeer={(codigo) => leerDesdeCamara.current(codigo)} /> : null}

      {lista.exito ? <Aviso tipo="ok">{lista.exito}</Aviso> : null}
      <p aria-live="polite" className="sr-only">
        {ultima?.estado === "consultado" ? `${ultima.codigo}: ${textoResultadoConsulta(ultima.consultado)}` : ""}
      </p>
      {filas.length === 0 ? (
        <EstadoLista estado="vacio" titulo={T.vacioTitulo} instruccion={T.vacioInstruccion} />
      ) : (
        <>
          {consultados.length > 0 ? <p className="text-base font-bold text-ink">{T.resumen(envios.length, noSePueden)}</p> : null}
          <Tabla etiqueta={T.etiquetaTabla} columnas={columnas} filas={filas} claveFila={(f) => f.codigo} />
        </>
      )}
      <p className="text-sm text-muted">{T.sinGuardar}</p>

      {sinMotivo ? (
        <div className="flex max-w-md flex-col gap-3">
          <Selector
            etiqueta={T.motivo}
            valor={motivo}
            alCambiar={lista.setMotivo}
            error={falta.motivo}
            opciones={(motivos.data ?? []).map((m) => ({ valor: m.codigo, texto: m.nombre }))}
          />
          {motivos.isError ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" onClick={() => void motivos.refetch()}>
                  {TEXTOS_LOTE.reintentar}
                </Boton>
              }
            >
              {T.motivosFallidos}
            </Aviso>
          ) : null}
          <AreaTexto
            etiqueta={T.observacion}
            maxLength={500}
            value={observacion}
            error={falta.observacion}
            onChange={(e) => lista.setObservacion(e.target.value)}
          />
        </div>
      ) : null}

      {lista.falloMarcar ? <Aviso tipo="error">{lista.falloMarcar}</Aviso> : null}
      <div>
        <Boton
          ocupado={lista.marcando}
          disabled={!enLinea || envios.length === 0 || consultando || lista.marcando}
          onClick={pedirConfirmacion}
        >
          {T.marcar}
        </Boton>
      </div>

      <DialogoPegar abierto={pegando} alCerrar={() => setPegando(false)} alPegar={lista.pegar} />
      <DialogoConfirmacion
        abierto={porConfirmar !== null}
        alCambiarAbierto={(a) => (a ? undefined : setPorConfirmar(null))}
        titulo={T.marcar}
        cuerpo={T.confirmacion(porConfirmar?.envios.length ?? envios.length)}
        textoVolver={TEXTOS_DEVOLVER.volver}
        textoConfirmar={T.marcar}
        variante="principal"
        alConfirmar={() => porConfirmar && lista.marcar(porConfirmar)}
      />
    </div>
  );
}

const dato = (f: Fila) => (f.estado === "consultado" ? f.consultado : undefined);

function DialogoPegar({
  abierto,
  alCerrar,
  alPegar,
}: {
  abierto: boolean;
  alCerrar: () => void;
  alPegar: (codigos: string[], sigueAbierto: () => boolean) => Promise<void>;
}) {
  const [texto, setTexto] = useState("");
  const [error, setError] = useState<string>();
  const [ocupado, setOcupado] = useState(false);
  // Cada apertura es un intento: cerrar descarta la respuesta que esté en camino.
  const intento = useRef(0);
  const codigos = separar(texto);

  function cerrar() {
    intento.current += 1;
    setTexto("");
    setError(undefined);
    setOcupado(false);
    alCerrar();
  }

  async function agregar() {
    const actual = intento.current;
    const sigueAbierto = () => intento.current === actual;
    setError(undefined);
    setOcupado(true);
    try {
      await alPegar(codigos, sigueAbierto);
      if (sigueAbierto()) cerrar();
    } catch (e) {
      if (!sigueAbierto()) return;
      setOcupado(false);
      setError(textoErrorDevolucion(e, T.falloConsulta));
    }
  }

  return (
    <Dialogo
      abierto={abierto}
      alCambiarAbierto={(a) => (a ? undefined : cerrar())}
      titulo={T.pegar}
      pie={
        <PieFormulario
          alCerrar={cerrar}
          alGuardar={() => void agregar()}
          habilitado={codigos.length > 0}
          ocupado={ocupado}
          textoGuardar={T.agregarPegadas}
          textoVolver={TEXTOS_DEVOLVER.volver}
        />
      }
    >
      <AreaTexto
        etiqueta={T.campoPegar}
        ayuda={T.ayudaPegar}
        rows={8}
        value={texto}
        error={error}
        onChange={(e) => setTexto(e.target.value)}
      />
    </Dialogo>
  );
}
