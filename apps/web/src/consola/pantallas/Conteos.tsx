import { Aviso, Boton, Dialogo, GrupoOpciones, Selector, type ColumnaTabla } from "@lucg/ui";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import {
  useAbrirConteo,
  useBodegasInventario,
  useConteos,
  useCuentasFiltro,
  useYo,
  useZonasBodega,
  type EstadoConteo,
} from "../lib/consultas";
import { ErrorApi } from "../lib/errores";
import { fechaHora } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import { codigoError, TEXTO_ESTADO_CONTEO, textoAlcance, textoErrorBodega } from "../lib/textosBodega";
import { useEnLinea } from "../lib/useEnLinea";
import { useParamsUrl } from "../lib/useParamsUrl";

// Inventario (D-07): lista de conteos y apertura por alcance. La API decide qué bodegas, cuentas y zonas valen, si ya hay
// un conteo abierto con el mismo alcance y los totales del reporte congelado (regla 5); aquí solo se muestra.

type Resumen = NonNullable<ReturnType<typeof useConteos>["data"]>["items"][number];
type Alcance = "BODEGA" | "CUENTA" | "ZONA";

const ESTADOS = Object.keys(TEXTO_ESTADO_CONTEO) as EstadoConteo[];

// Mapa estático para Tailwind. Regla de lucg-ui: el texto va en ink, el color solo en el punto.
const PUNTO_ESTADO: Record<EstadoConteo, string> = {
  ABIERTO: "bg-estado-info",
  CERRADO: "bg-estado-ok",
  ANULADO: "bg-estado-error",
};

/** Ruta de un conteo en la consola. */
function rutaConteo(id: string, conCuenta: string): string {
  return `/consola/bodega/conteos/${id}${conCuenta}`;
}

/** Estado del conteo con su punto de color; el nombre siempre en texto (nunca solo color). */
export function EstadoConteoInsignia({ estado }: { estado: EstadoConteo }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm font-bold text-ink">
      <span className={`size-2.5 shrink-0 rounded-full ${PUNTO_ESTADO[estado]}`} aria-hidden="true" />
      {TEXTO_ESTADO_CONTEO[estado] ?? estado}
    </span>
  );
}

/** Totales del reporte congelado tal como los dio la API (solo un conteo cerrado los trae). */
function textoTotales(totales: Resumen["totales"]): string {
  if (!totales) return "—";
  return [
    `${totales.PRESENTE ?? 0} presentes`,
    `${totales.NO_ENCONTRADO ?? 0} no encontrados`,
    `${totales.FUERA_DE_INVENTARIO ?? 0} fuera de inventario`,
  ].join(" · ");
}

export default function Conteos() {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const puedeContar = useYo().data?.permisos.includes("inventario.contar") ?? false;
  // Un estado desconocido de la URL no llega a la API.
  const estado = ESTADOS.find((e) => e === params.get("estado"));
  const consulta = useConteos({ estado, posicion });
  const [abrir, setAbrir] = useState(false);

  const columnas: ColumnaTabla<Resumen>[] = [
    {
      clave: "numero",
      titulo: "Número",
      numerica: true,
      celda: (c) => (
        <Link to={rutaConteo(c.id, conCuenta)} className={ENLACE}>
          {c.numero}
        </Link>
      ),
    },
    { clave: "bodega", titulo: "Bodega", celda: (c) => c.bodega },
    { clave: "alcance", titulo: "Alcance", celda: (c) => textoAlcance(c) },
    { clave: "estado", titulo: "Estado", celda: (c) => <EstadoConteoInsignia estado={c.estado} /> },
    { clave: "abierto_por", titulo: "Abierto por", celda: (c) => c.abierto_por_nombre ?? "—" },
    { clave: "abierto_en", titulo: "Abierto en", celda: (c) => fechaHora(c.abierto_en) },
    { clave: "totales", titulo: "Totales del reporte", celda: (c) => textoTotales(c.totales) },
  ];

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">Inventario</h1>
          <p className="text-sm text-muted">Conteos físicos de bodega. Al cerrar, el reporte compara lo leído con lo que debía estar.</p>
        </div>
        {puedeContar ? (
          <Boton disabled={!enLinea} onClick={() => setAbrir(true)}>
            Abrir conteo
          </Boton>
        ) : null}
      </div>
      {puedeContar ? <LineaSinConexion /> : null}
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta="Estado"
            valor={estado ?? TODOS}
            alCambiar={(v) => poner({ estado: v === TODOS ? null : v, posicion: null })}
            opciones={[{ valor: TODOS, texto: "Todos" }, ...ESTADOS.map((e) => ({ valor: e, texto: TEXTO_ESTADO_CONTEO[e] }))]}
          />
        </div>
      </div>
      <ListaPaginada
        consulta={consulta}
        etiqueta="Conteos de inventario"
        queCargar="los conteos"
        columnas={columnas}
        claveFila={(c) => c.id}
        alActivarFila={(c) => navegar(rutaConteo(c.id, conCuenta))}
        alPaginar={(p) => poner({ posicion: String(p) })}
        vacio={
          estado
            ? {
                titulo: "Ningún conteo coincide",
                instruccion: "Cambia el estado o muestra todos los conteos.",
                accion: (
                  <Boton variante="secundario" onClick={() => poner({ estado: null, posicion: null })}>
                    Ver todos
                  </Boton>
                ),
              }
            : {
                titulo: "Aún no hay conteos",
                instruccion: puedeContar
                  ? "Toca «Abrir conteo», elige la bodega y el alcance y escanea los bultos."
                  : "Los conteos aparecen aquí cuando la bodega abre uno.",
              }
        }
      />
      <DialogoAbrirConteo
        abierto={abrir}
        alCerrar={() => setAbrir(false)}
        alAbierto={(id) => navegar(rutaConteo(id, conCuenta))}
        alVerAbiertos={() => {
          setAbrir(false);
          poner({ estado: "ABIERTO", posicion: null });
        }}
      />
    </div>
  );
}

