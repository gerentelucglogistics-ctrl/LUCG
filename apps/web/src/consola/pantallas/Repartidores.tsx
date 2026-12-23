import {
  Aviso,
  AreaTexto,
  Boton,
  Campo,
  Casilla,
  Dialogo,
  Esqueleto,
  EstadoLista,
  Selector,
  Tabla,
  type ColumnaTabla,
} from "@lucg/ui";
import { CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { EstadoConsulta, InsigniaSinDocumento, LineaSinConexion, PieFormulario } from "../lib/componentes";
import {
  useCatalogosVehiculo,
  useCorregirTarifa,
  useCrearRepartidor,
  useCrearTarifa,
  useDocumentosRepartidor,
  useEditarRepartidor,
  useMunicipios,
  useNombreMunicipio,
  useRepartidores,
  useTarifas,
  useTelefonosRepartidores,
  useVinculaciones,
  useYo,
  type TelefonoRepartidor,
  type TipoDocumento,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import {
  MIN_MOTIVO,
  TEXTO_TIPO_DOCUMENTO,
  textoEstadoDocumento,
  textoTipoDocumento,
} from "../lib/etiquetas";
import { fechaHora, pesos } from "../lib/formato";
import { ENLACE, SIN_ACCIONES, TODOS, textoFallo } from "../lib/textos";
import { TEXTOS_TELEFONO } from "../lib/textosRutas";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";
import DialogoRevocarTelefono from "./DialogoRevocarTelefono";

const SIN_DOCUMENTO = "sin-documento";
const TIPOS = Object.keys(TEXTO_TIPO_DOCUMENTO) as TipoDocumento[];
const FALLO_GUARDAR = "No pudimos guardar. Revisa la conexión e inténtalo de nuevo.";

/** El default de la columna `app.repartidores.vinculacion` (código estable del catálogo `vinculaciones`). */
const VINCULACION_POR_DEFECTO = "POR_ENTREGA";
const FALLO_CATALOGOS = "No pudimos cargar las vinculaciones y los documentos. Revisa la conexión e inténtalo de nuevo.";
const ERRORES_DOCUMENTO = ["DOCUMENTO_REPETIDO", "VENCIMIENTO_REQUERIDO", "DOCUMENTO_TIPO_NO_VALIDO"];
const MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"];

type Repartidor = NonNullable<ReturnType<typeof useRepartidores>["data"]>[number];
type TipoDocRepartidor = NonNullable<Repartidor["documentos"]>[number]["tipo"];
type DocumentoIn = { tipo: TipoDocRepartidor; numero: string; vence?: string | null; categoria?: string | null };
type DocFicha = { numero: string; vence: string; categoria: string };

/** Único documento con categoría (D-16): sin ella la API no deja asignarle vehículo (Pitfall 10). */
const LICENCIA = "LICENCIA";
const FALTA_CATEGORIA = "Falta la categoría de la licencia: sin ella no se le puede asignar vehículo";

/** Mismos códigos sin importar el orden: así abrir y guardar sin tocar los municipios no los manda. */
const mismosCodigos = (a: string[], b: string[]) => JSON.stringify([...a].sort()) === JSON.stringify([...b].sort());

/** Nombre por código desde un catálogo de la API (regla 8); un código sin nombre se muestra tal cual. */
function useNombres(consulta: { data?: { codigo: string; nombre: string }[] }): (codigo: string) => string {
  const nombres = new Map((consulta.data ?? []).map((c) => [c.codigo, c.nombre]));
  return (codigo) => nombres.get(codigo) ?? codigo;
}

/** `2026-12-05` -> `5 dic 2026`: solo presentación de un día de calendario, sin zonas ni comparaciones. */
function fechaCorta(dia: string): string {
  const [anio, mes, d] = dia.split("-");
  const nombre = MESES_CORTOS[Number(mes) - 1];
  return nombre ? Number(d) + " " + nombre + " " + anio : dia;
}

/** El documento que explica la alerta: entre los que la API marcó con ese estado, el de fecha más próxima (orden ISO de texto). */
function documentoDeAlerta(r: Repartidor) {
  return (r.documentos ?? [])
    .filter((x) => x.estado === r.alerta_documentos && x.vence)
    .sort((a, b) => (a.vence ?? "").localeCompare(b.vence ?? ""))[0];
}

/** El color acompaña a un ícono y a texto: nunca es el único indicador (lucg-ui). */
function InsigniaDocumentos({ repartidor }: { repartidor: Repartidor }) {
  const nombreDocumento = useNombres(useDocumentosRepartidor());
  const alerta = repartidor.alerta_documentos;
  if (alerta === "VENCIDO" || alerta === "POR_VENCER") {
    const doc = documentoDeAlerta(repartidor);
    const vencido = alerta === "VENCIDO";
    const Icono = vencido ? CircleAlert : TriangleAlert;
    const texto = vencido ? "Vencido" : doc?.vence ? "Vence el " + fechaCorta(doc.vence) : "Por vencer";
    return (
      <span
        className={
          "inline-flex h-6 items-center gap-1 rounded-full border px-2 text-sm font-bold text-ink " +
          (vencido ? "border-estado-error bg-estado-error-fondo" : "border-estado-alerta bg-estado-alerta-fondo")
        }
        title={doc ? nombreDocumento(doc.tipo) : undefined}
      >
        <Icono aria-hidden="true" className="size-4" />
        {texto}
        {doc ? <span className="sr-only">{" (" + nombreDocumento(doc.tipo) + ")"}</span> : null}
      </span>
    );
  }
  if (alerta === "VIGENTE") {
    return (
      <span className="inline-flex items-center gap-1 text-sm text-ink">
        <CircleCheck aria-hidden="true" className="size-4" />
        {textoEstadoDocumento("VIGENTE")}
      </span>
    );
  }
  return <span className="text-sm text-ink">{textoEstadoDocumento("SIN_DOCUMENTOS")}</span>;
}
/** Día en Bogotá de un instante de la API: `12 dic 2026` (solo presentación). */
const diaBogota = (iso: string) => fechaCorta(fechaHora(iso).slice(0, 10));
/** Instante de la API en hora de Bogotá con el formato de la consola: `12 dic 2026, 07:42`. */
const fechaHoraCorta = (iso: string) => diaBogota(iso) + ", " + fechaHora(iso).slice(11);

/** Teléfono activo del repartidor (D-02): lo decide la API; aquí solo se pinta. Sus estados no rompen la fila. */
function CeldaTelefono({
  consulta,
  repartidorId,
}: {
  consulta: ReturnType<typeof useTelefonosRepartidores>;
  repartidorId: string;
}) {
  if (consulta.isPending) return <Esqueleto className="h-5 w-32" />;
  if (consulta.isError) return <span className="text-sm text-ink">{TEXTOS_TELEFONO.errorCarga}</span>;
  const telefono: TelefonoRepartidor | undefined = consulta.data.get(repartidorId);
  if (!telefono) return <span className="text-sm text-ink">{TEXTOS_TELEFONO.sinTelefono}</span>;
  return (
    <span className="flex flex-col text-sm text-ink">
      <span className="font-bold">
        {telefono.modelo ?? TEXTOS_TELEFONO.telefonoSinModelo}
        {telefono.instalada ? " · " + TEXTOS_TELEFONO.instalada : ""}
      </span>
      <span>{TEXTOS_TELEFONO.desde(diaBogota(telefono.registrado_en))}</span>
      {telefono.ultima_sincronizacion_en ? (
        <span>{TEXTOS_TELEFONO.ultimaSincronizacion(fechaHoraCorta(telefono.ultima_sincronizacion_en))}</span>
      ) : null}
    </span>
  );
}

type Tarifa = NonNullable<ReturnType<typeof useTarifas>["data"]>[number];
type CambiosRepartidor = Parameters<ReturnType<typeof useEditarRepartidor>["mutate"]>[0]["cambios"];

/** Valida solo la forma (número con hasta dos decimales) y lo deja como texto con dos decimales; el negocio es de la API. */
function aDecimal(texto: string): string | null {
  const limpio = texto.trim().replace(",", ".");
  if (!/^\d+(\.\d{1,2})?$/.test(limpio)) return null;
  const [entero, decimales = ""] = limpio.split(".");
  return entero + "." + decimales.padEnd(2, "0");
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
  const [vinculacion, setVinculacion] = useState(repartidor?.vinculacion ?? VINCULACION_POR_DEFECTO);
  const [docs, setDocs] = useState<Record<string, DocFicha>>(() =>
    Object.fromEntries(
      (repartidor?.documentos ?? []).map((d) => [d.tipo, { numero: d.numero, vence: d.vence ?? "", categoria: d.categoria ?? "" }]),
    ),
  );
  const municipiosIniciales = repartidor?.municipios ?? [];
  const [municipios, setMunicipios] = useState<string[]>(municipiosIniciales);
  const [buscarMunicipio, setBuscarMunicipio] = useState("");
  const vinculaciones = useVinculaciones();
  const catalogoDocumentos = useDocumentosRepartidor();
  const catalogosVehiculo = useCatalogosVehiculo();
  const categorias = catalogosVehiculo.data?.categorias ?? [];
  const catalogoMunicipios = useMunicipios();
  // Sin catálogos no se guarda: la lista de documentos del PATCH saldría vacía y borraría los que hay.
  const catalogosListos = vinculaciones.data !== undefined && catalogoDocumentos.data !== undefined;
  const tenia = (codigo: string) => (repartidor?.documentos ?? []).some((d) => d.tipo === codigo);
  // Los inactivos solo aparecen si el repartidor ya los tenía: así no se pierden al guardar.
  const tiposDocumento = (catalogoDocumentos.data ?? []).filter((t) => t.activo || tenia(t.codigo));
  const opcionesVinculacion = (vinculaciones.data ?? [])
    .filter((v) => v.activo || v.codigo === repartidor?.vinculacion)
    .map((v) => ({ valor: v.codigo, texto: v.nombre }));
  const doc = (codigo: string): DocFicha => docs[codigo] ?? { numero: "", vence: "", categoria: "" };
  const ponerDoc = (codigo: string, cambio: Partial<DocFicha>) => setDocs({ ...docs, [codigo]: { ...doc(codigo), ...cambio } });
  // La categoría actual se conserva como opción aunque el catálogo ya no la tenga activa (regla 8).
  const categoriaActual = doc(LICENCIA).categoria;
  const opcionesCategoria = [
    ...categorias.map((c) => ({ valor: c.codigo, texto: c.nombre })),
    ...(categoriaActual !== "" && !categorias.some((c) => c.codigo === categoriaActual)
      ? [{ valor: categoriaActual, texto: categoriaActual }]
      : []),
  ];
  const faltaCategoria = doc(LICENCIA).numero.trim() !== "" && categoriaActual === "";
  // Activos y los que ya tiene, filtrados por el texto de búsqueda (solo presentación).
  const filtroMunicipio = buscarMunicipio.trim().toLocaleLowerCase("es");
  const opcionesMunicipio = (catalogoMunicipios.data ?? []).filter(
    (m) =>
      (m.activo || municipios.includes(m.codigo)) &&
      (filtroMunicipio === "" || m.nombre.toLocaleLowerCase("es").includes(filtroMunicipio)),
  );
  const marcarMunicipio = (codigo: string, marcado: boolean) =>
    setMunicipios(marcado ? [...municipios, codigo] : municipios.filter((c) => c !== codigo));
  const mutacion = repartidor ? editar : crear;
  const errorDocumento =
    mutacion.error instanceof ErrorApi && ERRORES_DOCUMENTO.includes(mutacion.error.message) ? mutacion.error : null;
  const conDocumento = tipo !== SIN_DOCUMENTO;

  /** Una fila por documento con número; el vencimiento vacío no se manda. */
  const documentosIn = (): DocumentoIn[] =>
    tiposDocumento
      .filter((t) => doc(t.codigo).numero.trim() !== "")
      .map((t) => ({
        tipo: t.codigo as TipoDocRepartidor,
        numero: doc(t.codigo).numero.trim(),
        ...(doc(t.codigo).vence !== "" ? { vence: doc(t.codigo).vence } : {}),
        ...(t.codigo === LICENCIA && doc(t.codigo).categoria !== "" ? { categoria: doc(t.codigo).categoria } : {}),
      }));
  const documentosActuales = (): DocumentoIn[] =>
    (repartidor?.documentos ?? []).map((d) => ({
      tipo: d.tipo,
      numero: d.numero,
      ...(d.vence ? { vence: d.vence } : {}),
      ...(d.tipo === LICENCIA && d.categoria ? { categoria: d.categoria } : {}),
    }));
  const nombreLimpio = nombre.trim();
  const numeroLimpio = numero.trim();
  const valido = nombreLimpio !== "" && (conDocumento ? numeroLimpio !== "" : numeroLimpio === "");

  function guardar() {
    const documento = conDocumento
      ? { tipo_documento: tipo as TipoDocumento, numero_documento: numeroLimpio }
      : {};
    const documentos = documentosIn();
    if (!repartidor) {
      crear.mutate(
        {
          nombre: nombreLimpio,
          activo,
          ...documento,
          vinculacion,
          ...(documentos.length > 0 ? { documentos } : {}),
          ...(municipios.length > 0 ? { municipios } : {}),
        },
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
    if (vinculacion !== repartidor.vinculacion) cambios.vinculacion = vinculacion;
    if (JSON.stringify(documentos) !== JSON.stringify(documentosActuales())) cambios.documentos = documentos;
    if (!mismosCodigos(municipios, municipiosIniciales)) cambios.municipios = municipios;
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
          habilitado={valido && catalogosListos}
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
      <Selector
        etiqueta="Vinculación"
        valor={vinculacion}
        alCambiar={setVinculacion}
        opciones={opcionesVinculacion}
      />
      <Casilla etiqueta="Activo" marcada={activo} alCambiar={setActivo} />
      <fieldset className="flex flex-col gap-3">
        <legend className="text-sm font-bold text-navy-900">Documentos del repartidor</legend>
        {tiposDocumento.map((t) => (
          <div key={t.codigo} className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            <Campo
              etiqueta={"Número de " + t.nombre}
              value={doc(t.codigo).numero}
              onChange={(e) => ponerDoc(t.codigo, { numero: e.target.value })}
            />
            {t.vence || doc(t.codigo).vence !== "" ? (
              <Campo
                etiqueta={"Vencimiento de " + t.nombre}
                type="date"
                value={doc(t.codigo).vence}
                onChange={(e) => ponerDoc(t.codigo, { vence: e.target.value })}
              />
            ) : null}
            {t.codigo === LICENCIA ? (
              <Selector
                etiqueta="Categoría de la licencia"
                valor={categoriaActual}
                alCambiar={(v) => ponerDoc(LICENCIA, { categoria: v })}
                opciones={opcionesCategoria}
              />
            ) : null}
            {t.codigo === LICENCIA && catalogosVehiculo.isError ? (
              <Aviso tipo="error">No pudimos cargar las categorías de la licencia. Revisa la conexión e inténtalo de nuevo.</Aviso>
            ) : null}
          </div>
        ))}
        {faltaCategoria ? <Aviso tipo="alerta">{FALTA_CATEGORIA}</Aviso> : null}
        {errorDocumento ? <Aviso tipo="error">{textoFallo(errorDocumento, FALLO_GUARDAR)}</Aviso> : null}
      </fieldset>
      <fieldset className="flex flex-col gap-2">
        <legend className="text-sm font-bold text-navy-900">Municipios</legend>
        <p className="text-sm text-muted">
          {municipios.length === 0
            ? "Sin municipios asignados."
            : municipios.length + (municipios.length === 1 ? " municipio elegido" : " municipios elegidos")}
        </p>
        <Campo etiqueta="Buscar municipio" value={buscarMunicipio} onChange={(e) => setBuscarMunicipio(e.target.value)} />
        <div className="flex max-h-60 flex-col overflow-y-auto rounded-control border border-line px-2">
          {opcionesMunicipio.length === 0 ? (
            <p className="py-2 text-sm text-muted">Ningún municipio coincide con la búsqueda.</p>
          ) : (
            opcionesMunicipio.map((m) => (
              <Casilla
                key={m.codigo}
                etiqueta={m.nombre}
                marcada={municipios.includes(m.codigo)}
                alCambiar={(v) => marcarMunicipio(m.codigo, v)}
              />
            ))
          )}
        </div>
        {catalogoMunicipios.isError ? (
          <Aviso tipo="error">No pudimos cargar los municipios. Revisa la conexión e inténtalo de nuevo.</Aviso>
        ) : null}
      </fieldset>
      {vinculaciones.isError || catalogoDocumentos.isError ? <Aviso tipo="error">{FALLO_CATALOGOS}</Aviso> : null}
      <LineaSinConexion />
      {mutacion.isError && !errorDocumento ? (
        <Aviso tipo="error">{textoFallo(mutacion.error, FALLO_GUARDAR)}</Aviso>
      ) : null}
    </Dialogo>
  );
}

/** Repartidores de LUCG (D-01.6): la lista completa que entrega la API, con alta y edición. */
export function ListaRepartidores() {
  const enLinea = useEnLinea();
  const { conCuenta } = useParamsUrl();
  const consulta = useRepartidores();
  const nombreVinculacion = useNombres(useVinculaciones());
  const [dialogo, setDialogo] = useState<{ repartidor: Repartidor | null } | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const [revocar, setRevocar] = useState<Repartidor | null>(null);
  // Ver y revocar el teléfono según `/yo.permisos`: comodidad, la API vuelve a exigirlos (Pitfall 11).
  const permisos = useYo().data?.permisos ?? [];
  const verTelefono = permisos.includes("repartidores.telefono_ver");
  const puedeRevocar = permisos.includes("repartidores.telefono_revocar");
  const telefonos = useTelefonosRepartidores(verTelefono);
  // Cuenta| null>(null);
  // Cuenta lo que dice la API; no compara fechas (regla 5).
  const conAlerta = (consulta.data ?? []).filter(
    (r) => r.alerta_documentos === "VENCIDO" || r.alerta_documentos === "POR_VENCER",
  ).length;

  const columnas: ColumnaTabla<Repartidor>[] = [
    {
      clave: "nombre",
      titulo: "Nombre",
      celda: (r) => (
        <Link to={`/consola/repartidores/${r.id}${conCuenta}`} className={ENLACE}>
          {r.nombre}
        </Link>
      ),
    },
    {
      clave: "documento",
      titulo: "Documento",
      celda: (r) =>
        r.sin_documento || !r.tipo_documento ? (
          <InsigniaSinDocumento />
        ) : (
          r.tipo_documento + " " + (r.numero_documento ?? "")
        ),
    },
    { clave: "activo", titulo: "Estado", celda: (r) => (r.activo ? "Activo" : "Inactivo") },
    { clave: "vinculacion", titulo: "Vinculación", celda: (r) => (r.vinculacion ? nombreVinculacion(r.vinculacion) : "") },
    { clave: "documentos", titulo: "Documentos", celda: (r) => <InsigniaDocumentos repartidor={r} /> },
    { clave: "acceso", titulo: "Acceso", celda: (r) => (r.usuario_id ? "Con acceso a la app" : "Sin acceso") },
    ...(verTelefono
      ? [
          {
            clave: "telefono",
            titulo: TEXTOS_TELEFONO.columna,
            celda: (r: Repartidor) => <CeldaTelefono consulta={telefonos} repartidorId={r.id} />,
          },
        ]
      : []),
    {
      clave: "acciones",
      titulo: "Acciones",
      celda: (r) => (
        <div className="flex flex-wrap gap-2">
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
          {puedeRevocar ? (
            <Boton
              variante="secundario"
              disabled={!enLinea || !telefonos.data?.has(r.id)}
              aria-label={TEXTOS_TELEFONO.revocar + " de " + r.nombre}
              onClick={() => {
                setExito(null);
                setRevocar(r);
              }}
            >
              {TEXTOS_TELEFONO.revocar}
            </Boton>
          ) : null}
        </div>
      ),
    },
  ];

  const cuerpo = (
    <EstadoConsulta consulta={consulta} queCargar="los repartidores">
      {(d) =>
        d.length === 0 ? (
          <EstadoLista
            estado="vacio"
            titulo="Aún no hay repartidores"
            instruccion="Crea el primer repartidor para poder confirmar equivalencias y cargar sus tarifas."
          />
        ) : (
          <Tabla etiqueta="Repartidores" columnas={columnas} filas={d} claveFila={(r) => r.id} />
        )
      }
    </EstadoConsulta>
  );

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
      {!enLinea ? <p className="text-sm text-ink">{SIN_ACCIONES}</p> : null}
      {conAlerta > 0 ? (
        <Aviso tipo="alerta">
          {conAlerta + (conAlerta === 1 ? " repartidor con documentos vencidos o por vencer" : " repartidores con documentos vencidos o por vencer")}
        </Aviso>
      ) : null}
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
      {revocar ? (
        <DialogoRevocarTelefono
          repartidor={revocar}
          alCerrar={() => setRevocar(null)}
          alRevocado={() => {
            setExito(TEXTOS_TELEFONO.exito);
            setRevocar(null);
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
  const [municipio, setMunicipio] = useState(TODOS);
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
        municipio_codigo: municipio === TODOS ? null : municipio,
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
          { valor: TODOS, texto: "Todos" },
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
      {crear.isError ? <Aviso tipo="error">{textoFallo(crear.error, FALLO_GUARDAR)}</Aviso> : null}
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
      {corregir.isError ? <Aviso tipo="error">{textoFallo(corregir.error, FALLO_GUARDAR)}</Aviso> : null}
    </Dialogo>
  );
}

/** Tarifas de un repartidor con vigencia y municipio opcional (D-01.6). Las fechas de vigencia son días de calendario. */
export function TarifasRepartidor() {
  const { id = "" } = useParams();
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const repartidores = useRepartidores();
  const consulta = useTarifas(id);
  const municipio = useNombreMunicipio();
  const [dialogo, setDialogo] = useState<{ tarifa: Tarifa | null } | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const repartidor = repartidores.data?.find((r) => r.id === id);

  const columnas: ColumnaTabla<Tarifa>[] = [
    { clave: "valor", titulo: "Valor por entrega", numerica: true, celda: (t) => pesos(t.valor) },
    { clave: "desde", titulo: "Vigente desde", celda: (t) => t.vigente_desde },
    { clave: "hasta", titulo: "Vigente hasta", celda: (t) => t.vigente_hasta ?? "Sin fin" },
    {
      clave: "municipio",
      titulo: "Municipio",
      celda: (t) => (t.municipio_codigo === null ? "Todos" : municipio(t.municipio_codigo)),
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

  const cuerpo = (
    <EstadoConsulta consulta={consulta} queCargar="las tarifas">
      {(d) =>
        d.length === 0 ? (
          <EstadoLista
            estado="vacio"
            titulo="Este repartidor aún no tiene tarifas"
            instruccion="Crea una tarifa con su vigencia para que sus entregas se liquiden."
          />
        ) : (
          <Tabla etiqueta="Tarifas" columnas={columnas} filas={d} claveFila={(t) => t.id} />
        )
      }
    </EstadoConsulta>
  );

  const cerrar = () => setDialogo(null);
  const guardado = (t: string) => {
    setExito(t);
    setDialogo(null);
  };

  return (
    <div className="flex flex-col gap-4">
      <Link to={`/consola/repartidores${conCuenta}`} className={ENLACE}>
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
      {!enLinea ? <p className="text-sm text-ink">{SIN_ACCIONES}</p> : null}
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
