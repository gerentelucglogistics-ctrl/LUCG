import {
  Aviso,
  Boton,
  Campo,
  Casilla,
  Dialogo,
  DialogoConfirmacion,
  EstadoLista,
  GrupoOpciones,
  Selector,
  Tabla,
  type ColumnaTabla,
} from "@lucg/ui";
import { CircleAlert, CircleCheck, Download, TriangleAlert } from "lucide-react";
import { useRef, useState } from "react";
import { EstadoConsulta, LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  descargarRelacionVehiculos,
  useCatalogosVehiculo,
  useCrearVehiculo,
  useEditarVehiculo,
  useRepartidores,
  useVehiculos,
  useYo,
  type FiltrosVehiculos,
  type Vehiculo,
} from "../lib/consultas";
import { useIntencion } from "../lib/clave";
import { ErrorApi } from "../lib/errores";
import { fechaCorta } from "../lib/formato";
import { SIN_DESCARGA, TODOS } from "../lib/textos";
import { textoErrorRutas } from "../lib/textosRutas";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

// Vehículos (R34, D-14, D-15, D-18): solo presentación. El estado de SOAT y RTM, la unicidad de la placa y del vehículo
// por defecto y la validez de los catálogos los decide la API (regla 5); la consola no compara fechas.

type EstadoDocumento = Vehiculo["soat_estado"];
type Propietario = Vehiculo["propietario_tipo"];
type Conductor = { repartidor_id: string; nombre: string; por_defecto: boolean };
type CambiosVehiculo = Omit<Parameters<ReturnType<typeof useEditarVehiculo>["mutate"]>[0], "clave">;

const FALLO_GUARDAR = "No pudimos guardar el vehículo. Revisa la conexión e inténtalo de nuevo.";
const FALLO_DESCARGA = "No pudimos descargar la relación de vehículos. Inténtalo de nuevo.";
const ESTADOS_FILTRO = ["activo", "inactivo"] as const;
const POR_VENCER = "por_vencer";

const TEXTO_PROPIETARIO: Record<Propietario, string> = { LUCG: "LUCG", REPARTIDOR: "Repartidor", PROVEEDOR: "Proveedor" };

/** El color de estado va solo en el ícono; el texto dice el estado (lucg-ui). SIN_FECHA es requisito legal: como vencido. */
const ESTADO_DOCUMENTO: Record<EstadoDocumento, { Icono: typeof CircleCheck; color: string; texto: [string, string] }> = {
  VIGENTE: { Icono: CircleCheck, color: "text-estado-ok", texto: ["vigente", "vigente"] },
  POR_VENCER: { Icono: TriangleAlert, color: "text-estado-alerta", texto: ["por vencer", "por vencer"] },
  VENCIDO: { Icono: CircleAlert, color: "text-estado-error", texto: ["vencido", "vencida"] },
  SIN_FECHA: { Icono: CircleAlert, color: "text-estado-error", texto: ["sin fecha", "sin fecha"] },
};

/** «SOAT vencido · 5 dic 2026»: estado de la API con ícono y texto, nunca solo color. */
function EstadoDoc({ documento, estado, vence }: { documento: "SOAT" | "RTM"; estado: EstadoDocumento; vence: string | null }) {
  const { Icono, color, texto } = ESTADO_DOCUMENTO[estado];
  return (
    <span className="inline-flex items-center gap-1 text-sm text-ink">
      <Icono aria-hidden="true" className={"size-4 shrink-0 " + color} />
      <span>
        {documento + " " + texto[documento === "SOAT" ? 0 : 1]}
        {vence ? " · " + fechaCorta(vence) : ""}
      </span>
    </span>
  );
}

function textoConductores(v: Vehiculo): string {
  if (v.conductores.length === 0) return "Sin conductores";
  return v.conductores.map((c) => c.nombre + (c.por_defecto ? " (por defecto)" : "")).join(", ");
}

function textoPropietario(v: Vehiculo): string {
  const nombre = v.propietario_tipo !== "LUCG" && v.propietario_nombre ? ": " + v.propietario_nombre : "";
  return TEXTO_PROPIETARIO[v.propietario_tipo] + nombre;
}

