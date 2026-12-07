import { Aviso, AreaTexto, Boton, Campo, Casilla, Dialogo, EstadoLista, Selector, Tabla, type ColumnaTabla } from "@lucg/ui";
import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router-dom";
import {
  useCorregirTarifa,
  useCrearRepartidor,
  useCrearTarifa,
  useEditarRepartidor,
  useMunicipios,
  useRepartidores,
  useTarifas,
  type TipoDocumento,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { MIN_MOTIVO, TEXTO_TIPO_DOCUMENTO, textoTipoDocumento } from "../lib/etiquetas";
import { pesos } from "../lib/formato";
import { useEnLinea } from "../lib/useEnLinea";

const SIN_CONEXION_LINEA = "Las acciones no están disponibles sin conexión.";
const SIN_DATOS = "Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.";
const SIN_DOCUMENTO = "sin-documento";
const TODOS_MUNICIPIOS = "todos";
const TIPOS = Object.keys(TEXTO_TIPO_DOCUMENTO) as TipoDocumento[];
const ENLACE =
  "font-bold text-navy-900 underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco";

type Repartidor = NonNullable<ReturnType<typeof useRepartidores>["data"]>[number];
type Tarifa = NonNullable<ReturnType<typeof useTarifas>["data"]>[number];
type CambiosRepartidor = Parameters<ReturnType<typeof useEditarRepartidor>["mutate"]>[0]["cambios"];

/** Los errores de la API (409, 422) llegan con su `detail` pensado para la persona; la web no los reinterpreta. */
function textoFallo(e: unknown): string {
  if (e instanceof ErrorApi && e.detalle) return e.detalle;
  return "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";
}

/** Valida solo la forma (número con hasta dos decimales) y lo deja como texto con dos decimales; el negocio es de la API. */
function aDecimal(texto: string): string | null {
  const limpio = texto.trim().replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(limpio)) return null;
  const [entero, decimales = ""] = limpio.split(".");
  return entero + "." + decimales.padEnd(2, "0");
}

function PieFormulario({
  alCerrar,
  alGuardar,
  habilitado,
  ocupado,
  textoGuardar,
}: {
  alCerrar: () => void;
  alGuardar: () => void;
  habilitado: boolean;
  ocupado: boolean;
  textoGuardar: string;
}) {
  const enLinea = useEnLinea();
  return (
    <>
      <Boton variante="secundario" onClick={alCerrar}>
        Cancelar
      </Boton>
      <Boton ocupado={ocupado} disabled={!habilitado || !enLinea || ocupado} onClick={alGuardar}>
        {textoGuardar}
      </Boton>
    </>
  );
}

function LineaSinConexion() {
  return useEnLinea() ? null : <p className="text-sm text-ink">{SIN_CONEXION_LINEA}</p>;
}

function DialogoRepartidor({
  repartidor,
  alCerrar,
  alGuardado,
}: {
  repartidor: Repartidor | null;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  const crear = useCrearRepartidor();
  const editar = useEditarRepartidor();
  const [nombre, setNombre] = useState(repartidor?.nombre ?? "");
  const [tipo, setTipo] = useState<string>(repartidor?.tipo_documento ?? SIN_DOCUMENTO);
  const [numero, setNumero] = useState(repartidor?.numero_documento ?? "");
  const [activo, setActivo] = useState(repartidor?.activo ?? true);
  const mutacion = repartidor ? editar : crear;
  const conDocumento = tipo !== SIN_DOCUMENTO;
  const nombreLimpio = nombre.trim();
  const numeroLimpio = numero.trim();
  const valido = nombreLimpio !== "" && (conDocumento ? numeroLimpio !== "" : numeroLimpio === "");

  function guardar() {
    const documento = conDocumento
      ? { tipo_documento: tipo as TipoDocumento, numero_documento: numeroLimpio }
      : {};
    if (!repartidor) {
      crear.mutate(
        { nombre: nombreLimpio, activo, ...documento },
        { onSuccess: () => alGuardado("Repartidor creado.") },
      );
      return;
    }
    // PATCH solo con lo que cambió.
    const cambios: CambiosRepartidor = {};
    if (nombreLimpio !== repartidor.nombre) cambios.nombre = nombreLimpio;
    if (activo !== repartidor.activo) cambios.activo = activo;
    if (conDocumento && (tipo !== repartidor.tipo_documento || numeroLimpio !== repartidor.numero_documento)) {
      Object.assign(cambios, documento);
    }
    if (Object.keys(cambios).length === 0) return alCerrar();
    editar.mutate({ id: repartidor.id, cambios }, { onSuccess: () => alGuardado("Repartidor actualizado.") });
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo={repartidor ? "Editar repartidor" : "Nuevo repartidor"}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={valido}
          ocupado={mutacion.isPending}
          textoGuardar="Guardar"
        />
      }
    >
      <Campo etiqueta="Nombre" value={nombre} onChange={(e) => setNombre(e.target.value)} />
      <Selector
        etiqueta="Tipo de documento"
        valor={tipo}
        alCambiar={setTipo}
        opciones={[
          { valor: SIN_DOCUMENTO, texto: "Sin documento" },
          ...TIPOS.map((t) => ({ valor: t, texto: textoTipoDocumento(t) })),
        ]}
      />
      <Campo
        etiqueta="Número de documento"
        value={numero}
        onChange={(e) => setNumero(e.target.value)}
        disabled={!conDocumento}
        ayuda={conDocumento ? undefined : "Elige un tipo de documento para escribir el número."}
      />
      <Casilla etiqueta="Activo" marcada={activo} alCambiar={setActivo} />
      <LineaSinConexion />
      {mutacion.isError ? <Aviso tipo="error">{textoFallo(mutacion.error)}</Aviso> : null}
    </Dialogo>
  );
}

