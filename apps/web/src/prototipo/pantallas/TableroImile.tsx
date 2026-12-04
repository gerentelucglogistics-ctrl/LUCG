import {
  Boton,
  EstadoLista,
  InsigniaEstado,
  InsigniaMarca,
  Selector,
  SemaforoPlazo,
  Tabla,
  TarjetaIndicador,
  useEstadoDemo,
  type ColumnaTabla,
} from "@lucg/ui";
import { useNavigate, useSearchParams } from "react-router-dom";
import { INDICADORES_IMILE, PENDIENTES_IMILE } from "../datos/envios";
import type { EnvioFalso } from "../datos/tipos";
import { NOMBRE_GRUPO, NOMBRE_NIVEL, quitarDemo, textoMarca } from "../etiquetas";

const TODOS = "todos";

const COLUMNAS: ColumnaTabla<EnvioFalso>[] = [
  { clave: "guia", titulo: "Guía IMILE", celda: (e) => e.guia_imile },
  { clave: "municipio", titulo: "Municipio", celda: (e) => e.municipio },
  { clave: "estado", titulo: "Estado", celda: (e) => <InsigniaEstado nombre={e.estado_nombre} grupo={e.grupo} /> },
  { clave: "recibido", titulo: "Recibido", celda: (e) => e.recibido_texto },
  { clave: "antiguedad", titulo: "Antigüedad", celda: (e) => e.antiguedad_texto },
  {
    clave: "plazo",
    titulo: "Plazo",
    celda: (e) => (
      <SemaforoPlazo
        compacto
        nivel={e.semaforo.nivel}
        fechaLimite={e.semaforo.fecha_limite_texto}
        tiempoRestante={e.semaforo.tiempo_restante_texto}
      />
    ),
  },
  { clave: "repartidor", titulo: "Repartidor", celda: (e) => e.repartidor ?? "Sin asignar" },
  {
    clave: "marcas",
    titulo: "Marcas",
    celda: (e) =>
      e.marcas.length === 0 ? (
        "—"
      ) : (
        <span className="flex flex-wrap gap-1">
          {e.marcas.map((m) => (
            <InsigniaMarca key={m} texto={textoMarca(m)} />
          ))}
        </span>
      ),
  },
];

// Los grupos y municipios del filtro salen de los propios datos; el navegador no calcula nada más (D-04).
const GRUPOS = [...new Set(PENDIENTES_IMILE.map((e) => e.grupo))];
const MUNICIPIOS = [...new Set(PENDIENTES_IMILE.map((e) => e.municipio))].sort((a, b) => a.localeCompare(b, "es"));

