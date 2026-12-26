import { Boton, Selector, type ColumnaTabla } from "@lucg/ui";
import { useNavigate } from "react-router-dom";
import { ErrorCuentas, ListaPaginada } from "../lib/componentes";
import { LIMITE_PAGINA, useCuentasAdmin, usePqrs, useYo, type PqrFila } from "../lib/consultas";
import { fechaCorta } from "../lib/formato";
import { EstadoPqrInsignia, PlazoPqr } from "../lib/InsigniaPqr";
import { TODOS } from "../lib/textos";
import { CLASE_PQR, FILTRO_ESTADO_PQR, FILTRO_PLAZO_PQR, TEXTOS_PQR as T } from "../lib/textosPqr";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl } from "../lib/useParamsUrl";

// Solo presentación (regla 5): el orden, el plazo y los días hábiles los da la API.

/** Valor del filtro «Cuenta» para las PQR que no son de ninguna: en la URL y en la API es `sin_cuenta`. */
const SIN_CUENTA = "sin";

/** De un parámetro de la URL, solo un valor conocido: lo demás no llega a la API. */
function conocido<K extends string>(mapa: Record<K, unknown>, valor: string | null): K | undefined {
  return (Object.keys(mapa) as K[]).find((k) => k === valor);
}

const opciones = <K extends string>(mapa: Record<K, string>) =>
  (Object.entries(mapa) as [K, string][]).map(([valor, texto]) => ({ valor, texto }));

const COLUMNAS: ColumnaTabla<PqrFila>[] = [
  { clave: "numero", titulo: T.columnaNumero, numerica: true, celda: (p) => String(p.numero) },
  { clave: "clase", titulo: T.columnaClase, celda: (p) => CLASE_PQR[p.clase].texto },
  { clave: "envio", titulo: T.columnaEnvio, celda: (p) => p.envio?.guia_lucg ?? "—" },
  { clave: "cuenta", titulo: T.columnaCuenta, celda: (p) => p.cuenta_nombre ?? T.sinCuenta },
  { clave: "recibida", titulo: T.columnaRecibida, celda: (p) => fechaCorta(p.recibida_en) },
  { clave: "plazo", titulo: T.columnaPlazo, celda: (p) => <PlazoPqr plazo={p.plazo} /> },
  { clave: "responsable", titulo: T.columnaResponsable, celda: (p) => p.responsable_nombre ?? "—" },
  { clave: "estado", titulo: T.columnaEstado, celda: (p) => <EstadoPqrInsignia estado={p.estado} /> },
];

/** Lista de PQR (D-01, D-05): las sin cerrar por vencimiento, con los filtros en la URL. */
export default function Pqrs() {
  const navegar = useNavigate();
  const { params, poner, posicion, conCuenta } = useParamsUrl();
  const puedeRegistrar = useYo().data?.permisos.includes("pqr.gestionar") ?? false;
  const cuentas = useCuentasAdmin(undefined, undefined);

  const estado = conocido(FILTRO_ESTADO_PQR, params.get("estado")) ?? "sin_cerrar";
  const plazo = conocido(FILTRO_PLAZO_PQR, params.get("plazo"));
  const clase = conocido(CLASE_PQR, params.get("clase"));
  const sinCuenta = params.get("sin_cuenta") === "true";
  // La API rechaza las dos a la vez: manda «Sin cuenta».
  const cuentaId = sinCuenta ? undefined : (params.get("cuenta_id") ?? undefined);
  const envioId = params.get("envio") ?? undefined;
  const consulta = usePqrs({
    estado,
    plazo,
    clase,
    cuenta_id: cuentaId,
    sin_cuenta: sinCuenta || undefined,
    envio_id: envioId,
    posicion,
  });
  // La API solo da `total` y `filas`: la página pedida completa la forma de las listas paginadas.
  const pagina = consulta.data && {
    items: consulta.data.filas,
    total: consulta.data.total,
    posicion,
    limite: LIMITE_PAGINA,
  };
  const irA = (p: number) => poner({ posicion: String(p) });
  // Mientras se ve la página anterior, sus filas no dicen nada de la pedida.
  useNoQuedarEnPaginaVacia(consulta.isPlaceholderData ? undefined : pagina, posicion, irA);

  const hayFiltros =
    estado !== "sin_cerrar" || sinCuenta || [plazo, clase, cuentaId, envioId].some((v) => v !== undefined);
  const filtrar = (cambios: Record<string, string | null>) => poner({ ...cambios, posicion: null });
  const limpiar = () =>
    filtrar({ estado: null, plazo: null, clase: null, cuenta_id: null, sin_cuenta: null, envio: null });
  const botonLimpiar = (deshabilitado: boolean) => (
    <Boton variante="secundario" onClick={limpiar} disabled={deshabilitado}>
      {T.limpiarFiltros}
    </Boton>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
          <p className="text-sm text-muted">{T.descripcion}</p>
        </div>
        {puedeRegistrar ? <Boton onClick={() => navegar(`/consola/pqr/nueva${conCuenta}`)}>{T.registrar}</Boton> : null}
      </div>
      <div className="flex flex-col gap-3 md:flex-row md:flex-wrap md:items-end">
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroEstado}
            valor={estado}
            alCambiar={(v) => filtrar({ estado: v === "sin_cerrar" ? null : v })}
            opciones={opciones(FILTRO_ESTADO_PQR)}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroPlazo}
            valor={plazo ?? TODOS}
            alCambiar={(v) => filtrar({ plazo: v === TODOS ? null : v })}
            opciones={[{ valor: TODOS, texto: T.todos }, ...opciones(FILTRO_PLAZO_PQR)]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroClase}
            valor={clase ?? TODOS}
            alCambiar={(v) => filtrar({ clase: v === TODOS ? null : v })}
            opciones={[
              { valor: TODOS, texto: T.todas },
              ...Object.entries(CLASE_PQR).map(([valor, c]) => ({ valor, texto: c.texto })),
            ]}
          />
        </div>
        <div className="md:w-60">
          <Selector
            etiqueta={T.filtroCuenta}
            valor={sinCuenta ? SIN_CUENTA : (cuentaId ?? TODOS)}
            alCambiar={(v) =>
              filtrar({
                cuenta_id: v === TODOS || v === SIN_CUENTA ? null : v,
                sin_cuenta: v === SIN_CUENTA ? "true" : null,
              })
            }
            opciones={[
              { valor: TODOS, texto: T.todas },
              ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
              { valor: SIN_CUENTA, texto: T.sinCuenta },
            ]}
          />
        </div>
        {botonLimpiar(!hayFiltros)}
      </div>
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      {envioId ? (
        <div className="flex flex-wrap items-center gap-3 text-sm text-ink">
          <span>{T.soloDeUnEnvio}</span>
          <Boton variante="fantasma" onClick={() => filtrar({ envio: null })}>
            {T.verTodas}
          </Boton>
        </div>
      ) : null}
      <ListaPaginada
        consulta={{ ...consulta, data: pagina }}
        etiqueta={T.titulo}
        queCargar="las PQR"
        columnas={COLUMNAS}
        claveFila={(p) => p.id}
        desplazable
        alActivarFila={(p) => navegar(`/consola/pqr/${p.id}${conCuenta}`)}
        alPaginar={irA}
        vacio={hayFiltros ? { ...T.vacioFiltros, accion: botonLimpiar(false) } : T.vacio}
      />
    </div>
  );
}