/** Repartidores de LUCG (D-01.6): la lista completa que entrega la API, con alta y edición. */
export function ListaRepartidores() {
  const enLinea = useEnLinea();
  const consulta = useRepartidores();
  const [dialogo, setDialogo] = useState<{ repartidor: Repartidor | null } | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const d = consulta.data;

  const columnas: ColumnaTabla<Repartidor>[] = [
    {
      clave: "nombre",
      titulo: "Nombre",
      celda: (r) => (
        <Link to={"/consola/repartidores/" + r.id} className={ENLACE}>
          {r.nombre}
        </Link>
      ),
    },
    {
      clave: "documento",
      titulo: "Documento",
      celda: (r) =>
        r.sin_documento || !r.tipo_documento ? (
          <span className="inline-flex h-6 items-center rounded-full bg-estado-alerta-fondo px-2 text-sm font-bold text-ink">
            sin documento
          </span>
        ) : (
          r.tipo_documento + " " + (r.numero_documento ?? "")
        ),
    },
    { clave: "activo", titulo: "Estado", celda: (r) => (r.activo ? "Activo" : "Inactivo") },
    {
      clave: "acciones",
      titulo: "Acciones",
      celda: (r) => (
        <Boton
          variante="secundario"
          disabled={!enLinea}
          aria-label={"Editar " + r.nombre}
          onClick={() => {
            setExito(null);
            setDialogo({ repartidor: r });
          }}
        >
          Editar
        </Boton>
      ),
    },
  ];

  let cuerpo: ReactNode;
  if (!enLinea && !d) cuerpo = <EstadoLista estado="sin-conexion" mensaje={SIN_DATOS} />;
  else if (consulta.isError) {
    cuerpo = (
      <EstadoLista
        estado="error"
        mensaje="No pudimos cargar los repartidores. Revisa la conexión y toca «Reintentar»."
        alReintentar={() => void consulta.refetch()}
      />
    );
  } else if (!d) cuerpo = <EstadoLista estado="cargando" forma="tabla" />;
  else if (d.length === 0) {
    cuerpo = (
      <EstadoLista
        estado="vacio"
        titulo="Aún no hay repartidores"
        instruccion="Crea el primer repartidor para poder confirmar equivalencias y cargar sus tarifas."
      />
    );
  } else cuerpo = <Tabla etiqueta="Repartidores" columnas={columnas} filas={d} claveFila={(r) => r.id} />;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Repartidores</h1>
        <Boton
          disabled={!enLinea}
          onClick={() => {
            setExito(null);
            setDialogo({ repartidor: null });
          }}
        >
          Nuevo repartidor
        </Boton>
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_CONEXION_LINEA}</p> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      {cuerpo}
      {dialogo ? (
        <DialogoRepartidor
          repartidor={dialogo.repartidor}
          alCerrar={() => setDialogo(null)}
          alGuardado={(t) => {
            setExito(t);
            setDialogo(null);
          }}
        />
      ) : null}
    </div>
  );
}

