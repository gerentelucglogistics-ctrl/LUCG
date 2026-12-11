import { Aviso, Boton, CargaArchivo, Campo, Selector, Tarjeta, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ListaPaginada } from "../lib/componentes";
import {
  relacionEnCurso,
  useCuentasRelacion,
  useDescargarPlantilla,
  useRelaciones,
  useSubirRelacion,
  useYo,
  type EstadoRelacion,
} from "../lib/consultas";
import { fechaCorta, fechaHora } from "../lib/formato";
import { SIN_DESCARGA, TODOS, textoFallo } from "../lib/textos";
import { useEnLinea } from "../lib/useEnLinea";
import { TEXTO_ESTADO_RELACION, textoEstadoRelacion } from "../lib/textosRecepcion";
import { useParamsUrl } from "../lib/useParamsUrl";

const ESTADOS = Object.keys(TEXTO_ESTADO_RELACION) as EstadoRelacion[];
const EXTENSIONES = [".xlsx", ".csv"];
const SIN_SUBIDA = "La subida no está disponible sin conexión.";
const FALLO_SUBIDA = "No pudimos subir la relación. Revisa la conexión e inténtalo de nuevo.";

type Relacion = NonNullable<ReturnType<typeof useRelaciones>["data"]>["items"][number];

const COLUMNAS: ColumnaTabla<Relacion>[] = [
  { clave: "creado", titulo: "Subida", celda: (r) => fechaHora(r.creado_en) },
  { clave: "cuenta", titulo: "Cuenta", celda: (r) => r.cuenta_nombre },
  { clave: "archivo", titulo: "Archivo", celda: (r) => (r.origen === "CAPTURA" ? "Captura en consola" : (r.nombre_archivo ?? "Sin nombre")) },
  { clave: "anunciada", titulo: "Llegada anunciada", celda: (r) => fechaCorta(r.fecha_anunciada) },
  { clave: "estado", titulo: "Estado", celda: (r) => textoEstadoRelacion(r.estado) },
  { clave: "creados", titulo: "Envíos", numerica: true, celda: (r) => String(r.envios_creados) },
  { clave: "repetidas", titulo: "Repetidas", numerica: true, celda: (r) => String(r.filas_repetidas) },
  { clave: "errores", titulo: "Con error", numerica: true, celda: (r) => String(r.filas_error) },
];

/** El formato lo valida la API; aquí solo se avisa antes de subir un archivo que seguro rechazará. */
function formatoAceptado(nombre: string): boolean {
  const n = nombre.toLowerCase();
  return EXTENSIONES.some((e) => n.endsWith(e));
}

/**
 * Relaciones de llegada (D-01): lista con filtros en la URL y, para quien puede importar, la subida del archivo de la
 * cuenta. La API valida el archivo, crea los envíos y cuenta; la consola solo muestra.
 */
export default function Relaciones() {
  const navegar = useNavigate();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const permisos = useYo().data?.permisos;
  const puedeImportar = permisos?.includes("relaciones.importar") ?? false;
  const cuentaId = params.get("cuenta_id") ?? undefined;
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useRelaciones({ cuenta_id: cuentaId, estado, posicion });
  const hayFiltros = cuentaId !== undefined || estado !== undefined;
  const limpiar = () => poner({ cuenta_id: null, estado: null, posicion: null });

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Relaciones de llegada</h1>
      {puedeImportar ? <SubirRelacion alSubir={(id) => navegar(`/consola/relaciones/${id}${conCuenta}`)} /> : null}
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        {puedeImportar ? (
          <FiltroCuenta valor={cuentaId} alCambiar={(v) => poner({ cuenta_id: v, posicion: null })} />
        ) : null}
        <div className="md:w-60">
          <Selector
            etiqueta="Estado"
            valor={estado ?? TODOS}
            alCambiar={(v) => poner({ estado: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todos" }, ...ESTADOS.map((e) => ({ valor: e, texto: textoEstadoRelacion(e) }))]}
          />
        </div>
        <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
          Limpiar filtros
        </Boton>
      </div>
      <ListaPaginada
        consulta={consulta}
        etiqueta="Relaciones"
        queCargar="las relaciones"
        columnas={COLUMNAS}
        claveFila={(r) => r.id}
        alActivarFila={(r) => navegar(`/consola/relaciones/${r.id}${conCuenta}`)}
        alPaginar={(p) => poner({ posicion: String(p) })}
        encima={(d) =>
          d.items.some((r) => relacionEnCurso(r.estado)) ? (
            <Aviso tipo="info">Hay una relación procesándose. Esta lista se actualiza sola.</Aviso>
          ) : null
        }
        vacio={
          hayFiltros
            ? { titulo: "Ninguna relación coincide", instruccion: "Cambia la cuenta o el estado, o limpia los filtros." }
            : {
                titulo: "Aún no hay relaciones de llegada",
                instruccion: puedeImportar
                  ? "Sube el archivo de la cuenta con los envíos que van a llegar."
                  : "El coordinador sube la relación de llegada de cada cuenta.",
              }
        }
      />
    </div>
  );
}

/** Filtro por cuenta: las mismas cuentas que suben relaciones, según la API. */
function FiltroCuenta({ valor, alCambiar }: { valor: string | undefined; alCambiar: (v: string | null) => void }) {
  const cuentas = useCuentasRelacion();
  return (
    <div className="md:w-60">
      <Selector
        etiqueta="Cuenta"
        valor={valor ?? TODOS}
        alCambiar={(v) => alCambiar(v === TODOS ? null : v)}
        opciones={[{ valor: TODOS, texto: "Todas" }, ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))]}
      />
    </div>
  );
}

