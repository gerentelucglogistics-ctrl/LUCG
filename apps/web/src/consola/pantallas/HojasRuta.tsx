import { Aviso, Boton, Campo, EstadoLista, Tabla, type ColumnaTabla } from "@lucg/ui";
import { Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { EstadoConsulta } from "../lib/componentes";
import { useHojas, useHojasSinCerrar, useYo, type EstadoHoja } from "../lib/consultas";
import { fechaCorta, fechaHora, pesos } from "../lib/formato";
import { ENLACE } from "../lib/textos";
import { useParamsUrl } from "../lib/useParamsUrl";
import { DialogoNuevaHoja } from "./DialogosRutas";

// Hojas de ruta por fecha (R40): solo presentación. Estados, conteos de asignados y recibidos y la hora de salida los
// da la API (regla 5); la fecha vive en la URL y viaja tal cual como filtro.

type Hoja = NonNullable<ReturnType<typeof useHojas>["data"]>[number];

const TEXTO_ESTADO: Record<EstadoHoja, string> = {
  ABIERTA: "Abierta",
  EN_CURSO: "En curso",
  CERRADA: "Cerrada",
};

const HOY_BOGOTA = new Intl.DateTimeFormat("en-CA", {
  timeZone: "America/Bogota",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

/** Hoy en Bogotá como `AAAA-MM-DD` (fecha de calendario para el filtro, sin depender de la zona de la máquina). */
function hoyBogota(): string {
  return HOY_BOGOTA.format(new Date());
}

/** `12 dic 2026, 07:30` en hora de Bogotá. */
function fechaHoraCorta(iso: string): string {
  const [dia, hora] = fechaHora(iso).split(" ");
  return `${fechaCorta(dia ?? "")}, ${hora ?? ""}`;
}

export function HojasRuta() {
  const navegar = useNavigate();
  const { params, poner, conCuenta } = useParamsUrl();
  const puedeCrear = (useYo().data?.permisos ?? []).includes("hojas_ruta.crear");
  const fecha = params.get("fecha") || hoyBogota();
  const consulta = useHojas(fecha);
  const [creando, setCreando] = useState(false);
  const detalle = (id: string) => `/consola/rutas/hojas/${id}${conCuenta}`;

  const columnas: ColumnaTabla<Hoja>[] = [
    {
      clave: "numero",
      titulo: "Hoja",
      celda: (h) => (
        <Link to={detalle(h.id)} className={ENLACE}>
          {`Hoja ${h.numero}`}
        </Link>
      ),
    },
    { clave: "repartidor", titulo: "Repartidor", celda: (h) => h.repartidor_nombre },
    { clave: "vehiculo", titulo: "Vehículo", celda: (h) => h.vehiculo_placa },
    { clave: "estado", titulo: "Estado", celda: (h) => TEXTO_ESTADO[h.estado] ?? h.estado },
    { clave: "asignados", titulo: "Asignados", numerica: true, celda: (h) => String(h.asignados) },
    { clave: "recibidos", titulo: "Recibidos por el repartidor", numerica: true, celda: (h) => String(h.recibidos) },
    { clave: "salida", titulo: "Salida", celda: (h) => (h.salida_en ? fechaHoraCorta(h.salida_en) : "—") },
    // Efectivo en poder del repartidor por hoja (D-16, D-24): lo suma la API; null = sin permiso.
    {
      clave: "recaudo",
      titulo: "Recaudo en poder",
      numerica: true,
      celda: (h) => (h.recaudo_en_poder != null ? pesos(h.recaudo_en_poder) : "—"),
    },
  ];
  // Sin ningún valor (la API no lo da sin permiso) la columna no se muestra.
  const columnasDe = (hojas: Hoja[]) =>
    hojas.some((h) => h.recaudo_en_poder != null) ? columnas : columnas.filter((c) => c.clave !== "recaudo");

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-end md:justify-between">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-2xl font-bold text-navy-900">Hojas de ruta</h1>
          <p className="text-sm text-muted">Una hoja por repartidor y día, con los bultos asignados y los que ya recibió.</p>
        </div>
        {puedeCrear ? (
          <Boton onClick={() => setCreando(true)}>
            <Plus className="size-4" aria-hidden="true" />
            Nueva hoja
          </Boton>
        ) : null}
      </div>
      <HojasSinCerrar enlace={detalle} />
      <div className="md:w-60">
        <Campo etiqueta="Fecha" type="date" value={fecha} onChange={(e) => poner({ fecha: e.target.value })} />
      </div>
      <EstadoConsulta consulta={consulta} queCargar="las hojas de ruta">
        {(hojas) =>
          hojas.length === 0 ? (
            <EstadoLista
              estado="vacio"
              titulo="No hay hojas de ruta para esta fecha"
              instruccion={
                puedeCrear ? "Crea una hoja con «Nueva hoja» o elige otra fecha." : "Elige otra fecha."
              }
            />
          ) : (
            <Tabla etiqueta="Hojas de ruta" columnas={columnasDe(hojas)} filas={hojas} claveFila={(h) => h.id} />
          )
        }
      </EstadoConsulta>
      <DialogoNuevaHoja
        fecha={fecha}
        abierto={creando}
        alCerrar={() => setCreando(false)}
        alCrear={(id) => {
          setCreando(false);
          navegar(detalle(id));
        }}
      />
    </div>
  );
}

/**
 * Pitfall 5: hojas EN_CURSO de días anteriores que nadie cerró. Cuáles son lo decide la API (`sin_cerrar`); si la
 * consulta falla no se muestra nada: la lista del día sigue siendo la pantalla principal.
 */
function HojasSinCerrar({ enlace }: { enlace: (id: string) => string }) {
  const hojas = useHojasSinCerrar().data ?? [];
  if (hojas.length === 0) return null;
  return (
    <Aviso tipo="alerta">
      <p className="font-bold">Hojas sin cerrar de días anteriores</p>
      <ul className="mt-1 flex flex-col gap-1">
        {hojas.map((h) => (
          <li key={h.id}>
            <Link to={enlace(h.id)} className={ENLACE}>
              {`Hoja ${h.numero} · ${h.repartidor_nombre} · ${fechaCorta(h.fecha)}`}
            </Link>
          </li>
        ))}
      </ul>
    </Aviso>
  );
}
