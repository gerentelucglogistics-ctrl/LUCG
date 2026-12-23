import { AvisoSinConexion, Boton, EstadoLista, HojaLateral, SelectorCuenta, cn } from "@lucg/ui";
import { Menu } from "lucide-react";
import { useState } from "react";
import { Navigate, NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import logo from "../../../../brand/LUCG_Logistics_logo_transparente.svg?url";
import { EstadoConsulta, SinPermiso } from "./lib/componentes";
import { usaConectorImile } from "./lib/conector";
import { useResumenConflictos, useYo } from "./lib/consultas";
import { useSalir } from "./lib/useSalir";
import { SIN_CONEXION } from "./lib/textos";
import { TEXTOS_CONFLICTOS } from "./lib/textosConflictos";
import { useCuenta } from "./lib/useCuenta";
import { useEnLinea } from "./lib/useEnLinea";
import { rutasConsola, type RutaConsola } from "./rutas";

/** Sección de las pantallas de 2.1: no existía antes, así que no se muestra mientras `/yo` carga (evita el parpadeo). */
const SECCION_ADMINISTRACION = "Administración";

/**
 * Entradas del menú que el usuario puede usar según `/yo.permisos` y el conector de la cuenta elegida. Es comodidad, no
 * seguridad (Pitfall 11): la API responde 403 o 409 por sí sola. Las entradas con `conector` salen solo si la cuenta lo
 * usa, también mientras `/yo` carga; el permiso no se filtra hasta tener `/yo`, salvo en la sección de administración.
 */
function entradasDeMenu(permisos: readonly string[] | undefined, conConector: boolean): RutaConsola[] {
  return rutasConsola.filter((r) => {
    if (r.oculta || (r.conector && !conConector)) return false;
    if (permisos === undefined) return r.seccion !== SECCION_ADMINISTRACION;
    return r.permiso === undefined || permisos.includes(r.permiso);
  });
}

/**
 * Índice de la consola (D-11 de 3.5.1): con una cuenta que usa el conector abre la primera entrada del menú; sin él,
 * «Buscar envío» o, sin ese permiso, la primera visible. Así la bodega no aterriza en el tablero IMILE que su rol no puede
 * ver (Pitfall 10) ni espera la lista de cuentas, que la API le niega. Sin ninguna entrada permitida muestra «Sin permiso».
 */
export function IndiceConsola() {
  const yo = useYo();
  const enLinea = useEnLinea();
  const [params] = useSearchParams();
  const { cuentaId, cuenta, cuentas } = useCuenta();
  return (
    <EstadoConsulta consulta={yo} queCargar="tu perfil" forma="tarjetas">
      {({ permisos }) => {
        const faltaLista = permisos?.includes("cuentas.ver") && !cuentas.data && !cuentas.isError;
        // Con lista se espera además a que `?cuenta=` esté escrita: si se navega antes, esa escritura devuelve a /consola.
        const faltaCuenta = Boolean(cuentas.data?.length) && (!cuenta || params.get("cuenta") !== cuentaId);
        if (faltaLista || faltaCuenta) {
          return enLinea ? (
            <EstadoLista estado="cargando" forma="tarjetas" />
          ) : (
            <EstadoLista estado="sin-conexion" mensaje={SIN_CONEXION} />
          );
        }
        const conConector = usaConectorImile(cuenta);
        const entradas = entradasDeMenu(permisos, conConector);
        const destino = (conConector ? undefined : entradas.find((r) => r.path === "envios")) ?? entradas[0];
        const search = cuentaId ? `?${new URLSearchParams({ cuenta: cuentaId })}` : "";
        return destino ? <Navigate to={{ pathname: destino.path, search }} replace /> : <SinPermiso />;
      }}
    </EstadoConsulta>
  );
}

/**
 * Insignia con los conflictos abiertos (D-04). Solo se pide con `conflictos.ver` ya confirmado en `/yo`: mientras carga el
 * menú no filtra, pero el contador no se pide (Pitfall 11). Con 0 no se pinta.
 */
function ContadorConflictos({ habilitado }: { habilitado: boolean }) {
  const abiertos = useResumenConflictos({}, habilitado).data?.abiertos ?? 0;
  if (!habilitado || abiertos === 0) return null;
  return (
    <span className="ml-auto inline-flex min-w-6 items-center justify-center rounded-full bg-navy-900 px-2 text-sm font-bold text-white tabular-nums">
      <span aria-hidden="true">{abiertos}</span>
      <span className="sr-only">{`${TEXTOS_CONFLICTOS.conflictosAbiertos(abiertos)} abiertos`}</span>
    </span>
  );
}

function Navegacion({
  alNavegar,
  entradas,
  permisos,
}: {
  alNavegar?: () => void;
  entradas: RutaConsola[];
  permisos: readonly string[] | undefined;
}) {
  const secciones = [...new Set(entradas.map((r) => r.seccion))];
  // `?cuenta=` viaja en cada enlace: sin él, cada clic del menú volvería a la cuenta por defecto.
  const { search } = useLocation();
  const cuenta = new URLSearchParams(search).get("cuenta");
  const conCuenta = cuenta ? `?${new URLSearchParams({ cuenta })}` : "";
  return (
    <nav aria-label="Principal" className="flex flex-col gap-4">
      {secciones.map((seccion) => (
        <div key={seccion} className="flex flex-col gap-1">
          <p className="px-3 text-sm font-bold text-muted">{seccion}</p>
          {entradas
            .filter((r) => r.seccion === seccion)
            .map(({ path, texto, Icono, contador, permiso }) => (
              <NavLink
                key={path}
                to={`/consola/${path}${conCuenta}`}
                // Solo el tablero es coincidencia exacta: en un detalle (`imile/importaciones/:id`) su sección sigue resaltada.
                end={path === "imile"}
                onClick={alNavegar}
                className={({ isActive }) =>
                  cn(
                    "relative flex h-11 items-center gap-3 rounded-control px-3 text-sm text-ink hover:bg-navy-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco",
                    isActive && "bg-navy-50 font-bold before:absolute before:inset-y-0 before:left-0 before:w-1 before:bg-brand-700",
                  )
                }
              >
                <Icono className="size-5 shrink-0" aria-hidden="true" />
                {texto}
                {contador === "conflictos" ? (
                  <ContadorConflictos habilitado={permiso !== undefined && (permisos?.includes(permiso) ?? false)} />
                ) : null}
              </NavLink>
            ))}
        </div>
      ))}
    </nav>
  );
}

/** Marco de la consola: cabecera de 64 px, barra lateral de 240 px y hoja lateral bajo 1024 px. */
export default function Marco() {
  const [menuAbierto, setMenuAbierto] = useState(false);
  const enLinea = useEnLinea();
  const yo = useYo();
  const salir = useSalir();
  const { cuentaId, cuenta, cuentas, elegir } = useCuenta();
  const entradas = entradasDeMenu(yo.data?.permisos, usaConectorImile(cuenta));

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex h-16 items-center justify-between border-b border-line bg-white px-4">
        <div className="flex items-center gap-2">
          <Boton
            variante="fantasma"
            tamano="icono-consola"
            aria-label="Abrir menú"
            className="lg:hidden"
            onClick={() => setMenuAbierto(true)}
          >
            <Menu className="size-5" aria-hidden="true" />
          </Boton>
          <img src={logo} alt="LUCG LOGISTICS" className="h-10 w-auto" />
        </div>
        <div className="flex items-center gap-3">
          {cuentaId && cuentas.data && cuentas.data.length > 1 ? (
            <SelectorCuenta
              cuentas={cuentas.data.map((c) => ({ id: c.id, nombre: c.nombre, contratoVigente: c.contrato_vigente }))}
              valor={cuentaId}
              alCambiar={elegir}
            />
          ) : cuenta ? (
            // Con una sola cuenta no hay nada que elegir: texto fijo (D-09 de 3.5.1).
            <span className="text-sm text-ink">
              {cuenta.contrato_vigente ? cuenta.nombre : `${cuenta.nombre} (sin contrato vigente)`}
            </span>
          ) : null}
          <span className="text-sm text-ink">{yo.data?.usuario ?? ""}</span>
          <Boton variante="fantasma" onClick={() => void salir()}>
            Salir
          </Boton>
        </div>
      </header>
      <div className="flex flex-1">
        <aside className="hidden w-60 shrink-0 bg-paper p-4 lg:block">
          <Navegacion entradas={entradas} permisos={yo.data?.permisos} />
        </aside>
        <main className="min-w-0 flex-1 bg-paper p-4 lg:p-8">
          <div className="mx-auto flex max-w-[1280px] flex-col gap-4">
            {enLinea ? null : (
              <AvisoSinConexion>{SIN_CONEXION}</AvisoSinConexion>
            )}
            <Outlet />
          </div>
        </main>
      </div>
      <HojaLateral abierta={menuAbierto} alCambiarAbierta={setMenuAbierto} titulo="Menú">
        <Navegacion entradas={entradas} permisos={yo.data?.permisos} alNavegar={() => setMenuAbierto(false)} />
      </HojaLateral>
    </div>
  );
}
