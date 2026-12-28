import { AvisoSinConexion, Boton, HojaLateral, SelectorCuenta, cn, textoCuenta } from "@lucg/ui";
import { Menu } from "lucide-react";
import { useState } from "react";
import { Navigate, NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import logo from "../../../../brand/LUCG_Logistics_logo_transparente.svg?url";
import { EstadoConsulta, SinPermiso } from "./lib/componentes";
import { EstadoCuentas } from "./lib/ConConector";
import { usaConectorImile } from "./lib/conector";
import { useContadorPlazos, useResumenConflictos, useYo } from "./lib/consultas";
import { useSalir } from "./lib/useSalir";
import { SIN_CONEXION } from "./lib/textos";
import { TEXTOS_CONFLICTOS } from "./lib/textosConflictos";
import { textoContadorPlazos } from "./lib/textosOperacion";
import { useCuenta } from "./lib/useCuenta";
import { useEnLinea } from "./lib/useEnLinea";
import { rutasConsola, type RutaConsola } from "./rutas";

/**
 * Secciones que la bodega no puede ver (2.1; 4.3, D-09): no se muestran mientras `/yo` carga, para que no aparezcan y
 * desaparezcan.
 */
const SECCIONES_OCULTAS_AL_CARGAR = ["Inicio", "Administración"];

/**
 * Entradas del menú que el usuario puede usar según `/yo.permisos` y el conector de la cuenta elegida. Es comodidad, no
 * seguridad (Pitfall 11): la API responde 403 o 409 por sí sola. Las entradas con `conector` salen solo si la cuenta lo
 * usa, también mientras `/yo` carga; el permiso no se filtra hasta tener `/yo`, salvo en `SECCIONES_OCULTAS_AL_CARGAR`.
 */
function entradasDeMenu(permisos: readonly string[] | undefined, conConector: boolean): RutaConsola[] {
  return rutasConsola.filter((r) => {
    if (r.oculta || (r.conector && !conConector)) return false;
    if (permisos === undefined) return !SECCIONES_OCULTAS_AL_CARGAR.includes(r.seccion);
    return r.permiso === undefined || permisos.includes(r.permiso);
  });
}

/**
 * Índice de la consola: con `operacion.ver` abre «Operación» con cualquier cuenta (4.3, D-06). Sin él (D-11 de 3.5.1),
 * con una cuenta que usa el conector abre la primera entrada del menú; sin conector, «Buscar envío» o, sin ese permiso,
 * la primera visible. Así la bodega no aterriza en el tablero IMILE que su rol no puede
 * ver (Pitfall 10) ni espera la lista de cuentas, que la API le niega. Sin ninguna entrada permitida muestra «Sin permiso».
 */
export function IndiceConsola() {
  const yo = useYo();
  const [params] = useSearchParams();
  const { cuentaId, cuenta, cuentas } = useCuenta();
  return (
    <EstadoConsulta consulta={yo} queCargar="tu perfil" forma="tarjetas">
      {({ permisos }) => {
        const faltaLista = permisos?.includes("cuentas.ver") && !cuentas.data && !cuentas.isError;
        // Con lista se espera además a que `?cuenta=` esté escrita: si se navega antes, esa escritura devuelve a /consola.
        const faltaCuenta = Boolean(cuentas.data?.length) && (!cuenta || params.get("cuenta") !== cuentaId);
        if (faltaLista || faltaCuenta) return <EstadoCuentas />;
        const conConector = usaConectorImile(cuenta);
        const entradas = entradasDeMenu(permisos, conConector);
        const entrada = (path: string) => entradas.find((r) => r.path === path);
        // Sin `permisos` en `/yo` la sección «Inicio» ya viene filtrada, así que `operacion` solo está con su permiso.
        const destino = entrada("operacion") ?? (conConector ? undefined : entrada("envios")) ?? entradas[0];
        const search = cuentaId ? `?${new URLSearchParams({ cuenta: cuentaId })}` : "";
        return destino ? <Navigate to={{ pathname: destino.path, search }} replace /> : <SinPermiso />;
      }}
    </EstadoConsulta>
  );
}

/** Cifra de un contador del menú, con su frase para el lector de pantalla. Con 0 no se pinta. */
function Insignia({ cantidad, texto }: { cantidad: number; texto: string }) {
  if (cantidad === 0) return null;
  return (
    <span className="ml-auto inline-flex min-w-6 items-center justify-center rounded-full bg-navy-900 px-2 text-sm font-bold text-white tabular-nums">
      <span aria-hidden="true">{cantidad}</span>
      <span className="sr-only">{texto}</span>
    </span>
  );
}

/**
 * Conflictos abiertos (D-04 de 3.5). Los contadores solo se piden con su permiso ya confirmado en `/yo` (Pitfall 11):
 * mientras carga, el menú no filtra «Rutas» pero no pide nada.
 */
function ContadorConflictos({ habilitado }: { habilitado: boolean }) {
  const { data } = useResumenConflictos({}, habilitado);
  const abiertos = habilitado ? (data?.abiertos ?? 0) : 0;
  return <Insignia cantidad={abiertos} texto={`${TEXTOS_CONFLICTOS.conflictosAbiertos(abiertos)} abiertos`} />;
}

/** Envíos «Por atender»: vencidos más por vencer sin asignar, de todas las cuentas (4.3, D-15). */
function ContadorPlazos({ habilitado }: { habilitado: boolean }) {
  const { data } = useContadorPlazos(habilitado);
  const porAtender = habilitado ? (data?.por_atender ?? 0) : 0;
  return <Insignia cantidad={porAtender} texto={textoContadorPlazos(porAtender)} />;
}

const CONTADORES = { conflictos: ContadorConflictos, plazos: ContadorPlazos };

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
            .map(({ path, texto, Icono, contador, permiso }) => {
              const Contador = contador ? CONTADORES[contador] : null;
              return (
                <NavLink
                  key={path}
                  to={`/consola/${path}${conCuenta}`}
                  // Solo los tableros son coincidencia exacta: en un detalle (`imile/importaciones/:id`, `pqr/:id`) su
                  // sección sigue resaltada.
                  end={path === "imile" || path === "operacion"}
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
                  {Contador ? (
                    <Contador habilitado={permiso !== undefined && (permisos?.includes(permiso) ?? false)} />
                  ) : null}
                </NavLink>
              );
            })}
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
      <header className="flex h-16 items-center justify-between gap-3 border-b border-line bg-white px-4">
        <div className="flex shrink-0 items-center gap-2">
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
        {/* En un teléfono el nombre de la cuenta se corta antes de ensanchar la página; el usuario sale desde 768 px. La
            etiqueta va al lado del selector (encima no cabe en los 64 px) y en un teléfono solo la oye el lector. */}
        <div className="flex min-w-0 items-center gap-3">
          {cuentaId && cuentas.data && cuentas.data.length > 1 ? (
            <div className="min-w-0 max-sm:[&_label]:sr-only [&>div]:flex-row [&>div]:items-center [&_button]:w-full [&_button]:min-w-0 [&_button>span:first-child]:truncate">
              <SelectorCuenta
                cuentas={cuentas.data.map((c) => ({ id: c.id, nombre: c.nombre, contratoVigente: c.contrato_vigente }))}
                valor={cuentaId}
                alCambiar={elegir}
              />
            </div>
          ) : cuenta ? (
            // Con una sola cuenta no hay nada que elegir: texto fijo (D-09 de 3.5.1).
            <span className="min-w-0 truncate text-sm text-ink">
              {textoCuenta(cuenta.nombre, cuenta.contrato_vigente)}
            </span>
          ) : null}
          <span className="hidden max-w-48 truncate text-sm text-ink md:inline">{yo.data?.nombre ?? ""}</span>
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