/** Formulario de subida: cuenta (de la API), fecha anunciada y archivo .xlsx o .csv. */
function SubirRelacion({ alSubir }: { alSubir: (id: string) => void }) {
  const enLinea = useEnLinea();
  const cuentas = useCuentasRelacion();
  const subir = useSubirRelacion();
  const plantilla = useDescargarPlantilla();
  const [cuentaId, setCuentaId] = useState("");
  const [fecha, setFecha] = useState("");
  const [archivo, setArchivo] = useState<File | null>(null);
  const formatoMalo = archivo !== null && !formatoAceptado(archivo.name);
  const listo = cuentaId !== "" && fecha !== "" && archivo !== null && !formatoMalo;

  function enviar() {
    if (!listo || !archivo) return;
    subir.mutate({ archivo, cuentaId, fechaAnunciada: fecha }, { onSuccess: (creada) => alSubir(creada.id) });
  }

  return (
    <Tarjeta className="flex flex-col gap-4">
      <div className="flex flex-col gap-1 md:flex-row md:items-center md:justify-between">
        <h2 className="text-xl font-bold text-navy-900">Subir relación</h2>
        <Boton
          variante="secundario"
          ocupado={plantilla.isPending}
          disabled={!enLinea || plantilla.isPending}
          onClick={() => plantilla.mutate()}
        >
          Descargar plantilla
        </Boton>
      </div>
      {!enLinea ? <p className="text-sm text-ink">{SIN_DESCARGA}</p> : null}
      {plantilla.isError ? <Aviso tipo="error">No pudimos descargar la plantilla. Inténtalo de nuevo.</Aviso> : null}
      {cuentas.isSuccess && cuentas.data.length === 0 ? (
        <Aviso tipo="alerta">No hay cuentas que suban relaciones. Las cuentas IMILE llegan por su conector.</Aviso>
      ) : null}
      {cuentas.isError ? <Aviso tipo="error">No pudimos cargar las cuentas. Recarga la página.</Aviso> : null}
      <div className="grid gap-3 md:grid-cols-2">
        <Selector
          etiqueta="Cuenta de la relación"
          valor={cuentaId}
          alCambiar={setCuentaId}
          opciones={(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))}
        />
        <Campo etiqueta="Fecha anunciada de llegada" type="date" value={fecha} onChange={(e) => setFecha(e.target.value)} />
      </div>
      <CargaArchivo
        alElegir={setArchivo}
        aceptar={EXTENSIONES.join(",")}
        texto="Arrastra aquí la relación de llegada (.xlsx o .csv) o selecciónala"
        etiquetaArchivo="Archivo de la relación"
        deshabilitado={!enLinea}
        motivoDeshabilitado={SIN_SUBIDA}
      />
      {archivo ? (
        <p className="text-base text-ink" data-testid="archivo-nombre">
          {archivo.name}
        </p>
      ) : null}
      {formatoMalo ? <Aviso tipo="alerta">El archivo debe ser .xlsx o .csv. Usa la plantilla de LUCG.</Aviso> : null}
      {subir.isError ? <Aviso tipo="error">{textoFallo(subir.error, FALLO_SUBIDA)}</Aviso> : null}
      <div>
        <Boton ocupado={subir.isPending} disabled={!listo || !enLinea || subir.isPending} onClick={enviar}>
          {subir.isPending ? "Subiendo…" : "Subir relación"}
        </Boton>
      </div>
    </Tarjeta>
  );
}
