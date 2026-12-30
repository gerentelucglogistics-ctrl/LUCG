import { Aviso, Boton, InsigniaMarca, Selector, type ColumnaTabla } from "@lucg/ui";
import { useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ErrorCuentas, LineaSinConexion, ListaPaginada } from "../lib/componentes";
import { useCuentasAdmin, usePreciosPorResolver, type FiltrosPorResolver } from "../lib/consultas";
import { fechaCorta, kilos, pesos } from "../lib/formato";
import { ENLACE, TODOS } from "../lib/textos";
import { AVISO_PRECIO, nombreDestino, textoMotivo, TEXTOS_POR_RESOLVER as T } from "../lib/textosTarifas";
import { useEnfocarTrasDialogo } from "../lib/useEnfocarTrasDialogo";
import { useEnLinea } from "../lib/useEnLinea";
import { useNoQuedarEnPaginaVacia } from "../lib/useNoQuedarEnPaginaVacia";
import { useParamsUrl, useRutaTarifas } from "../lib/useParamsUrl";
import { DialogoAsignarTarifa, type AlcanceAsignacion } from "./DialogoAsignarTarifa";
import { DialogoCorregirPeso, type EnvioDelPeso } from "./DialogoCorregirPeso";

// Solo presentación (regla 5): qué está pendiente, su motivo, qué se puede hacer y cuántos admiten tarifa los da la API.

const AVISOS = Object.keys(AVISO_PRECIO) as (keyof typeof AVISO_PRECIO)[];

type Precio = NonNullable<ReturnType<typeof usePreciosPorResolver>["data"]>["items"][number];
type DialogoAbierto = { tipo: "ASIGNAR"; alcance: AlcanceAsignacion } | { tipo: "PESO"; envio: EnvioDelPeso };

const ENLACE_FILA = `${ENLACE} inline-flex min-h-tactil items-center`;

/** Envíos sin tarifa o sin peso (5.1, D-11, D-12): filtros en la URL, paginada por la API. */
export default function PreciosPorResolver() {
  const { params, poner } = useParamsUrl();
  const cuentas = useCuentasAdmin(undefined, undefined);
  // `cuenta_id` y no `cuenta`: `?cuenta=` es la cuenta de trabajo del marco.
  const cuentaId = params.get("cuenta_id") || undefined;
  // Un código desconocido de la URL no llega a la API.
  const aviso = AVISOS.find((a) => a === params.get("aviso"));
  const hayFiltros = cuentaId !== undefined || aviso !== undefined;
  const botonLimpiar = (
    <Boton
      variante="secundario"
      onClick={() => poner({ cuenta_id: null, aviso: null, posicion: null })}
      disabled={!hayFiltros}
    >
      {T.limpiar}
    </Boton>
  );
  // Solo por un enlace escrito a mano: sin su opción, el selector quedaría en blanco.
  const cuentaDesconocida = cuentaId !== undefined && cuentas.data?.every((c) => c.id !== cuentaId);
  type Opciones = { valor: string; texto: string }[];
  const filtro = (etiqueta: string, clave: string, valor: string | undefined, opciones: Opciones) => (
    <div className="md:w-60">
      <Selector
        etiqueta={etiqueta}
        valor={valor ?? TODOS}
        alCambiar={(v) => poner({ [clave]: v === TODOS ? null : v, posicion: null })}
        opciones={opciones}
      />
    </div>
  );

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="font-display text-2xl font-bold text-navy-900">{T.titulo}</h1>
        <p className="text-sm text-muted">{T.descripcion}</p>
      </div>
      {cuentas.isError ? <ErrorCuentas alReintentar={() => void cuentas.refetch()} /> : null}
      <div className="flex flex-col gap-3 md:flex-row md:items-end">
        {filtro(T.cuenta, "cuenta_id", cuentaId, [
          { valor: TODOS, texto: T.todasLasCuentas },
          ...(cuentas.data ?? []).map((c) => ({ valor: c.id, texto: c.nombre })),
          ...(cuentaDesconocida ? [{ valor: cuentaId, texto: "Cuenta desconocida" }] : []),
        ])}
        {filtro(T.aviso, "aviso", aviso, [
          { valor: TODOS, texto: T.todosLosAvisos },
          ...AVISOS.map((a) => ({ valor: a, texto: AVISO_PRECIO[a] })),
        ])}
        {botonLimpiar}
      </div>
      {/* Cambiar de cuenta monta de nuevo la lista: sin avisos ni diálogos de la anterior. */}
      <Lista key={cuentaId ?? ""} cuentaId={cuentaId} aviso={aviso} botonLimpiar={botonLimpiar} />
    </div>
  );
}