/** Mensaje de un rechazo de la API solo si trae alguno de esos códigos; así cada error va junto a su campo. */
function errorCampo(e: unknown, codigos: string[]): string | undefined {
  return e instanceof ErrorApi && codigos.includes(e.message) ? textoErrorRutas(e, FALLO_GUARDAR) : undefined;
}

const ERRORES_PLACA = ["PLACA_DUPLICADA"];
const ERRORES_CATALOGO = ["CATALOGO_INVALIDO"];
const ERRORES_PROPIETARIO = ["PROPIETARIO_INVALIDO"];
const ERRORES_CONDUCTORES = ["POR_DEFECTO_DUPLICADO", "CONDUCTOR_INVALIDO"];
const ERRORES_DE_CAMPO = [...ERRORES_PLACA, ...ERRORES_CATALOGO, ...ERRORES_PROPIETARIO, ...ERRORES_CONDUCTORES];

function DialogoVehiculo({
  vehiculo,
  alCerrar,
  alGuardado,
}: {
  vehiculo: Vehiculo | null;
  alCerrar: () => void;
  alGuardado: (texto: string) => void;
}) {
  // Clave por cuerpo: reintentar el mismo guardado nunca crea dos vehículos y otros datos son otra intención
  // (regla 4, T-3.1-54).
  const intencion = useIntencion();
  const crear = useCrearVehiculo();
  const editar = useEditarVehiculo(vehiculo?.id ?? "");
  const mutacion = vehiculo ? editar : crear;
  const catalogos = useCatalogosVehiculo();
  const repartidores = useRepartidores();
  const [placa, setPlaca] = useState(vehiculo?.placa ?? "");
  const [tipo, setTipo] = useState(vehiculo?.tipo ?? "");
  const [categoria, setCategoria] = useState(vehiculo?.categoria_licencia_requerida ?? "");
  const [capacidad, setCapacidad] = useState(vehiculo ? String(vehiculo.capacidad) : "");
  const [propietario, setPropietario] = useState<Propietario>(vehiculo?.propietario_tipo ?? "LUCG");
  const [duenoRepartidor, setDuenoRepartidor] = useState(vehiculo?.propietario_repartidor_id ?? "");
  const [proveedor, setProveedor] = useState(
    vehiculo?.propietario_tipo === "PROVEEDOR" ? (vehiculo.propietario_nombre ?? "") : "",
  );
  const [soat, setSoat] = useState(vehiculo?.soat_vence ?? "");
  const [rtm, setRtm] = useState(vehiculo?.rtm_vence ?? "");
  const [conductores, setConductores] = useState<Conductor[]>(vehiculo?.conductores ?? []);
  const [nuevoConductor, setNuevoConductor] = useState("");

  const activos = (repartidores.data ?? []).filter((r) => r.activo);
  const disponibles = activos.filter((r) => !conductores.some((c) => c.repartidor_id === r.id));
  // Las opciones inactivas solo se conservan si el vehículo ya las tiene (regla 8).
  const opciones = (lista: { codigo: string; nombre: string }[] | undefined, actual: string) => {
    const base = (lista ?? []).map((o) => ({ valor: o.codigo, texto: o.nombre }));
    return actual && !base.some((o) => o.valor === actual) ? [...base, { valor: actual, texto: actual }] : base;
  };

  const placaLimpia = placa.trim();
  const capacidadValida = /^\d+$/.test(capacidad.trim()) && Number(capacidad) > 0;
  const propietarioValido =
    propietario === "LUCG" ||
    (propietario === "REPARTIDOR" && duenoRepartidor !== "") ||
    (propietario === "PROVEEDOR" && proveedor.trim() !== "");
  const valido = placaLimpia !== "" && tipo !== "" && categoria !== "" && capacidadValida && propietarioValido;

  const error = mutacion.error;
  const errorConductores = errorCampo(error, ERRORES_CONDUCTORES);
  const errorGeneral = mutacion.isError && !(error instanceof ErrorApi && ERRORES_DE_CAMPO.includes(error.message));

  function agregarConductor() {
    const r = activos.find((x) => x.id === nuevoConductor);
    if (!r) return;
    setConductores([...conductores, { repartidor_id: r.id, nombre: r.nombre, por_defecto: false }]);
    setNuevoConductor("");
  }

  function guardar() {
    const entrada = {
      placa: placaLimpia,
      tipo,
      categoria_licencia_requerida: categoria,
      capacidad: Number(capacidad),
      propietario_tipo: propietario,
      propietario_repartidor_id: propietario === "REPARTIDOR" ? duenoRepartidor : null,
      propietario_nombre: propietario === "PROVEEDOR" ? proveedor.trim() : null,
      soat_vence: soat === "" ? null : soat,
      rtm_vence: rtm === "" ? null : rtm,
      conductores: conductores.map((c) => ({ repartidor_id: c.repartidor_id, por_defecto: c.por_defecto })),
    };
    if (!vehiculo) {
      const alta = { ...entrada, activo: true };
      crear.mutate({ ...alta, clave: intencion(alta).clave }, { onSuccess: () => alGuardado("Vehículo creado.") });
      return;
    }
    // PATCH solo con lo que cambió.
    const actual: typeof entrada = {
      placa: vehiculo.placa,
      tipo: vehiculo.tipo,
      categoria_licencia_requerida: vehiculo.categoria_licencia_requerida,
      capacidad: vehiculo.capacidad,
      propietario_tipo: vehiculo.propietario_tipo,
      propietario_repartidor_id: vehiculo.propietario_repartidor_id,
      propietario_nombre: vehiculo.propietario_tipo === "PROVEEDOR" ? vehiculo.propietario_nombre : null,
      soat_vence: vehiculo.soat_vence,
      rtm_vence: vehiculo.rtm_vence,
      conductores: vehiculo.conductores.map((c) => ({ repartidor_id: c.repartidor_id, por_defecto: c.por_defecto })),
    };
    const cambios: CambiosVehiculo = {};
    for (const k of Object.keys(entrada) as (keyof typeof entrada)[]) {
      if (JSON.stringify(entrada[k]) !== JSON.stringify(actual[k])) Object.assign(cambios, { [k]: entrada[k] });
    }
    // El propietario viaja completo: la API valida el trío junto.
    if ("propietario_tipo" in cambios || "propietario_repartidor_id" in cambios || "propietario_nombre" in cambios) {
      Object.assign(cambios, {
        propietario_tipo: entrada.propietario_tipo,
        propietario_repartidor_id: entrada.propietario_repartidor_id,
        propietario_nombre: entrada.propietario_nombre,
      });
    }
    if (Object.keys(cambios).length === 0) return alCerrar();
    editar.mutate({ ...cambios, clave: intencion(cambios).clave }, { onSuccess: () => alGuardado("Vehículo actualizado.") });
  }

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => {
        if (!a) alCerrar();
      }}
      titulo={vehiculo ? "Editar vehículo" : "Nuevo vehículo"}
      pie={
        <PieFormulario
          alCerrar={alCerrar}
          alGuardar={guardar}
          habilitado={valido && catalogos.data !== undefined}
          ocupado={mutacion.isPending}
          textoGuardar="Guardar"
        />
      }
    >
      <Campo
        etiqueta="Placa"
        value={placa}
        onChange={(e) => setPlaca(e.target.value)}
        autoCapitalize="characters"
        error={errorCampo(error, ERRORES_PLACA)}
      />
      <Selector
        etiqueta="Tipo de vehículo"
        valor={tipo}
        alCambiar={setTipo}
        opciones={opciones(catalogos.data?.tipos, vehiculo?.tipo ?? "")}
      />
      <Selector
        etiqueta="Categoría de licencia requerida"
        valor={categoria}
        alCambiar={setCategoria}
        opciones={opciones(catalogos.data?.categorias, vehiculo?.categoria_licencia_requerida ?? "")}
        error={errorCampo(error, ERRORES_CATALOGO)}
      />
      {catalogos.isError ? (
        <Aviso tipo="error">No pudimos cargar los tipos de vehículo y las categorías. Revisa la conexión e inténtalo de nuevo.</Aviso>
      ) : null}
      <Campo
        etiqueta="Capacidad en bultos"
        inputMode="numeric"
        value={capacidad}
        onChange={(e) => setCapacidad(e.target.value)}
        error={capacidad !== "" && !capacidadValida ? "Escribe un número entero mayor que cero." : undefined}
      />
      <GrupoOpciones
        etiqueta="Propietario"
        valor={propietario}
        alCambiar={(v) => setPropietario(v as Propietario)}
        opciones={(Object.keys(TEXTO_PROPIETARIO) as Propietario[]).map((p) => ({ valor: p, texto: TEXTO_PROPIETARIO[p] }))}
        error={errorCampo(error, ERRORES_PROPIETARIO)}
      />
      {propietario === "REPARTIDOR" ? (
        <Selector
          etiqueta="Repartidor propietario"
          valor={duenoRepartidor}
          alCambiar={setDuenoRepartidor}
          opciones={(repartidores.data ?? [])
            .filter((r) => r.activo || r.id === duenoRepartidor)
            .map((r) => ({ valor: r.id, texto: r.nombre }))}
          ayuda="Queda también autorizado para conducirlo."
        />
      ) : null}
      {propietario === "PROVEEDOR" ? (
        <Campo etiqueta="Nombre del proveedor" value={proveedor} onChange={(e) => setProveedor(e.target.value)} />
      ) : null}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <Campo etiqueta="Vencimiento del SOAT" type="date" value={soat} onChange={(e) => setSoat(e.target.value)} />
        <Campo
          etiqueta="Vencimiento de la revisión técnico-mecánica"
          type="date"
          value={rtm}
          onChange={(e) => setRtm(e.target.value)}
        />
      </div>
      <fieldset className="flex flex-col gap-3">
        <legend className="text-sm font-bold text-navy-900">Conductores autorizados</legend>
        {conductores.length === 0 ? <p className="text-sm text-muted">Aún no hay conductores autorizados.</p> : null}
        <ul className="flex flex-col gap-2">
          {conductores.map((c) => (
            <li key={c.repartidor_id} className="flex flex-col gap-2 rounded-control border border-line p-2 sm:flex-row sm:items-center">
              <span className="flex-1 text-base text-ink">{c.nombre}</span>
              <Casilla
                etiqueta={"Por defecto para " + c.nombre}
                marcada={c.por_defecto}
                alCambiar={(m) =>
                  setConductores(conductores.map((x) => (x.repartidor_id === c.repartidor_id ? { ...x, por_defecto: m } : x)))
                }
              />
              <Boton
                variante="secundario"
                aria-label={"Quitar a " + c.nombre}
                onClick={() => setConductores(conductores.filter((x) => x.repartidor_id !== c.repartidor_id))}
              >
                Quitar
              </Boton>
            </li>
          ))}
        </ul>
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
          <div className="flex-1">
            <Selector
              etiqueta="Agregar conductor"
              valor={nuevoConductor}
              alCambiar={setNuevoConductor}
              opciones={disponibles.map((r) => ({ valor: r.id, texto: r.nombre }))}
              disabled={disponibles.length === 0}
            />
          </div>
          <Boton variante="secundario" disabled={nuevoConductor === ""} onClick={agregarConductor}>
            Agregar
          </Boton>
        </div>
        {repartidores.isError ? (
          <Aviso tipo="error">No pudimos cargar los repartidores. Revisa la conexión e inténtalo de nuevo.</Aviso>
        ) : null}
        {errorConductores ? <Aviso tipo="error">{errorConductores}</Aviso> : null}
      </fieldset>
      <LineaSinConexion />
      {errorGeneral ? <Aviso tipo="error">{textoErrorRutas(error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

type AvisoPantalla = { tipo: "ok" | "error"; texto: string };
/** Resultado de una escritura para la pantalla; `null` cierra sin aviso. */
type AlTerminar = (aviso: AvisoPantalla | null) => void;

/**
 * «Desactivar» pide confirmación antes de llamar a la API; la clave es de la apertura. El componente sigue montado
 * mientras la API responde y avisa el resultado a la pantalla.
 */
function DialogoDesactivar({ vehiculo, alTerminar }: { vehiculo: Vehiculo; alTerminar: AlTerminar }) {
  const [clave] = useState(() => crypto.randomUUID());
  const [abierto, setAbierto] = useState(true);
  const confirmado = useRef(false);
  const editar = useEditarVehiculo(vehiculo.id);
  return (
    <DialogoConfirmacion
      abierto={abierto}
      alCambiarAbierto={(a) => {
        if (a) return;
        setAbierto(false);
        // Con «Volver» no hay escritura: se cierra sin aviso. Tras confirmar, cierra la respuesta de la API.
        if (!confirmado.current) alTerminar(null);
      }}
      titulo={"Desactivar " + vehiculo.placa}
      cuerpo="Un vehículo inactivo no se puede poner en una hoja de ruta. Puedes volver a activarlo después."
      textoVolver="Volver"
      textoConfirmar="Desactivar"
      variante="peligro"
      alConfirmar={() => {
        confirmado.current = true;
        editar.mutate(
          { activo: false, clave },
          {
            onSuccess: () => alTerminar({ tipo: "ok", texto: "Vehículo " + vehiculo.placa + " desactivado." }),
            onError: (e) => alTerminar({ tipo: "error", texto: textoErrorRutas(e, FALLO_GUARDAR) }),
          },
        );
      }}
    />
  );
}

/** Activar no quita nada: va sin confirmación. Una clave nueva tras cada respuesta. */
function BotonActivar({ vehiculo, alTerminar }: { vehiculo: Vehiculo; alTerminar: AlTerminar }) {
  const enLinea = useEnLinea();
  const [clave, setClave] = useState(() => crypto.randomUUID());
  const editar = useEditarVehiculo(vehiculo.id);
  return (
    <Boton
      variante="secundario"
      disabled={!enLinea}
      ocupado={editar.isPending}
      aria-label={"Activar " + vehiculo.placa}
      onClick={() =>
        editar.mutate(
          { activo: true, clave },
          {
            onSuccess: () => {
              setClave(crypto.randomUUID());
              alTerminar({ tipo: "ok", texto: "Vehículo " + vehiculo.placa + " activado." });
            },
            onError: (e) => alTerminar({ tipo: "error", texto: textoErrorRutas(e, FALLO_GUARDAR) }),
          },
        )
      }
    >
      Activar
    </Boton>
  );
}

/** Catálogo de vehículos con filtros en la URL y la relación en Excel (R34, D-14, D-18). */
export function Vehiculos() {
  const enLinea = useEnLinea();
  const { params, poner } = useParamsUrl();
  const puedeEditar = (useYo().data?.permisos ?? []).includes("vehiculos.editar");
  // Un valor desconocido de la URL no llega a la API.
  const estado = ESTADOS_FILTRO.find((e) => e === params.get("estado"));
  const porVencer = params.get("documentos") === POR_VENCER;
  const filtros: FiltrosVehiculos = {
    ...(estado ? { estado } : {}),
    ...(porVencer ? { documentos: POR_VENCER } : {}),
  };
  const consulta = useVehiculos(filtros);
  const [dialogo, setDialogo] = useState<{ vehiculo: Vehiculo | null } | null>(null);
  // La desactivación va aparte del diálogo de edición: abrir otro diálogo no la desmonta y su resultado siempre llega.
  const [desactivando, setDesactivando] = useState<Vehiculo | null>(null);
  const [aviso, setAviso] = useState<AvisoPantalla | null>(null);
  const [descargando, setDescargando] = useState(false);
  const [falloDescarga, setFalloDescarga] = useState<string | null>(null);
  const hayFiltros = estado !== undefined || porVencer;
  const limpiar = () => poner({ estado: null, documentos: null });
  const abrir = (d: NonNullable<typeof dialogo>) => {
    setAviso(null);
    setDialogo(d);
  };
  const terminar: AlTerminar = (a) => {
    setAviso(a);
    setDialogo(null);
  };
  const terminarDesactivar: AlTerminar = (a) => {
    if (a) setAviso(a);
    setDesactivando(null);
  };

  async function bajar() {
    setDescargando(true);
    setFalloDescarga(null);
    try {
      await descargarRelacionVehiculos(filtros);
    } catch (e) {
      setFalloDescarga(textoErrorRutas(e, FALLO_DESCARGA));
    } finally {
      setDescargando(false);
    }
  }

  const columnas: ColumnaTabla<Vehiculo>[] = [
    { clave: "placa", titulo: "Placa", celda: (v) => <span className="font-bold">{v.placa}</span> },
    { clave: "tipo", titulo: "Tipo", celda: (v) => v.tipo },
    { clave: "propietario", titulo: "Propietario", celda: textoPropietario },
    { clave: "soat", titulo: "SOAT", celda: (v) => <EstadoDoc documento="SOAT" estado={v.soat_estado} vence={v.soat_vence} /> },
    { clave: "rtm", titulo: "RTM", celda: (v) => <EstadoDoc documento="RTM" estado={v.rtm_estado} vence={v.rtm_vence} /> },
    { clave: "categoria", titulo: "Licencia requerida", celda: (v) => v.categoria_licencia_requerida },
    { clave: "capacidad", titulo: "Capacidad", numerica: true, celda: (v) => String(v.capacidad) },
    { clave: "conductores", titulo: "Conductores", celda: textoConductores },
    { clave: "estado", titulo: "Estado", celda: (v) => (v.activo ? "Activo" : "Inactivo") },
    ...(puedeEditar
      ? [
          {
            clave: "acciones",
            titulo: "Acciones",
            celda: (v: Vehiculo) => (
              <div className="flex flex-wrap gap-2">
                <Boton
                  variante="secundario"
                  disabled={!enLinea || desactivando?.id === v.id}
                  aria-label={"Editar " + v.placa}
                  onClick={() => abrir({ vehiculo: v })}
                >
                  Editar
                </Boton>
                {v.activo ? (
                  <Boton
                    variante="secundario"
                    disabled={!enLinea || desactivando !== null}
                    ocupado={desactivando?.id === v.id}
                    aria-label={"Desactivar " + v.placa}
                    onClick={() => {
                      setAviso(null);
                      setDesactivando(v);
                    }}
                  >
                    Desactivar
                  </Boton>
                ) : (
                  <BotonActivar vehiculo={v} alTerminar={terminar} />
                )}
              </div>
            ),
          },
        ]
      : []),
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">Vehículos</h1>
          <p className="text-sm text-muted">Placa, documentos y conductores autorizados. El estado del SOAT y la RTM lo calcula el sistema.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Boton variante="secundario" disabled={!enLinea} ocupado={descargando} onClick={() => void bajar()}>
            <Download aria-hidden="true" className="size-4" />
            Descargar relación de vehículos
          </Boton>
          {puedeEditar ? (
            <Boton disabled={!enLinea} onClick={() => abrir({ vehiculo: null })}>
              Nuevo vehículo
            </Boton>
          ) : null}
        </div>
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta="Estado"
            valor={estado ?? TODOS}
            alCambiar={(v) => poner({ estado: v === TODOS ? null : v })}
            opciones={[
              { valor: TODOS, texto: "Todos" },
              { valor: "activo", texto: "Activos" },
              { valor: "inactivo", texto: "Inactivos" },
            ]}
          />
        </div>
        <Casilla
          etiqueta="Documentos por vencer"
          marcada={porVencer}
          alCambiar={(m) => poner({ documentos: m ? POR_VENCER : null })}
        />
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_DESCARGA}</p> : null}
      {puedeEditar ? <LineaSinConexion /> : null}
      {falloDescarga ? <Aviso tipo="error">{falloDescarga}</Aviso> : null}
      {aviso ? <Aviso tipo={aviso.tipo}>{aviso.texto}</Aviso> : null}
      <EstadoConsulta consulta={consulta} queCargar="los vehículos">
        {(d) =>
          d.length === 0 ? (
            hayFiltros ? (
              <EstadoLista
                estado="vacio"
                titulo="Ningún vehículo coincide"
                instruccion="Cambia el estado o quita «Documentos por vencer», o limpia los filtros."
                accion={
                  <Boton variante="secundario" onClick={limpiar}>
                    Limpiar filtros
                  </Boton>
                }
              />
            ) : (
              <EstadoLista
                estado="vacio"
                titulo="Aún no hay vehículos"
                instruccion="Registra el primer vehículo con su placa, documentos y conductores para poder armar hojas de ruta."
              />
            )
          ) : (
            <Tabla etiqueta="Vehículos" columnas={columnas} filas={d} claveFila={(v) => v.id} />
          )
        }
      </EstadoConsulta>
      {dialogo ? (
        <DialogoVehiculo
          vehiculo={dialogo.vehiculo}
          alCerrar={() => setDialogo(null)}
          alGuardado={(texto) => terminar({ tipo: "ok", texto })}
        />
      ) : null}
      {desactivando ? (
        <DialogoDesactivar key={desactivando.id} vehiculo={desactivando} alTerminar={terminarDesactivar} />
      ) : null}
    </div>
  );
}