function DialogoNuevaTarifa({
  repartidorId,
  alCerrar,
  alGuardado,
}: {
  repartidorId: string;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  const crear = useCrearTarifa(repartidorId);
  const municipios = useMunicipios();
  const [valor, setValor] = useState("");
  const [desde, setDesde] = useState("");
  const [hasta, setHasta] = useState("");
  const [municipio, setMunicipio] = useState(TODOS_MUNICIPIOS);
  const [motivo, setMotivo] = useState("");
  const decimal = aDecimal(valor);
  const motivoLimpio = motivo.trim();
  // El motivo es opcional: solo lo exige la API si la tarifa cambia cargos ya generados.
  const valido = decimal !== null && desde !== "" && (motivoLimpio === "" || motivoLimpio.length >= MIN_MOTIVO);

  function guardar() {
    if (decimal === null) return;
    crear.mutate(
      {
        valor: decimal,
        vigente_desde: desde,
        vigente_hasta: hasta === "" ? null : hasta,
        municipio_codigo: municipio === TODOS_MUNICIPIOS ? null : municipio,
        motivo: motivoLimpio === "" ? undefined : motivoLimpio,
      },
      { onSuccess: () => alGuardado("Tarifa creada. Los cargos se generan en unos segundos.") },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo="Nueva tarifa"
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={valido}
          ocupado={crear.isPending}
          textoGuardar="Guardar tarifa"
        />
      }
    >
      <Campo
        etiqueta="Valor por entrega (COP)"
        inputMode="decimal"
        value={valor}
        onChange={(e) => setValor(e.target.value)}
        error={valor !== "" && decimal === null ? "Escribe un número con hasta dos decimales." : undefined}
      />
      <Campo etiqueta="Vigente desde" type="date" value={desde} onChange={(e) => setDesde(e.target.value)} />
      <Campo
        etiqueta="Vigente hasta (opcional)"
        type="date"
        value={hasta}
        onChange={(e) => setHasta(e.target.value)}
      />
      <Selector
        etiqueta="Municipio"
        valor={municipio}
        alCambiar={setMunicipio}
        opciones={[
          { valor: TODOS_MUNICIPIOS, texto: "Todos" },
          ...(municipios.data ?? []).filter((m) => m.activo).map((m) => ({ valor: m.codigo, texto: m.nombre })),
        ]}
      />
      <AreaTexto
        etiqueta="Motivo (opcional)"
        ayuda={"Solo si la tarifa cambia cargos ya generados. Si lo escribes, al menos " + MIN_MOTIVO + " caracteres."}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      <LineaSinConexion />
      {crear.isError ? <Aviso tipo="error">{textoFallo(crear.error)}</Aviso> : null}
    </Dialogo>
  );
}

function DialogoCorregirTarifa({
  repartidorId,
  tarifa,
  alCerrar,
  alGuardado,
}: {
  repartidorId: string;
  tarifa: Tarifa;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  const corregir = useCorregirTarifa(repartidorId);
  const [valor, setValor] = useState(String(tarifa.valor));
  const [hasta, setHasta] = useState(tarifa.vigente_hasta ?? "");
  const [motivo, setMotivo] = useState("");
  const decimal = aDecimal(valor);
  const valido = decimal !== null && motivo.trim().length >= MIN_MOTIVO;

  function guardar() {
    if (decimal === null) return;
    corregir.mutate(
      {
        id: tarifa.id,
        valor: decimal,
        vigenteHasta: hasta !== "" && hasta !== tarifa.vigente_hasta ? hasta : undefined,
        motivo: motivo.trim(),
      },
      { onSuccess: () => alGuardado("Tarifa corregida. Los cargos se regeneran en unos segundos.") },
    );
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo="Corregir tarifa"
      descripcion="Si ya hay cargos generados con esta tarifa, se reversan y se generan de nuevo."
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={valido}
          ocupado={corregir.isPending}
          textoGuardar="Corregir tarifa"
        />
      }
    >
      <Campo
        etiqueta="Valor por entrega (COP)"
        inputMode="decimal"
        value={valor}
        onChange={(e) => setValor(e.target.value)}
        error={valor !== "" && decimal === null ? "Escribe un número con hasta dos decimales." : undefined}
      />
      <Campo etiqueta="Vigente hasta" type="date" value={hasta} onChange={(e) => setHasta(e.target.value)} />
      <AreaTexto
        etiqueta="Motivo"
        ayuda={"Escribe al menos " + MIN_MOTIVO + " caracteres."}
        value={motivo}
        onChange={(e) => setMotivo(e.target.value)}
      />
      <LineaSinConexion />
      {corregir.isError ? <Aviso tipo="error">{textoFallo(corregir.error)}</Aviso> : null}
    </Dialogo>
  );
}

/** Tarifas de un repartidor con vigencia y municipio opcional (D-01.6). Las fechas de vigencia son días de calendario. */
export function TarifasRepartidor() {
  const { id = "" } = useParams();
  const enLinea = useEnLinea();
  const repartidores = useRepartidores();
  const consulta = useTarifas(id);
  const municipios = useMunicipios();
  const [dialogo, setDialogo] = useState<{ tarifa: Tarifa | null } | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const repartidor = repartidores.data?.find((r) => r.id === id);
  const nombresMunicipio = new Map((municipios.data ?? []).map((m) => [m.codigo, m.nombre]));
  const d = consulta.data;

  const columnas: ColumnaTabla<Tarifa>[] = [
    { clave: "valor", titulo: "Valor por entrega", numerica: true, celda: (t) => pesos(t.valor) },
    { clave: "desde", titulo: "Vigente desde", celda: (t) => t.vigente_desde },
    { clave: "hasta", titulo: "Vigente hasta", celda: (t) => t.vigente_hasta ?? "Sin fin" },
    {
      clave: "municipio",
      titulo: "Municipio",
      celda: (t) =>
        t.municipio_codigo === null ? "Todos" : (nombresMunicipio.get(t.municipio_codigo) ?? t.municipio_codigo),
    },
    {
      clave: "acciones",
      titulo: "Acciones",
      celda: (t) => (
        <Boton
          variante="secundario"
          disabled={!enLinea}
          onClick={() => {
            setExito(null);
            setDialogo({ tarifa: t });
          }}
        >
          Corregir tarifa
        </Boton>
      ),
    },
  ];

  let cuerpo: ReactNode;
  if (!enLinea && !d) cuerpo = <EstadoLista estado="sin-conexion" mensaje={SIN_DATOS} />;
  else if (consulta.isError) {
    cuerpo = (
      <EstadoLista
        estado="error"
        mensaje="No pudimos cargar las tarifas. Revisa la conexión y toca «Reintentar»."
        alReintentar={() => void consulta.refetch()}
      />
    );
  } else if (!d) cuerpo = <EstadoLista estado="cargando" forma="tabla" />;
  else if (d.length === 0) {
    cuerpo = (
      <EstadoLista
        estado="vacio"
        titulo="Este repartidor aún no tiene tarifas"
        instruccion="Crea una tarifa con su vigencia para que sus entregas se liquiden."
      />
    );
  } else cuerpo = <Tabla etiqueta="Tarifas" columnas={columnas} filas={d} claveFila={(t) => t.id} />;

  const cerrar = () => setDialogo(null);
  const guardado = (t: string) => {
    setExito(t);
    setDialogo(null);
  };

  return (
    <div className="flex flex-col gap-4">
      <Link to="/consola/repartidores" className={ENLACE}>
        Volver a los repartidores
      </Link>
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Tarifas{repartidor ? " de " + repartidor.nombre : ""}</h1>
        <Boton
          disabled={!enLinea}
          onClick={() => {
            setExito(null);
            setDialogo({ tarifa: null });
          }}
        >
          Nueva tarifa
        </Boton>
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_CONEXION_LINEA}</p> : null}
      {exito ? <Aviso tipo="ok">{exito}</Aviso> : null}
      {cuerpo}
      {dialogo && dialogo.tarifa === null ? (
        <DialogoNuevaTarifa repartidorId={id} alCerrar={cerrar} alGuardado={guardado} />
      ) : null}
      {dialogo?.tarifa ? (
        <DialogoCorregirTarifa repartidorId={id} tarifa={dialogo.tarifa} alCerrar={cerrar} alGuardado={guardado} />
      ) : null}
    </div>
  );
}