type PropsDialogo = {
  abierto: boolean;
  alCerrar: () => void;
  alAbierto: (id: string) => void;
  alVerAbiertos: () => void;
};

/** Monta el contenido solo al abrir: una `Idempotency-Key` por apertura, fija en los reintentos (regla 4). */
function DialogoAbrirConteo(props: PropsDialogo) {
  return props.abierto ? <ContenidoAbrir {...props} /> : null;
}

const OPCIONES_ALCANCE = [
  { valor: "BODEGA", texto: "Toda la bodega", detalle: "Todos los bultos que deben estar en la bodega." },
  { valor: "CUENTA", texto: "Una cuenta", detalle: "Solo los bultos de una cuenta." },
  { valor: "ZONA", texto: "Una zona", detalle: "Solo los bultos clasificados en una zona." },
];

function ContenidoAbrir({ alCerrar, alAbierto, alVerAbiertos }: PropsDialogo) {
  const { conCuenta } = useParamsUrl();
  const enLinea = useEnLinea();
  const [clave] = useState(() => crypto.randomUUID());
  const bodegas = useBodegasInventario();
  const cuentas = useCuentasFiltro("inventario");
  const zonas = useZonasBodega();
  const abrir = useAbrirConteo();
  const [bodegaElegida, setBodega] = useState<string | null>(null);
  const [alcance, setAlcance] = useState<Alcance>("BODEGA");
  const [cuenta, setCuenta] = useState("");
  const [zona, setZona] = useState("");

  // La principal viene primero (API): queda preseleccionada.
  const bodega = bodegaElegida ?? bodegas.data?.[0]?.id ?? "";
  const filtroListo = alcance === "BODEGA" || (alcance === "CUENTA" ? cuenta !== "" : zona !== "");
  const listo = bodega !== "" && filtroListo && enLinea && !abrir.isPending;

  function guardar() {
    if (!listo) return;
    abrir.mutate(
      {
        bodega_id: bodega,
        filtro_cuenta_id: alcance === "CUENTA" ? cuenta : null,
        filtro_zona_id: alcance === "ZONA" ? zona : null,
        clave,
      },
      { onSuccess: (c) => alAbierto(c.id) },
    );
  }

  const yaAbierto = codigoError(abrir.error) === "CONTEO_YA_ABIERTO";
  const idAbierto = yaAbierto && abrir.error instanceof ErrorApi ? abrir.error.extra?.conteo_id : undefined;

  return (
    <Dialogo
      abierto
      alCambiarAbierto={(a) => (a ? undefined : alCerrar())}
      titulo="Abrir conteo"
      descripcion="Elige la bodega y qué se va a contar. Durante el conteo solo se escanean los bultos que están en la bodega."
      pie={
        <>
          <Boton variante="secundario" onClick={alCerrar}>
            Cancelar
          </Boton>
          <Boton ocupado={abrir.isPending} disabled={!listo} onClick={guardar}>
            Abrir conteo
          </Boton>
        </>
      }
    >
      <Selector
        etiqueta="Bodega"
        valor={bodega}
        alCambiar={setBodega}
        disabled={bodegas.isPending}
        ayuda={bodegas.isPending ? "Cargando bodegas…" : undefined}
        opciones={(bodegas.data ?? []).map((b) => ({ valor: b.id, texto: b.nombre }))}
      />
      {bodegas.isError ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" onClick={() => void bodegas.refetch()}>
              Reintentar
            </Boton>
          }
        >
          No pudimos cargar las bodegas.
        </Aviso>
      ) : null}
      <GrupoOpciones etiqueta="Qué se cuenta" opciones={OPCIONES_ALCANCE} valor={alcance} alCambiar={(v) => setAlcance(v as Alcance)} />
      {alcance === "CUENTA" ? (
        <Selector
          etiqueta="Cuenta"
          valor={cuenta}
          alCambiar={setCuenta}
          disabled={cuentas.isPending}
          opciones={(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre }))}
        />
      ) : null}
      {alcance === "CUENTA" && cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      {alcance === "ZONA" ? (
        <Selector
          etiqueta="Zona"
          valor={zona}
          alCambiar={setZona}
          disabled={zonas.isPending}
          opciones={(zonas.data ?? []).map((z) => ({ valor: z.id, texto: z.nombre }))}
        />
      ) : null}
      <LineaSinConexion />
      {abrir.isError ? (
        <Aviso tipo="error">
          <span className="block">{textoErrorBodega(abrir.error, "No pudimos abrir el conteo. Revisa la conexión e inténtalo de nuevo.")}</span>
          {yaAbierto ? (
            typeof idAbierto === "string" ? (
              <Link to={rutaConteo(idAbierto, conCuenta)} className={ENLACE}>
                Ir al conteo abierto
              </Link>
            ) : (
              <Boton variante="fantasma" onClick={alVerAbiertos}>
                Ver los conteos abiertos
              </Boton>
            )
          ) : null}
        </Aviso>
      ) : null}
    </Dialogo>
  );
}