export default function TableroImile() {
  const [params, setParams] = useSearchParams();
  const navegar = useNavigate();
  const demo = useEstadoDemo();

  const grupo = params.get("grupo") ?? TODOS;
  const municipio = params.get("municipio") ?? TODOS;
  const semaforo = params.get("semaforo") ?? TODOS;

  // T-00.3-54: los valores de la URL solo se comparan con los de los datos; uno desconocido no coincide con nada.
  const filas = PENDIENTES_IMILE.filter(
    (e) =>
      (grupo === TODOS || e.grupo === grupo) &&
      (municipio === TODOS || e.municipio === municipio) &&
      (semaforo === TODOS || e.semaforo.nivel === semaforo),
  );
  const hayFiltros = grupo !== TODOS || municipio !== TODOS || semaforo !== TODOS;

  function poner(clave: string, valor: string) {
    const siguiente = new URLSearchParams(params);
    if (valor === TODOS) siguiente.delete(clave);
    else siguiente.set(clave, valor);
    setParams(siguiente, { replace: true });
  }

  function limpiar() {
    const siguiente = new URLSearchParams(params);
    for (const clave of ["grupo", "municipio", "semaforo"]) siguiente.delete(clave);
    setParams(siguiente, { replace: true });
  }

  const cargarArchivo = () => navegar("/prototipo/consola/imile/carga");
  const botonCargar = <Boton onClick={cargarArchivo}>Cargar archivo</Boton>;

  function lista() {
    if (demo === "cargando") return <EstadoLista estado="cargando" forma="tabla" />;
    if (demo === "error") {
      return (
        <EstadoLista
          estado="error"
          mensaje="No pudimos cargar los pendientes de IMILE. Revisa la conexión y toca «Reintentar»."
          alReintentar={() => quitarDemo(params, setParams)}
        />
      );
    }
    if (demo === "vacio") {
      return (
        <EstadoLista
          estado="vacio"
          titulo="No hay envíos pendientes de IMILE"
          instruccion="Carga el archivo de llegada del día para ver aquí los envíos y sus plazos."
          accion={botonCargar}
        />
      );
    }
    if (filas.length === 0) {
      return (
        <EstadoLista
          estado="vacio"
          titulo="Ningún envío coincide con los filtros"
          accion={
            <Boton variante="secundario" onClick={limpiar}>
              Limpiar filtros
            </Boton>
          }
        />
      );
    }
    return (
      <Tabla
        etiqueta="Pendientes de IMILE"
        columnas={COLUMNAS}
        filas={filas}
        claveFila={(e) => e.guia_lucg}
        alActivarFila={(e) => navegar(`/prototipo/consola/envios/${encodeURIComponent(e.guia_lucg)}`)}
      />
    );
  }

  const mostrarControles = demo !== "cargando" && demo !== "error" && demo !== "vacio";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <h1 className="text-2xl font-bold text-navy-900">Tablero IMILE</h1>
        {botonCargar}
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div data-testid="indicador-pendientes" className="contents">
          <TarjetaIndicador
            etiqueta="Pendientes de entrega"
            cifra={String(INDICADORES_IMILE.pendientes)}
            alActivar={limpiar}
          />
        </div>
        <div data-testid="indicador-proximos" className="contents">
          <TarjetaIndicador
            etiqueta="Próximos a vencer"
            cifra={String(INDICADORES_IMILE.proximos_a_vencer)}
            alActivar={() => poner("semaforo", "alerta")}
          />
        </div>
        <div data-testid="indicador-vencidos" className="contents">
          <TarjetaIndicador
            etiqueta="Vencidos"
            cifra={String(INDICADORES_IMILE.vencidos)}
            alActivar={() => poner("semaforo", "error")}
          />
        </div>
        <div data-testid="indicador-multa" className="contents">
          <TarjetaIndicador etiqueta="Multa estimada" cifra={INDICADORES_IMILE.multa_estimada_texto} />
        </div>
      </div>

      {mostrarControles ? (
        <div className="flex flex-col gap-3 md:flex-row md:items-end">
          <div className="md:w-60">
            <Selector
              etiqueta="Grupo del panel"
              valor={grupo}
              alCambiar={(v) => poner("grupo", v)}
              opciones={[
                { valor: TODOS, texto: "Todos" },
                ...GRUPOS.map((g) => ({ valor: g, texto: NOMBRE_GRUPO[g] })),
              ]}
            />
          </div>
          <div className="md:w-60">
            <Selector
              etiqueta="Municipio"
              valor={municipio}
              alCambiar={(v) => poner("municipio", v)}
              opciones={[{ valor: TODOS, texto: "Todos" }, ...MUNICIPIOS.map((m) => ({ valor: m, texto: m }))]}
            />
          </div>
          <div className="md:w-60">
            <Selector
              etiqueta="Plazo"
              valor={semaforo}
              alCambiar={(v) => poner("semaforo", v)}
              opciones={[
                { valor: TODOS, texto: "Todos" },
                { valor: "ok", texto: NOMBRE_NIVEL.ok },
                { valor: "alerta", texto: NOMBRE_NIVEL.alerta },
                { valor: "error", texto: NOMBRE_NIVEL.error },
              ]}
            />
          </div>
          <Boton variante="secundario" onClick={limpiar} disabled={!hayFiltros}>
            Limpiar filtros
          </Boton>
        </div>
      ) : null}

      {lista()}
    </div>
  );
}