function Lista({
  cuentaId,
  aviso,
  botonLimpiar,
}: {
  cuentaId: string | undefined;
  aviso: FiltrosPorResolver["aviso"];
  botonLimpiar: ReactNode;
}) {
  const { poner, posicion, conCuenta } = useParamsUrl();
  const rutaTarifas = useRutaTarifas();
  const enLinea = useEnLinea();
  const consulta = usePreciosPorResolver({ cuenta_id: cuentaId, aviso: aviso ?? undefined, posicion });
  const irA = (p: number) => poner({ posicion: p === 0 ? null : String(p) });
  useNoQuedarEnPaginaVacia(consulta.data, posicion, irA);
  const [dialogo, setDialogo] = useState<DialogoAbierto | null>(null);
  const [exito, setExito] = useState<string | null>(null);
  const cajaExito = useRef<HTMLDivElement>(null);
  useEnfocarTrasDialogo(cajaExito, exito);

  function abrir(d: DialogoAbierto) {
    setExito(null);
    setDialogo(d);
  }
  function terminar(mensaje: string) {
    setDialogo(null);
    setExito(mensaje);
  }

  // Mientras llega otro filtro, la lista en pantalla es la anterior: sus cifras no sirven para el lote.
  const datos = consulta.isPlaceholderData ? undefined : consulta.data;
  const varios =
    cuentaId !== undefined &&
    aviso === "SIN_TARIFA" &&
    datos !== undefined &&
    datos.asignables > 1 &&
    datos.items.some((p) => p.acciones_permitidas.includes("ASIGNAR"))
      ? { n: datos.asignables, alcance: { tipo: "VARIOS" as const, cuentaId, cuenta: datos.items[0]!.cuenta } }
      : null;

  function acciones(p: Precio) {
    if (p.motivo === "CUENTA_SIN_TARIFA") {
      return (
        <Link
          to={rutaTarifas(p.cuenta_id)}
          aria-label={`${T.verTarifasCuenta}: ${p.cuenta}`}
          className={ENLACE_FILA}
        >
          {T.verTarifasCuenta}
        </Link>
      );
    }
    if (p.motivo === "SIN_TARIFA_GENERAL") {
      return (
        <Link to={rutaTarifas(null)} className={ENLACE_FILA}>
          {T.verTarifaGeneral}
        </Link>
      );
    }
    if (p.acciones_permitidas.includes("ASIGNAR")) {
      return (
        <Boton
          variante="secundario"
          disabled={!enLinea}
          aria-label={T.asignarGuia(p.guia_lucg)}
          onClick={() =>
            abrir({
              tipo: "ASIGNAR",
              alcance: {
                tipo: "UNO",
                envioId: p.envio_id,
                cuentaId: p.cuenta_id,
                guia: p.guia_lucg,
                aceptado: p.aceptado_el,
                sinMunicipio: p.motivo === "SIN_DESTINO",
              },
            })
          }
        >
          {T.asignar}
        </Boton>
      );
    }
    if (p.acciones_permitidas.includes("CORREGIR_PESO")) {
      return (
        <Boton
          variante="secundario"
          disabled={!enLinea}
          aria-label={T.corregirPesoGuia(p.guia_lucg)}
          onClick={() =>
            abrir({
              tipo: "PESO",
              // La lista no trae los bultos ni el origen: está aquí porque no tiene peso.
              envio: { id: p.envio_id, guia: p.guia_lucg, peso: p.peso_kg, origen: null, bultos: null },
            })
          }
        >
          {T.corregirPeso}
        </Boton>
      );
    }
    return T.sinValor;
  }

  const C = T.columnas;
  const columnas: ColumnaTabla<Precio>[] = [
    {
      clave: "guia",
      titulo: C.guia,
      celda: (p) => (
        <Link to={`/consola/envios/${p.envio_id}${conCuenta}`} className={`${ENLACE} tabular-nums`}>
          {p.guia_lucg}
        </Link>
      ),
    },
    { clave: "cuenta", titulo: C.cuenta, celda: (p) => <span className="wrap-anywhere">{p.cuenta}</span> },
    {
      clave: "destino",
      titulo: C.destino,
      celda: (p) => (p.municipio ? nombreDestino(p.municipio, p.zona) : T.sinValor),
    },
    { clave: "aceptado", titulo: C.aceptado, celda: (p) => fechaCorta(p.aceptado_el) },
    { clave: "peso", titulo: C.peso, numerica: true, celda: (p) => (p.peso_kg ? kilos(p.peso_kg) : T.sinValor) },
    {
      clave: "precio",
      titulo: C.precio,
      numerica: true,
      celda: (p) => (p.total === null ? T.sinValor : pesos(p.total)),
    },
    {
      clave: "aviso",
      titulo: C.aviso,
      celda: (p) => (
        <span className="flex flex-col items-start gap-1">
          <InsigniaMarca texto={AVISO_PRECIO[p.aviso]} />
          <span className="text-sm text-muted">{textoMotivo(p.motivo)}</span>
        </span>
      ),
    },
    { clave: "acciones", titulo: C.acciones, celda: acciones },
  ];

  return (
    <>
      {exito ? (
        <div ref={cajaExito} tabIndex={-1}>
          <Aviso tipo="ok">{exito}</Aviso>
        </div>
      ) : null}
      {varios ? (
        <div>
          <Boton
            variante="secundario"
            disabled={!enLinea}
            onClick={() => abrir({ tipo: "ASIGNAR", alcance: varios.alcance })}
          >
            {T.asignarATodos(varios.n)}
          </Boton>
        </div>
      ) : null}
      <LineaSinConexion />
      <ListaPaginada
        consulta={consulta}
        etiqueta={T.titulo}
        queCargar={T.queCargar}
        columnas={columnas}
        claveFila={(p) => p.envio_id}
        alPaginar={irA}
        desplazable
        anchoMinimo="min-w-[72rem]"
        vacio={
          cuentaId !== undefined || aviso !== undefined
            ? { titulo: T.vacioFiltrosTitulo, instruccion: T.vacioFiltrosInstruccion, accion: botonLimpiar }
            : { titulo: T.vacioTitulo, instruccion: T.vacioInstruccion }
        }
      />
      {dialogo?.tipo === "ASIGNAR" ? (
        <DialogoAsignarTarifa alcance={dialogo.alcance} alCerrar={() => setDialogo(null)} alAsignada={terminar} />
      ) : null}
      {dialogo?.tipo === "PESO" ? (
        <DialogoCorregirPeso envio={dialogo.envio} alCerrar={() => setDialogo(null)} alGuardado={terminar} />
      ) : null}
    </>
  );
}
