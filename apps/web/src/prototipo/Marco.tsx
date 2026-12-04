import { AvisoSinConexion, Boton, HojaLateral, cn, useEstadoDemo } from "@lucg/ui";
import { Calculator, CalendarCheck, FileUp, LayoutDashboard, Menu, ScanLine, Users, type LucideIcon } from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import logo from "../../../../brand/LUCG_Logistics_logo_transparente.svg?url";

type Item = { texto: string; ruta: string; Icono: LucideIcon };
type Seccion = { titulo: string; items: Item[] };

const SECCIONES: Seccion[] = [
  { titulo: "Operación", items: [{ texto: "Recepción por escaneo", ruta: "/prototipo/consola/recepcion", Icono: ScanLine }] },
  {
    titulo: "IMILE",
    items: [
      { texto: "Tablero IMILE", ruta: "/prototipo/consola/imile", Icono: LayoutDashboard },
      { texto: "Carga de archivos", ruta: "/prototipo/consola/imile/carga", Icono: FileUp },
      { texto: "Equivalencias de repartidores", ruta: "/prototipo/consola/imile/equivalencias", Icono: Users },
      { texto: "Liquidación", ruta: "/prototipo/consola/imile/liquidacion", Icono: Calculator },
      { texto: "Cierre de mes", ruta: "/prototipo/consola/imile/cierre", Icono: CalendarCheck },
    ],
  },
];

function Navegacion({ alNavegar }: { alNavegar?: () => void }) {
  return (
    <nav aria-label="Principal" className="flex flex-col gap-4">
      {SECCIONES.map((s) => (
        <div key={s.titulo} className="flex flex-col gap-1">
          <p className="px-3 text-sm font-bold text-muted">{s.titulo}</p>
          {s.items.map(({ texto, ruta, Icono }) => (
            <NavLink
              key={ruta}
              to={ruta}
              end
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
            </NavLink>
          ))}
        </div>
      ))}
    </nav>
  );
}

/** Marco de la consola del prototipo: cabecera de 64 px, barra lateral de 240 px y hoja lateral bajo 1024 px. */
export function Marco() {
  const [menuAbierto, setMenuAbierto] = useState(false);
  const navegar = useNavigate();
  const demo = useEstadoDemo();

  return (
    <div className="flex min-h-[calc(100vh-2rem)] flex-col">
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
          <span className="text-sm text-ink">Usuario de prueba</span>
          <Boton variante="fantasma" onClick={() => navegar("/prototipo/consola/ingreso")}>
            Salir
          </Boton>
        </div>
      </header>
      <div className="flex flex-1">
        <aside className="hidden w-60 shrink-0 bg-paper p-4 lg:block">
          <Navegacion />
        </aside>
        <main className="min-w-0 flex-1 bg-paper p-4 lg:p-8">
          <div className="mx-auto flex max-w-[1280px] flex-col gap-4">
            {demo === "sin-conexion" ? (
              <AvisoSinConexion>
                Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.
              </AvisoSinConexion>
            ) : null}
            <Outlet />
          </div>
        </main>
      </div>
      <HojaLateral abierta={menuAbierto} alCambiarAbierta={setMenuAbierto} titulo="Menú">
        <Navegacion alNavegar={() => setMenuAbierto(false)} />
      </HojaLateral>
    </div>
  );
}
