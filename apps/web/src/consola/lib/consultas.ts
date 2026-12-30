import type { components, paths } from "@lucg/api-client";
import {
  keepPreviousData,
  type QueryKey,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../../lib";
import { claveImportacion } from "./clave";
import { descargar } from "./descargar";
import { datos } from "./errores";
import { imprimirPdf } from "./imprimir";

type Esquemas = components["schemas"];
type Consulta<Ruta extends keyof paths> = paths[Ruta] extends { get: { parameters: { query?: infer Q } } } ? NonNullable<Q> : never;

// Claves de TanStack Query en un solo sitio: las mutaciones invalidan por aquí.
export const claves = {
  yo: ["yo"] as const,
  cuentas: ["cuentas", "aliados"] as const,
  resumen: (cuenta: string) => ["resumen", cuenta] as const,
  resolver: (ref: string, cuenta: string) => ["resolver", cuenta, ref] as const,
  envio: (id: string) => ["envio", id] as const,
  // Cuelga del prefijo del envío: invalidar el envío refresca también su cadena de custodia.
  custodia: (id: string) => ["envio", id, "custodia"] as const,
  entregas: (id: string) => ["envio", id, "entregas"] as const,
  pendientes: (cuenta: string, filtros: object) => ["pendientes", cuenta, filtros] as const,
  vencimientos: (cuenta: string, tipo: string, posicion: number) => ["vencimientos", cuenta, tipo, posicion] as const,
  municipios: ["municipios"] as const,
  vinculaciones: ["catalogos", "vinculaciones"] as const,
  documentosRepartidor: ["catalogos", "documentos-repartidor"] as const,
  importaciones: ["importaciones"] as const,
  importacionesPagina: (cuenta: string, filtros: object) => ["importaciones", cuenta, filtros] as const,
  importacion: (id: string, resultado: string) => ["importacion", id, resultado] as const,
  importacionCabecera: (id: string) => ["importacion", id, "cabecera"] as const,
  hallazgos: (cuenta: string, filtros: object) => ["hallazgos", cuenta, filtros] as const,
  equivalencias: ["equivalencias"] as const,
  equivalenciasPagina: (cuenta: string, estado: string, posicion: number) =>
    ["equivalencias", cuenta, estado, posicion] as const,
  // Prefijos: los planes de liquidación y cierre cuelgan sus consultas de estos.
  liquidacion: ["liquidacion"] as const,
  cierre: ["cierre"] as const,
  repartidores: ["repartidores"] as const,
  periodos: ["liquidacion", "periodos"] as const,
  verificacionCierre: (periodo: string) => ["cierre", "verificacion", periodo] as const,
  reporteCierre: (periodo: string, cuenta: string) => ["cierre", "reporte", periodo, cuenta] as const,
  resumenLiquidacion: (periodo: string, cuenta: string) => ["liquidacion", "resumen", periodo, cuenta] as const,
  cargos: (periodo: string, repartidor: string, cuenta: string, posicion: number) =>
    ["liquidacion", "cargos", periodo, repartidor, cuenta, posicion] as const,
  tarifas: (repartidor: string) => ["repartidores", repartidor, "tarifas"] as const,
  // Administración de 2.1: los prefijos agrupan la invalidación de cada mutación.
  cuentasTodas: ["cuentas"] as const,
  cuentasAdmin: (tipo: string, estado: string) => ["cuentas", "admin", tipo, estado] as const,
  cuenta: (id: string) => ["cuentas", "ficha", id] as const,
  contratos: (cuenta: string) => ["contratos", cuenta] as const,
  opcionesContrato: ["contratos", "opciones"] as const,
  usuarios: ["usuarios"] as const,
  usuariosInternos: (filtros: object) => ["usuarios", "internos", filtros] as const,
  usuariosCuenta: (cuenta: string, filtros: object) => ["usuarios", "cuenta", cuenta, filtros] as const,
  repartidoresLibres: ["repartidores", "libres"] as const,
  // Recepción de 2.3: la recepción y el PDF cuelgan de su relación y de su acta, así invalidar el padre los refresca.
  relaciones: ["relaciones"] as const,
  relacionesPagina: (filtros: object) => ["relaciones", "lista", filtros] as const,
  cuentasRelacion: ["relaciones", "cuentas"] as const,
  relacion: (id: string) => ["relacion", id] as const,
  relacionFilas: (id: string, filas: object) => ["relacion", id, "filas", filas] as const,
  recepcion: (id: string) => ["relacion", id, "recepcion"] as const,
  actas: ["actas"] as const,
  actasPagina: (filtros: object) => ["actas", "lista", filtros] as const,
  acta: (id: string) => ["actas", "ficha", id] as const,
  // Bodega e inventario de 2.5: la zona del envío cuelga del envío; el conteo, de la lista de conteos.
  zonasBodega: ["bodega", "zonas"] as const,
  motivosBloqueo: ["bodega", "motivos-bloqueo"] as const,
  zonaEnvio: (id: string) => ["envio", id, "zona"] as const,
  retenidos: ["bodega", "retenidos"] as const,
  retenidosPagina: (filtros: object) => ["bodega", "retenidos", filtros] as const,
  bodegasInventario: ["inventario", "bodegas"] as const,
  conteos: ["inventario", "conteos"] as const,
  conteosPagina: (filtros: object) => ["inventario", "conteos", "lista", filtros] as const,
  conteo: (id: string) => ["inventario", "conteos", "ficha", id] as const,
  cuentasFiltro: (pantalla: string) => ["cuentas-filtro", pantalla] as const,
  // Vehículos y hojas de ruta de 3.1: la ficha y las listas cuelgan de su prefijo.
  vehiculos: ["vehiculos"] as const,
  vehiculosLista: (filtros: object) => ["vehiculos", "lista", filtros] as const,
  vehiculo: (id: string) => ["vehiculos", "ficha", id] as const,
  catalogosVehiculo: ["catalogos", "vehiculos"] as const,
  hojas: ["hojas"] as const,
  hojasListas: ["hojas", "fecha"] as const,
  hojasFecha: (fecha: string) => ["hojas", "fecha", fecha] as const,
  hoja: (id: string) => ["hojas", "ficha", id] as const,
  // Cierre de ruta de 3.4: el resumen cuelga de la ficha y las sin cerrar de las listas, así toda escritura de la hoja
  // los refresca. `claves.cierre` es el del cierre de mes (2.x).
  cierreRuta: (id: string) => ["hojas", "ficha", id, "cierre"] as const,
  hojasSinCerrar: ["hojas", "fecha", "sin-cerrar"] as const,
  // Novedades de 3.4: la prueba de la novedad cuelga del envío, como la de la entrega.
  novedades: ["novedades"] as const,
  novedadesLista: (filtros: object) => ["novedades", "lista", filtros] as const,
  pruebaNovedad: (id: string) => ["envio", id, "novedades"] as const,
  // Bandeja de conflictos de 3.5: lista, detalle y contador cuelgan del prefijo; resolver invalida todo junto.
  conflictos: ["conflictos"] as const,
  conflictosLista: (filtros: object) => ["conflictos", "lista", filtros] as const,
  conflicto: (id: string) => ["conflictos", "ficha", id] as const,
  conflictosResumen: (filtros: object) => ["conflictos", "resumen", filtros] as const,
  // Devoluciones de 4.1: todo cuelga del prefijo, así una escritura refresca listas, cuentas y la ficha del lote.
  devoluciones: ["devoluciones"] as const,
  porDevolver: (filtros: object) => ["devoluciones", "por-devolver", filtros] as const,
  motivosDevolucion: (enUso: boolean) => ["devoluciones", "motivos", enUso] as const,
  cuentasPorDevolver: ["devoluciones", "cuentas"] as const,
  propuestaDevolucion: (envio: string) => ["devoluciones", "propuesta", envio] as const,
  lotesDevolucion: (filtros: object) => ["devoluciones", "lotes", filtros] as const,
  loteDevolucion: (id: string) => ["devoluciones", "lote", id] as const,
  faltantesLote: (id: string, posicion: number) => ["devoluciones", "lote", id, "faltantes", posicion] as const,
  bultosLote: (id: string, posicion: number) => ["devoluciones", "lote", id, "bultos", posicion] as const,
  porConfirmar: (id: string) => ["devoluciones", "lote", id, "por-confirmar"] as const,
  // Reporte diario de 4.2: lista y detalle cuelgan del prefijo; reenviar refresca los dos.
  reportesDiarios: ["reportes-diarios"] as const,
  reportesDiariosLista: (filtros: object) => ["reportes-diarios", "lista", filtros] as const,
  reporteDiario: (id: string) => ["reportes-diarios", "ficha", id] as const,
  // Facturables de 4.2: lo de una cuenta cuelga de su prefijo; confirmar un mes cambia el siguiente (D-15).
  cuentasFacturables: ["facturables", "cuentas"] as const,
  facturablesCuenta: (cuenta: string) => ["facturables", cuenta] as const,
  mesesFacturables: (cuenta: string) => ["facturables", cuenta, "meses"] as const,
  listaFacturables: (cuenta: string, periodo: string) => ["facturables", cuenta, "lista", periodo] as const,
  porRevisar: (cuenta: string, periodo: string, posicion: number) =>
    ["facturables", cuenta, "por-revisar", periodo, posicion] as const,
  enviosFacturables: (cuenta: string, periodo: string, filtros: object) =>
    ["facturables", cuenta, "envios", periodo, filtros] as const,
  // Tarifas de cuenta de 5.1 (`tarifas` son las del repartidor): paneles, detalle, por resolver y opciones cuelgan
  // de `todo`.
  tarifasCuenta: {
    todo: ["tarifas-cuenta"] as const,
    cuenta: (cuenta: string) => ["tarifas-cuenta", "panel", cuenta] as const,
    general: ["tarifas-cuenta", "general"] as const,
    ficha: (id: string) => ["tarifas-cuenta", "ficha", id] as const,
    porResolverTodo: ["tarifas-cuenta", "por-resolver"] as const,
    porResolver: (filtros: object) => ["tarifas-cuenta", "por-resolver", filtros] as const,
    opciones: (cuenta: string) => ["tarifas-cuenta", "opciones", cuenta] as const,
  },
  /** Fuera de `tarifasCuenta`: guardar una tarifa no cambia el catálogo. */
  destinosTarifa: ["catalogos", "destinos-tarifa"] as const,
  // Teléfono activo de cada repartidor (3.2, D-02).
  telefonos: ["dispositivos", "telefonos"] as const,
  // Tablero, pendientes, contador e indicadores de 4.3: invalidar `todo` refresca las cifras.
  operacion: {
    todo: ["operacion"] as const,
    resumen: (cuenta: string) => ["operacion", "resumen", cuenta] as const,
    pendientes: (filtros: object) => ["operacion", "pendientes", filtros] as const,
    contador: ["operacion", "contador"] as const,
    indicadores: (filtros: object) => ["operacion", "indicadores", filtros] as const,
  },
  // PQR de 4.3: lista, ficha y responsables cuelgan de `todo`.
  pqr: {
    todo: ["pqr"] as const,
    lista: (filtros: object) => ["pqr", "lista", filtros] as const,
    ficha: (id: string) => ["pqr", "ficha", id] as const,
    responsables: ["pqr", "responsables"] as const,
  },
  // Cruce diario de 4.4: todo cuelga de `todo`.
  cruce: {
    todo: ["cruce"] as const,
    avance: (cuenta: string) => ["cruce", "avance", cuenta] as const,
    dias: (cuenta: string, filtros: object) => ["cruce", "dias", cuenta, filtros] as const,
    dia: (cuenta: string, dia: string) => ["cruce", "dia", cuenta, dia] as const,
    diferencias: (cuenta: string, dia: string, filtros: object) =>
      ["cruce", "diferencias", cuenta, dia, filtros] as const,
    causas: ["cruce", "causas"] as const,
  },
};

/** Filas por página de las tablas del tablero. */
export const LIMITE_PAGINA = 50;
/** Las consultas que muestran plazos se vuelven a pedir cada minuto; React Query lo detiene con la pestaña oculta. */
const REFRESCO_PLAZOS_MS = 60_000;
// Las uniones salen del cliente generado: si la API cambia un código, el compilador lo avisa aquí.
export type RangoPendiente = NonNullable<Consulta<"/api/v1/seguimiento/pendientes">["rango"]>;
export type TipoVencimiento = Esquemas["VencimientoOut"]["tipo"];

/** Cuentas aliadas activas, las del encabezado (D-07 de 3.5.1), en el orden de la API; sin el throw `isError` nunca se activaría (openapi-fetch no lanza en 4xx/5xx). */
export function useCuentas() {
  return useQuery({
    queryKey: claves.cuentas,
    queryFn: async () => datos(await api.GET("/api/v1/cuentas", { params: { query: { tipo: "ALIADO", estado: "ACTIVA" } } })),
  });
}

/** Resumen de seguimiento de una cuenta (indicadores, multa y aviso de datos). */
export function useResumen(cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resumen(cuenta ?? ""),
    enabled: cuenta !== undefined,
    queryFn: async () => datos(await api.GET("/api/v1/seguimiento/resumen", { params: { query: { cuenta_id: cuenta! } } })),
  });
}

/** Perfil de la persona con sesión (usuario y contexto que aplica la API). */
export function useYo() {
  return useQuery({
    queryKey: claves.yo,
    queryFn: async () => datos(await api.GET("/api/v1/yo")),
  });
}

/** Versión de la API (diagnóstico). */
export function useSalud() {
  return useQuery({ queryKey: ["health"], queryFn: async () => (await api.GET("/api/v1/health")).data });
}

/** Resuelve cualquier referencia (guía LUCG, bulto o externa); la API recorta, mide y filtra por cuenta (T-01.5-22/23).
 * Sin cuenta busca en todo el ámbito de la RLS; `resuelta` en false espera a que se sepa la cuenta. */
export function useResolver(ref: string, cuenta: string | undefined, resuelta: boolean) {
  return useQuery({
    queryKey: claves.resolver(ref, cuenta ?? ""),
    enabled: ref !== "" && resuelta,
    queryFn: async () => datos(await api.GET("/api/v1/envios/resolver", { params: { query: { ref, cuenta_id: cuenta } } })),
  });
}

/** Envío con su proyección, bultos, referencias y eventos en el orden de la API; sin id no pide nada. */
export function useEnvio(id: string | undefined) {
  return useQuery({
    queryKey: claves.envio(id ?? ""),
    enabled: id !== undefined,
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () => datos(await api.GET("/api/v1/envios/{envio_id}", { params: { path: { envio_id: id! } } })),
  });
}

/** Cadena de custodia del envío y de cada bulto (D-14): tramos, nombres y «supuesto» los resuelve la API. */
export function useCustodia(id: string) {
  return useQuery({
    queryKey: claves.custodia(id),
    queryFn: async () =>
      datos(await api.GET("/api/v1/envios/{envio_id}/custodia", { params: { path: { envio_id: id } } })),
  });
}

/**
 * Prueba de cada entrega del envío (D-03, D-04, D-10, D-20): documento enmascarado, mapa, marcas y URL firmadas de 300 s
 * los arma la API. `staleTime: 0` y sin persistir: las URL vencen pronto y no se guardan (T-3.3-47).
 */
export function useEntregas(id: string, { enabled = true }: { enabled?: boolean } = {}) {
  return useQuery({
    queryKey: claves.entregas(id),
    enabled,
    staleTime: 0,
    queryFn: async () =>
      datos(await api.GET("/api/v1/envios/{envio_id}/entregas", { params: { path: { envio_id: id } } })),
  });
}

/** Página de pendientes; el rango y «vencido» viajan como query: el filtro lo aplica la API, no el navegador. */
export function usePendientes(
  cuenta: string | undefined,
  filtros: { rango?: RangoPendiente; vencido?: boolean; posicion: number },
) {
  return useQuery({
    queryKey: claves.pendientes(cuenta ?? "", filtros),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/seguimiento/pendientes", {
        params: { query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
      })),
  });
}

/** Página de vencidos o entregados tarde con retraso y multa calculados por la API. */
export function useVencimientos(cuenta: string | undefined, tipo: TipoVencimiento, posicion: number) {
  return useQuery({
    queryKey: claves.vencimientos(cuenta ?? "", tipo, posicion),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/seguimiento/vencimientos", {
        params: { query: { cuenta_id: cuenta!, tipo, posicion, limite: LIMITE_PAGINA } },
      })),
  });
}

/** Catálogo de municipios: el código es estable, el nombre se muestra. */
export function useMunicipios() {
  return useQuery({
    queryKey: claves.municipios,
    staleTime: 5 * 60_000,
    queryFn: async () => datos(await api.GET("/api/v1/catalogos/municipios")),
  });
}

/** Nombre del municipio por código; un código sin nombre en el catálogo se muestra tal cual y `null` como «—». */
export function useNombreMunicipio() {
  const municipios = useMunicipios();
  const nombres = new Map((municipios.data ?? []).map((m) => [m.codigo, m.nombre]));
  return (codigo: string | null) => (codigo === null ? "—" : (nombres.get(codigo) ?? codigo));
}

/** Catálogo de vinculaciones del repartidor (D-21, regla 8): códigos estables y descripciones de la base. */
export function useVinculaciones() {
  return useQuery({
    queryKey: claves.vinculaciones,
    staleTime: 5 * 60_000,
    queryFn: async () => datos(await api.GET("/api/v1/catalogos/vinculaciones")),
  });
}

/** Catálogo de documentos del repartidor (D-21): `vence` dice si se pide fecha de vencimiento. */
export function useDocumentosRepartidor() {
  return useQuery({
    queryKey: claves.documentosRepartidor,
    staleTime: 5 * 60_000,
    queryFn: async () => datos(await api.GET("/api/v1/catalogos/documentos-repartidor")),
  });
}

/** Descarga de los vencimientos filtrados en .xlsx (la API responde 422 sobre 50 000 filas). */
export function pedirVencimientosXlsx(cuenta: string, tipo: TipoVencimiento | undefined) {
  return api.GET("/api/v1/seguimiento/vencimientos.xlsx", {
    params: { query: { cuenta_id: cuenta, tipo } },
    parseAs: "blob",
  });
}

export type EstadoImportacion = Esquemas["ImportacionOut"]["estado"];
export type TipoArchivo = Esquemas["TipoArchivo"];
export type ResultadoFila = Esquemas["FilaImportacionOut"]["resultado"];

/** Una importación sigue en el servidor mientras esté en cola o procesándose: solo entonces se sondea (T-01.5-27). */
export function estaEnCurso(estado: string | undefined): boolean {
  return estado === "PENDIENTE" || estado === "PROCESANDO";
}

/**
 * Sube el .xlsx como multipart con una clave de idempotencia determinista (regla 4). La web no lee el Excel: la API
 * detecta el tipo y valida. `networkMode: "always"` evita que quede en cola sin red: la pantalla ya deshabilita la carga.
 */
export function useSubirImportacion() {
  const cliente = useQueryClient();
  return useEscritura(
    async ({ archivo, cuentaId }: { archivo: File; cuentaId: string }) =>
      api.POST("/api/v1/importaciones/imile", {
        // El tipo generado dice `archivo: string`; el serializador manda el File real y deja el boundary al navegador.
        body: { archivo: "", cuenta_id: cuentaId },
        bodySerializer: () => {
          const formulario = new FormData();
          formulario.append("archivo", archivo);
          formulario.append("cuenta_id", cuentaId);
          return formulario;
        },
        headers: { "Idempotency-Key": await claveImportacion(archivo, cuentaId) },
      }),
    () =>
      Promise.all([
        cliente.invalidateQueries({ queryKey: claves.importaciones }),
        cliente.invalidateQueries({ queryKey: ["resumen"] }),
      ]),
  );
}

/** Filas del reporte por página. */
const LIMITE_FILAS = 100;
/** Sondeo del reporte: cada 2 s mientras la importación esté en curso. */
const SONDEO_IMPORTACION_MS = 2000;

async function pedirReporte(id: string, resultado: ResultadoFila | undefined, desdeFila: number | undefined, limite: number) {
  return datos(
    await api.GET("/api/v1/importaciones/{importacion_id}", {
      params: { path: { importacion_id: id }, query: { resultado, desde_fila: desdeFila, limite } },
    }),
  );
}

/**
 * Reporte de una importación. `cabecera` (estado y conteos, una fila) se sondea cada 2 s mientras esté en curso; `filas`
 * pagina por `siguiente_fila` y solo se sondea con una página cargada: así el costo del sondeo no crece con «Ver más» (EF-8).
 */
export function useImportacion(id: string | undefined, resultado: ResultadoFila | undefined) {
  const cabecera = useQuery({
    queryKey: claves.importacionCabecera(id ?? ""),
    enabled: id !== undefined,
    queryFn: () => pedirReporte(id!, undefined, undefined, 1),
    refetchInterval: (q) => (estaEnCurso(q.state.data?.estado) ? SONDEO_IMPORTACION_MS : false),
  });
  const filas = useInfiniteQuery({
    queryKey: claves.importacion(id ?? "", resultado ?? "todas"),
    enabled: id !== undefined,
    // La primera página no manda `desde_fila`: la API empieza en la fila 2 (la 1 del Excel es el encabezado).
    initialPageParam: undefined as number | undefined,
    queryFn: ({ pageParam }) => pedirReporte(id!, resultado, pageParam, LIMITE_FILAS),
    getNextPageParam: (ultima) => ultima.siguiente_fila ?? undefined,
    refetchInterval: (q) =>
      estaEnCurso(q.state.data?.pages[0]?.estado) && (q.state.data?.pages.length ?? 0) <= 1 ? SONDEO_IMPORTACION_MS : false,
  });
  // Al terminar, las filas se piden una vez más: con varias páginas cargadas el sondeo de filas está apagado.
  const estado = cabecera.data?.estado;
  const antes = useRef(estado);
  const { refetch } = filas;
  useEffect(() => {
    if (estaEnCurso(antes.current) && estado !== undefined && !estaEnCurso(estado)) void refetch();
    antes.current = estado;
  }, [estado, refetch]);
  return { cabecera, filas };
}

/** Página de importaciones de la cuenta; se refresca cada 5 s mientras alguna siga PENDIENTE o PROCESANDO. */
export function useImportaciones(
  cuenta: string | undefined,
  filtros: { tipo?: TipoArchivo; estado?: EstadoImportacion; posicion: number },
) {
  return useQuery({
    queryKey: claves.importacionesPagina(cuenta ?? "", filtros),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.items.some((i) => estaEnCurso(i.estado)) ? 5000 : false),
    queryFn: async () => datos(await api.GET("/api/v1/importaciones", {
        params: { query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
      })),
  });
}

export type ControlCalidad = Esquemas["ControlCalidad"];

/** Hallazgos de calidad de la cuenta (solo lectura, D-02); los filtros los aplica la API. */
export function useHallazgos(
  cuenta: string | undefined,
  filtros: { control?: ControlCalidad; dia?: string; da?: string; posicion: number },
) {
  return useQuery({
    queryKey: claves.hallazgos(cuenta ?? "", filtros),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/calidad/hallazgos", {
        params: { query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
      })),
  });
}

export type EstadoEquivalencia = Esquemas["EquivalenciaOut"]["estado"];

/** Página de DA por estado, con conteos de las tres pestañas y sugerencia (solo ayuda visible, D-13 de 1.4). */
export function useEquivalencias(cuenta: string | undefined, estado: EstadoEquivalencia, posicion: number) {
  return useQuery({
    queryKey: claves.equivalenciasPagina(cuenta ?? "", estado, posicion),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/equivalencias", {
        params: { query: { cuenta_id: cuenta!, estado, posicion, limite: LIMITE_PAGINA } },
      })),
  });
}

/** Tras cambiar una equivalencia o una tarifa los cargos los regenera el worker; la web solo refresca lo que muestra. */
function useInvalidarLiquidacion() {
  const cliente = useQueryClient();
  return () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: claves.equivalencias }),
      cliente.invalidateQueries({ queryKey: claves.repartidores }),
      cliente.invalidateQueries({ queryKey: claves.liquidacion }),
      cliente.invalidateQueries({ queryKey: claves.cierre }),
    ]);
}

/**
 * Las mutaciones de escritura usan `networkMode: "always"`: sin red fallan en el acto en vez de quedar en cola y
 * enviarse después por sorpresa; las pantallas ya deshabilitan los botones sin conexión. `alTerminar` refresca lo que
 * la escritura pudo cambiar.
 */
function useEscritura<V, T>(
  pedir: (valores: V) => Promise<{ data?: T; error?: unknown; response: Response }>,
  alTerminar: (respuesta: T | undefined, error: unknown, valores: V) => unknown,
) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (valores: V) => datos(await pedir(valores)),
    onSettled: alTerminar,
  });
}

export function useConfirmarEquivalencia() {
  return useEscritura(
    ({ id, repartidorId }: { id: string; repartidorId: string }) =>
      api.POST("/api/v1/equivalencias/{equivalencia_id}/confirmar", {
        params: { path: { equivalencia_id: id } },
        body: { repartidor_id: repartidorId },
      }),
    useInvalidarLiquidacion(),
  );
}

export function useNoLiquidable() {
  return useEscritura(
    ({ id, motivo }: { id: string; motivo: string }) =>
      api.POST("/api/v1/equivalencias/{equivalencia_id}/no-liquidable", {
        params: { path: { equivalencia_id: id } },
        body: { motivo },
      }),
    useInvalidarLiquidacion(),
  );
}

/** `repartidorId: null` deja la equivalencia confirmada sin repartidor. */
export function useReasignar() {
  return useEscritura(
    ({ id, repartidorId, motivo }: { id: string; repartidorId: string | null; motivo: string }) =>
      api.POST("/api/v1/equivalencias/{equivalencia_id}/reasignar", {
        params: { path: { equivalencia_id: id } },
        body: { repartidor_id: repartidorId, motivo },
      }),
    useInvalidarLiquidacion(),
  );
}

/** Lista completa de repartidores (la API no pagina). */
export function useRepartidores() {
  return useQuery({
    queryKey: claves.repartidores,
    queryFn: async () => datos(await api.GET("/api/v1/repartidores")),
  });
}

export type TipoDocumento = NonNullable<Esquemas["RepartidorIn"]["tipo_documento"]>;
type RepartidorEntrada = Esquemas["RepartidorIn"];

/**
 * Un repartidor aparece en las hojas (nombre, municipios, licencia por vencer) y en los conductores de los vehículos:
 * además de la liquidación, se refrescan hojas y vehículos.
 */
function useInvalidarRepartidor() {
  const cliente = useQueryClient();
  const liquidacion = useInvalidarLiquidacion();
  return () =>
    Promise.all([
      liquidacion(),
      cliente.invalidateQueries({ queryKey: claves.hojas }),
      cliente.invalidateQueries({ queryKey: claves.vehiculos }),
    ]);
}

export function useCrearRepartidor() {
  return useEscritura(
    (entrada: RepartidorEntrada) => api.POST("/api/v1/repartidores", { body: entrada }),
    useInvalidarRepartidor(),
  );
}

export function useEditarRepartidor() {
  return useEscritura(
    ({ id, cambios }: { id: string; cambios: Esquemas["RepartidorCambiosIn"] }) =>
      api.PATCH("/api/v1/repartidores/{repartidor_id}", { params: { path: { repartidor_id: id } }, body: cambios }),
    useInvalidarRepartidor(),
  );
}

// --- Teléfono del repartidor (3.2, D-02): la API decide cuál es el activo; la consola lo muestra y pide revocarlo ---

export type TelefonoRepartidor = Esquemas["TelefonoRepartidorOut"];

/**
 * Teléfono activo de cada repartidor, indexado por `repartidor_id`; un repartidor sin teléfono no aparece.
 * `habilitado` evita la consulta para quien no tiene `repartidores.telefono_ver` (la API respondería 403).
 */
export function useTelefonosRepartidores(habilitado = true) {
  return useQuery({
    queryKey: claves.telefonos,
    enabled: habilitado,
    queryFn: async () => {
      const telefonos = datos(await api.GET("/api/v1/dispositivos/telefonos"));
      return new Map(telefonos.map((t) => [t.repartidor_id, t]));
    },
  });
}

/**
 * Revoca el teléfono activo de un repartidor con motivo. `claveIdempotencia` es fija por diálogo: un doble clic o un
 * reintento no revoca dos veces. Con éxito o con rechazo se refresca la lista (otro coordinador pudo revocarlo antes).
 */
export function useRevocarTelefono(claveIdempotencia: string) {
  const cliente = useQueryClient();
  return useEscritura(
    ({ repartidorId, motivo }: { repartidorId: string; motivo: string }) =>
      api.POST("/api/v1/repartidores/{repartidor_id}/telefono/revocar", {
        params: { path: { repartidor_id: repartidorId }, header: { "Idempotency-Key": claveIdempotencia } },
        body: { motivo },
      }),
    () => cliente.invalidateQueries({ queryKey: claves.telefonos }),
  );
}

/** Fichas de repartidor sin usuario: las que se pueden vincular al invitar a un usuario con rol repartidor (D-21). */
export function useRepartidoresLibres(habilitado = true) {
  return useQuery({
    queryKey: claves.repartidoresLibres,
    enabled: habilitado,
    queryFn: async () => datos(await api.GET("/api/v1/repartidores", { params: { query: { sin_usuario: true } } })),
  });
}

// --- Administración de 2.1 (cuentas, contratos, usuarios) ---
// Cada escritura recibe su `Idempotency-Key` (regla 4): el diálogo la crea una vez al abrirse con
// `useState(() => crypto.randomUUID())`, así un doble clic o un reintento no duplica y un diálogo nuevo usa otra clave.

export type TipoCuenta = Esquemas["CuentaIn"]["tipo"];
export type EstadoCuenta = Esquemas["CuentaOut"]["estado"];
export type EstadoUsuario = Esquemas["UsuarioOut"]["estado"];
export type CuentaEntrada = Esquemas["CuentaIn"];
/**
 * El PATCH solo toca los campos que viajan (la API usa los campos enviados): `correos_notificacion` es opcional aquí
 * aunque el tipo generado lo marque obligatorio por su valor por defecto `[]`; mandarlo vacío sin querer borraría la lista.
 */
export type CuentaCambios = Partial<Esquemas["CuentaCambiosIn"]>;
export type ContratoEntrada = Esquemas["ContratoIn"];
export type ContratoCambios = Esquemas["ContratoCambiosIn"];
export type AccionEstado = "desactivar" | "reactivar";

/** Cuentas para administrar: todos los conectores, con filtros por tipo y estado que aplica la API. */
export function useCuentasAdmin(tipo: TipoCuenta | undefined, estado: EstadoCuenta | undefined) {
  return useQuery({
    queryKey: claves.cuentasAdmin(tipo ?? "", estado ?? ""),
    queryFn: async () => datos(await api.GET("/api/v1/cuentas", { params: { query: { tipo, estado } } })),
  });
}

/** Ficha de una cuenta (contacto, NIT y cláusula de transmisión). */
export function useCuenta(id: string | undefined) {
  return useQuery({
    queryKey: claves.cuenta(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () => datos(await api.GET("/api/v1/cuentas/{cuenta_id}", { params: { path: { cuenta_id: id! } } })),
  });
}

function useInvalidarCuentas() {
  const cliente = useQueryClient();
  return () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: claves.cuentasTodas }),
      cliente.invalidateQueries({ queryKey: ["contratos"] }),
    ]);
}

export function useCrearCuenta(claveIdempotencia: string) {
  return useEscritura(
    (entrada: CuentaEntrada) =>
      api.POST("/api/v1/cuentas", { body: entrada, params: { header: { "Idempotency-Key": claveIdempotencia } } }),
    useInvalidarCuentas(),
  );
}

export function useEditarCuenta(claveIdempotencia: string) {
  return useEscritura(
    ({ id, cambios }: { id: string; cambios: CuentaCambios }) =>
      api.PATCH("/api/v1/cuentas/{cuenta_id}", {
        params: { path: { cuenta_id: id }, header: { "Idempotency-Key": claveIdempotencia } },
        body: cambios as Esquemas["CuentaCambiosIn"],
      }),
    useInvalidarCuentas(),
  );
}

/** Desactivar o reactivar una cuenta; ambos piden motivo (queda en la auditoría). */
export function useCambiarEstadoCuenta(claveIdempotencia: string) {
  return useEscritura(
    ({ id, accion, motivo }: { id: string; accion: AccionEstado; motivo: string }) =>
      api.POST(accion === "desactivar" ? "/api/v1/cuentas/{cuenta_id}/desactivar" : "/api/v1/cuentas/{cuenta_id}/reactivar", {
        params: { path: { cuenta_id: id }, header: { "Idempotency-Key": claveIdempotencia } },
        body: { motivo },
      }),
    useInvalidarCuentas(),
  );
}

/** Registra la cláusula de transmisión firmada de la cuenta (versión y fecha de firma). */
export function useFijarClausula(cuentaId: string, claveIdempotencia: string) {
  return useEscritura(
    (clausula: Esquemas["ClausulaTransmisionIn"]) =>
      api.PUT("/api/v1/cuentas/{cuenta_id}/clausula-transmision", {
        params: { path: { cuenta_id: cuentaId }, header: { "Idempotency-Key": claveIdempotencia } },
        body: clausula,
      }),
    useInvalidarCuentas(),
  );
}

/** Valores por defecto, esquema de reglas y catálogos para el formulario de contrato (la API es la fuente, no el navegador). */
export function useOpcionesContrato() {
  return useQuery({
    queryKey: claves.opcionesContrato,
    staleTime: 5 * 60_000,
    queryFn: async () => datos(await api.GET("/api/v1/cuentas/contratos/opciones")),
  });
}

export function useContratos(cuentaId: string | undefined) {
  return useQuery({
    queryKey: claves.contratos(cuentaId ?? ""),
    enabled: cuentaId !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/cuentas/{cuenta_id}/contratos", { params: { path: { cuenta_id: cuentaId! } } })),
  });
}

export function useCrearContrato(cuentaId: string, claveIdempotencia: string) {
  return useEscritura(
    (entrada: ContratoEntrada) =>
      api.POST("/api/v1/cuentas/{cuenta_id}/contratos", {
        params: { path: { cuenta_id: cuentaId }, header: { "Idempotency-Key": claveIdempotencia } },
        body: entrada,
      }),
    useInvalidarCuentas(),
  );
}

export function useEditarContrato(cuentaId: string, claveIdempotencia: string) {
  return useEscritura(
    ({ id, cambios }: { id: string; cambios: ContratoCambios }) =>
      api.PATCH("/api/v1/cuentas/{cuenta_id}/contratos/{contrato_id}", {
        params: { path: { cuenta_id: cuentaId, contrato_id: id }, header: { "Idempotency-Key": claveIdempotencia } },
        body: cambios,
      }),
    useInvalidarCuentas(),
  );
}

type FiltrosUsuarios = { estado?: EstadoUsuario; rol?: string };

/** Usuarios internos de LUCG; el filtro por estado y rol lo aplica la API. */
export function useUsuariosInternos(filtros: FiltrosUsuarios = {}) {
  return useQuery({
    queryKey: claves.usuariosInternos(filtros),
    queryFn: async () => datos(await api.GET("/api/v1/usuarios", { params: { query: filtros } })),
  });
}

/** Usuarios de una cuenta (los ve LUCG o el administrador de esa cuenta). */
export function useUsuariosCuenta(cuentaId: string | undefined, filtros: FiltrosUsuarios = {}) {
  return useQuery({
    queryKey: claves.usuariosCuenta(cuentaId ?? "", filtros),
    enabled: cuentaId !== undefined,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/cuentas/{cuenta_id}/usuarios", {
          params: { path: { cuenta_id: cuentaId! }, query: filtros },
        }),
      ),
  });
}

/** Invitar o cambiar roles toca también a los repartidores: la ficha queda vinculada o libre. */
function useInvalidarUsuarios() {
  const cliente = useQueryClient();
  return () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: claves.usuarios }),
      cliente.invalidateQueries({ queryKey: claves.repartidores }),
    ]);
}

export function useInvitarUsuario(claveIdempotencia: string) {
  return useEscritura(
    (entrada: Esquemas["InvitacionInternaIn"]) =>
      api.POST("/api/v1/usuarios", { body: entrada, params: { header: { "Idempotency-Key": claveIdempotencia } } }),
    useInvalidarUsuarios(),
  );
}

export function useInvitarUsuarioCuenta(cuentaId: string, claveIdempotencia: string) {
  return useEscritura(
    (entrada: Esquemas["InvitacionCuentaIn"]) =>
      api.POST("/api/v1/cuentas/{cuenta_id}/usuarios", {
        body: entrada,
        params: { path: { cuenta_id: cuentaId }, header: { "Idempotency-Key": claveIdempotencia } },
      }),
    useInvalidarUsuarios(),
  );
}

/** Reemplaza los roles de un usuario interno; con el rol repartidor, `repartidorId` vincula su ficha. */
export function useCambiarRoles(claveIdempotencia: string) {
  return useEscritura(
    ({ id, cambios }: { id: string; cambios: Esquemas["RolesUsuarioIn"] }) =>
      api.PATCH("/api/v1/usuarios/{usuario_id}", {
        params: { path: { usuario_id: id }, header: { "Idempotency-Key": claveIdempotencia } },
        body: cambios,
      }),
    useInvalidarUsuarios(),
  );
}

/** Desactiva o reactiva a un usuario; con `cuentaId` usa la ruta de la cuenta (administrador de cuenta). */
export function useCambiarEstadoUsuario(claveIdempotencia: string) {
  return useEscritura(
    ({ id, accion, motivo, cuentaId }: { id: string; accion: AccionEstado; motivo: string; cuentaId?: string }) => {
      const params = { header: { "Idempotency-Key": claveIdempotencia } };
      const body = { motivo };
      if (cuentaId === undefined) {
        return api.POST(
          accion === "desactivar" ? "/api/v1/usuarios/{usuario_id}/desactivar" : "/api/v1/usuarios/{usuario_id}/reactivar",
          { params: { ...params, path: { usuario_id: id } }, body },
        );
      }
      return api.POST(
        accion === "desactivar"
          ? "/api/v1/cuentas/{cuenta_id}/usuarios/{usuario_id}/desactivar"
          : "/api/v1/cuentas/{cuenta_id}/usuarios/{usuario_id}/reactivar",
        { params: { ...params, path: { cuenta_id: cuentaId, usuario_id: id } }, body },
      );
    },
    useInvalidarUsuarios(),
  );
}

export function useTarifas(repartidor: string | undefined) {
  return useQuery({
    queryKey: claves.tarifas(repartidor ?? ""),
    enabled: repartidor !== undefined,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/repartidores/{repartidor_id}/tarifas", { params: { path: { repartidor_id: repartidor! } } }),
      ),
  });
}

/** `valor` viaja como texto con 2 decimales: la API lo recibe como Decimal, nunca como float. */
export type TarifaNueva = {
  valor: string;
  vigente_desde: string;
  vigente_hasta?: string | null;
  municipio_codigo?: string | null;
  /** Solo si la tarifa cambia cargos ya generados: la API exige motivo y la web no decide cuándo. */
  motivo?: string;
};

export function useCrearTarifa(repartidor: string) {
  return useEscritura(
    (tarifa: TarifaNueva) =>
      api.POST("/api/v1/repartidores/{repartidor_id}/tarifas", {
        params: { path: { repartidor_id: repartidor } },
        body: { ...tarifa, corregir: tarifa.motivo !== undefined },
      }),
    useInvalidarLiquidacion(),
  );
}

/** Corregir exige motivo y manda `corregir: true`; si afecta cargos ya generados, la API decide y responde. */
export function useCorregirTarifa(repartidor: string) {
  return useEscritura(
    ({ id, valor, vigenteHasta, motivo }: { id: string; valor?: string; vigenteHasta?: string | null; motivo: string }) =>
      api.PATCH("/api/v1/repartidores/{repartidor_id}/tarifas/{tarifa_id}", {
        params: { path: { repartidor_id: repartidor, tarifa_id: id } },
        body: { valor, vigente_hasta: vigenteHasta, corregir: true, motivo },
      }),
    useInvalidarLiquidacion(),
  );
}

/** Periodos de liquidación (globales) con su estado y, si están cerrados, quién y cuándo. */
export function usePeriodos() {
  return useQuery({
    queryKey: claves.periodos,
    queryFn: async () => datos(await api.GET("/api/v1/liquidacion/periodos")),
  });
}

type PeriodoResumen = { periodo: string; estado: "ABIERTO" | "CERRADO" };

/**
 * Periodo al que navegar cuando la URL no trae uno. Solo elige con los estados que da la API (no es regla de
 * negocio): el ABIERTO más reciente o más antiguo y, si no queda ninguno abierto, el más reciente (solo lectura).
 * Los periodos son `AAAA-MM`, así que el orden de texto es el cronológico.
 */
export function periodoPorDefecto(
  periodos: readonly PeriodoResumen[],
  abierto: "abierto-mas-reciente" | "abierto-mas-antiguo",
): string | undefined {
  const orden = [...periodos].sort((a, b) => a.periodo.localeCompare(b.periodo));
  const abiertos = orden.filter((p) => p.estado === "ABIERTO");
  const elegido = abiertos.length > 0 ? (abierto === "abierto-mas-antiguo" ? abiertos[0] : abiertos.at(-1)) : orden.at(-1);
  return elegido?.periodo;
}

/** La verificación y el reporte del cierre son costosos de calcular: no se piden de nuevo al volver a la pestaña (EF-6). */
const SIN_RECARGA_AUTOMATICA = { staleTime: 45_000, refetchOnWindowFocus: false } as const;

/** Verificación previa del cierre: la misma función que decide el 409 del POST (plan 05). */
export function useVerificacionCierre(periodo: string) {
  return useQuery({
    queryKey: claves.verificacionCierre(periodo),
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () => datos(await api.GET("/api/v1/cierres/imile/{periodo}/verificacion", { params: { path: { periodo } } })),
  });
}

/** Reporte IMILE del periodo: borrador calculado o congelado, según el estado que da la API. */
export function useReporteCierre(periodo: string, cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.reporteCierre(periodo, cuenta ?? ""),
    enabled: cuenta !== undefined,
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () => datos(await api.GET("/api/v1/cierres/imile/{periodo}", {
        params: { path: { periodo }, query: { cuenta_id: cuenta! } },
      })),
  });
}

export function pedirReporteCierreXlsx(periodo: string, cuenta: string) {
  return api.GET("/api/v1/cierres/imile/{periodo}/reporte.xlsx", {
    params: { path: { periodo }, query: { cuenta_id: cuenta } },
    parseAs: "blob",
  });
}

/**
 * Cierra el mes. La API decide (409 con bloqueos, 403 sin permiso); no hay motivo ni vuelta atrás (ADR-018). Sin red falla
 * en el acto: un cierre nunca queda en cola para enviarse después (T-01.5-44).
 */
export function useCerrarMes() {
  return useEscritura(
    (periodo: string) => api.POST("/api/v1/cierres/imile/{periodo}/cerrar", { params: { path: { periodo } } }),
    useInvalidarLiquidacion(),
  );
}

const SONDEO_INICIAL_MS = 5000;
const SONDEO_MAXIMO_MS = 30_000;

/**
 * Resumen por repartidor del periodo; mientras la API diga que faltan cargos por generar se vuelve a pedir con espera
 * creciente: 5 s, 7,5 s, 11 s… hasta 30 s (EF-7).
 */
export function useResumenLiquidacion(periodo: string | undefined, cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resumenLiquidacion(periodo ?? "", cuenta ?? ""),
    // Sin `cuenta_id` la API suma todas las cuentas: se espera a que haya una.
    enabled: periodo !== undefined && cuenta !== undefined,
    refetchInterval: (q) =>
      q.state.data?.por_repartidor.some((r) => r.entregas_por_generar > 0)
        ? Math.min(SONDEO_MAXIMO_MS, SONDEO_INICIAL_MS * 1.5 ** Math.max(0, q.state.dataUpdateCount - 1))
        : false,
    queryFn: async () => datos(await api.GET("/api/v1/liquidacion/periodos/{periodo}/resumen", {
        params: { path: { periodo: periodo! }, query: { cuenta_id: cuenta } },
      })),
  });
}

/** Cargos de un repartidor en el periodo, paginados por la API. */
export function useCargos(
  periodo: string | undefined,
  repartidor: string | undefined,
  cuenta: string | undefined,
  posicion: number,
) {
  return useQuery({
    queryKey: claves.cargos(periodo ?? "", repartidor ?? "", cuenta ?? "", posicion),
    enabled: periodo !== undefined && repartidor !== undefined && cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/liquidacion/periodos/{periodo}/cargos", {
        params: {
          path: { periodo: periodo! },
          query: { repartidor_id: repartidor, cuenta_id: cuenta, posicion, limite: LIMITE_PAGINA },
        },
      })),
  });
}

export function pedirExportableXlsx(periodo: string) {
  return api.GET("/api/v1/liquidacion/periodos/{periodo}/exportable.xlsx", {
    params: { path: { periodo } },
    parseAs: "blob",
  });
}

export function pedirExportableCsv(periodo: string) {
  return api.GET("/api/v1/liquidacion/periodos/{periodo}/exportable.csv", {
    params: { path: { periodo } },
    parseAs: "blob",
  });
}

// --- Relaciones de llegada, recepción por escaneo y actas (2.3) ---
// La consola solo presenta: avance, resultados de lectura y estados del acta los calcula la API (regla 5).
// Cada escritura lleva su `Idempotency-Key` en `clave` (regla 4): la pantalla la crea con `crypto.randomUUID()` antes del
// POST y la conserva para reintentar la misma escritura; la relación usa la clave determinista de `claveImportacion`.

export type EstadoRelacion = Esquemas["RelacionOut"]["estado"];
export type ResultadoFilaRelacion = Esquemas["FilaRelacionOut"]["resultado"];
export type ResultadoLectura = Esquemas["LecturaOut"]["resultado"];
export type EstadoActa = Esquemas["ActaOut"]["estado"];
export type Dano = Esquemas["DanoIn"];

/** Sondeo de la relación mientras la API la importa. */
const SONDEO_RELACION_MS = 2000;

/** La relación sigue importándose en el servidor: solo entonces se sondea. */
export function relacionEnCurso(estado: string | undefined): boolean {
  return estado === "IMPORTANDO";
}

/** Página de relaciones; se refresca cada 5 s mientras alguna siga IMPORTANDO. */
export function useRelaciones(filtros: { cuenta_id?: string; estado?: EstadoRelacion; posicion: number }) {
  return useQuery({
    queryKey: claves.relacionesPagina(filtros),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.items.some((r) => relacionEnCurso(r.estado)) ? 5000 : false),
    queryFn: async () =>
      datos(await api.GET("/api/v1/relaciones", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

/** Detalle de la relación con su avance y una página de filas; se sondea cada 2 s mientras esté IMPORTANDO. */
export function useRelacion(
  id: string | undefined,
  filas: { resultado?: ResultadoFilaRelacion; desde_fila?: number } = {},
) {
  return useQuery({
    queryKey: claves.relacionFilas(id ?? "", filas),
    enabled: id !== undefined,
    // Al cambiar el filtro de filas se conserva la página anterior; nunca la de otra relación.
    placeholderData: (previa) => (previa?.id === id ? previa : undefined),
    refetchInterval: (q) => (relacionEnCurso(q.state.data?.estado) ? SONDEO_RELACION_MS : false),
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/relaciones/{relacion_id}", {
          params: { path: { relacion_id: id! }, query: { ...filas, limite: LIMITE_FILAS } },
        }),
      ),
  });
}

/** Cuentas que suben relaciones (activas y sin conector IMILE); la API decide cuáles. */
export function useCuentasRelacion() {
  return useQuery({
    queryKey: claves.cuentasRelacion,
    queryFn: async () => datos(await api.GET("/api/v1/relaciones/cuentas")),
  });
}

/** Sube la relación (.xlsx o .csv) con la fecha anunciada; misma clave determinista que la importación IMILE. */
export function useSubirRelacion() {
  const cliente = useQueryClient();
  return useEscritura(
    async ({ archivo, cuentaId, fechaAnunciada }: { archivo: File; cuentaId: string; fechaAnunciada: string }) =>
      api.POST("/api/v1/relaciones", {
        // Igual que en la importación IMILE: el serializador manda el File real y deja el boundary al navegador.
        body: { archivo: "", cuenta_id: cuentaId, fecha_anunciada: fechaAnunciada },
        bodySerializer: () => {
          const formulario = new FormData();
          formulario.append("archivo", archivo);
          formulario.append("cuenta_id", cuentaId);
          formulario.append("fecha_anunciada", fechaAnunciada);
          return formulario;
        },
        params: { header: { "Idempotency-Key": await claveImportacion(archivo, cuentaId) } },
      }),
    () => cliente.invalidateQueries({ queryKey: claves.relaciones }),
  );
}

/** Descarga la plantilla LUCG de relación de llegada. */
export function useDescargarPlantilla() {
  return useMutation({
    networkMode: "always",
    mutationFn: () =>
      descargar(api.GET("/api/v1/relaciones/plantilla", { parseAs: "blob" }), "plantilla-relacion-llegada.xlsx"),
  });
}

/** Estado de la sesión de recepción: avance, últimas lecturas y sobrantes, tal como los da la API. */
export function useEstadoRecepcion(id: string | undefined) {
  return useQuery({
    queryKey: claves.recepcion(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/relaciones/{relacion_id}/recepcion", { params: { path: { relacion_id: id! } } })),
  });
}

/** Lo que cambia una escritura de recepción: la sesión y la relación (cuelga del mismo prefijo) y la lista. */
function useInvalidarRecepcion(id: string) {
  const cliente = useQueryClient();
  return () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: claves.relacion(id) }),
      cliente.invalidateQueries({ queryKey: claves.relaciones }),
      cliente.invalidateQueries({ queryKey: claves.operacion.todo }),
    ]);
}

type ConClave = { clave: string };
const cabecera = (clave: string) => ({ "Idempotency-Key": clave });

/**
 * Una lectura de bulto; `hora` es la hora del navegador al leer (regla 7). La pantalla la fija junto con la clave y la
 * conserva al reintentar: el mismo cuerpo con la misma clave (regla 4, HI-01).
 */
export function useRegistrarLectura(id: string) {
  return useEscritura(
    ({ codigo, danado, clave, hora }: { codigo: string; danado?: Dano; hora: string } & ConClave) =>
      api.POST("/api/v1/relaciones/{relacion_id}/lecturas", {
        params: { path: { relacion_id: id }, header: cabecera(clave) },
        body: { codigo, danado: danado ?? null, hora_dispositivo: hora },
      }),
    useInvalidarRecepcion(id),
  );
}

/** Sube la foto JPEG de un daño o un sobrante y devuelve su `foto_id`; reenviar los mismos bytes da el mismo id. */
export function useSubirFoto(id: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (archivo: Blob) =>
      datos(
        await api.POST("/api/v1/relaciones/{relacion_id}/fotos", {
          params: { path: { relacion_id: id } },
          body: { archivo: "" },
          bodySerializer: () => {
            const formulario = new FormData();
            formulario.append("archivo", archivo, "foto.jpg");
            return formulario;
          },
        }),
      ),
  });
}

export function useRegistrarSobrante(id: string) {
  return useEscritura(
    ({ clave, ...sobrante }: Esquemas["SobranteIn"] & ConClave) =>
      api.POST("/api/v1/relaciones/{relacion_id}/sobrantes", {
        params: { path: { relacion_id: id }, header: cabecera(clave) },
        body: sobrante,
      }),
    useInvalidarRecepcion(id),
  );
}

/** Deshace una lectura errónea con motivo; la API decide si se puede (solo coordinador o superadministrador). */
export function useAnularLectura(id: string) {
  return useEscritura(
    ({ clave, ...anulacion }: Esquemas["AnulacionIn"] & ConClave) =>
      api.POST("/api/v1/relaciones/{relacion_id}/anulaciones", {
        params: { path: { relacion_id: id }, header: cabecera(clave) },
        body: anulacion,
      }),
    useInvalidarRecepcion(id),
  );
}

/** Cierra la recepción: la API emite el acta (principal o complementaria) y la devuelve. */
export function useCerrarRecepcion(id: string) {
  const invalidarRecepcion = useInvalidarRecepcion(id);
  const cliente = useQueryClient();
  return useEscritura(
    ({ clave }: ConClave) =>
      api.POST("/api/v1/relaciones/{relacion_id}/cierres", {
        params: { path: { relacion_id: id }, header: cabecera(clave) },
      }),
    () => Promise.all([invalidarRecepcion(), cliente.invalidateQueries({ queryKey: claves.actas })]),
  );
}

/** Cierre definitivo de la relación con motivo; 409 ACTA_PENDIENTE si falta emitir un acta. */
export function useCerrarRelacion(id: string) {
  return useEscritura(
    ({ motivo, clave }: { motivo: string } & ConClave) =>
      api.POST("/api/v1/relaciones/{relacion_id}/cierre", {
        params: { path: { relacion_id: id }, header: cabecera(clave) },
        body: { motivo },
      }),
    useInvalidarRecepcion(id),
  );
}

/** Captura rápida (D-01..D-04): crea el envío en la relación de captura del día; la API decide todo lo demás. */
export function useCapturar() {
  const cliente = useQueryClient();
  return useEscritura(
    ({ clave, ...captura }: Esquemas["CapturaIn"] & ConClave) =>
      api.POST("/api/v1/capturas", { params: { header: cabecera(clave) }, body: captura }),
    () =>
      Promise.all([
        cliente.invalidateQueries({ queryKey: claves.relaciones }),
        cliente.invalidateQueries({ queryKey: ["resolver"] }),
        cliente.invalidateQueries({ queryKey: claves.operacion.todo }),
      ]),
  );
}

/** Crea el envío de un sobrante (D-05) con los datos capturados; la API rechaza un sobrante ya capturado o en acta. */
export function useCrearEnvioDeSobrante(relacionId: string) {
  return useEscritura(
    ({ novedadId, clave, ...envio }: Esquemas["EnvioDeSobranteIn"] & { novedadId: string } & ConClave) =>
      api.POST("/api/v1/relaciones/{relacion_id}/sobrantes/{novedad_id}/envio", {
        params: { path: { relacion_id: relacionId, novedad_id: novedadId }, header: cabecera(clave) },
        body: envio,
      }),
    useInvalidarRecepcion(relacionId),
  );
}

type PedidoEtiquetas = Omit<Esquemas["EtiquetasIn"], "a_pedido"> & { a_pedido?: boolean };

/**
 * Pide el PDF de etiquetas de un envío o de una relación (D-07, D-09) y lo abre para imprimir. Una clave por clic:
 * cada impresión queda auditada. La API decide qué bultos se etiquetan (D-08) y qué datos muestra.
 */
export function useImprimirEtiquetas() {
  return useMutation({
    networkMode: "always",
    // `ventana` se abre en el clic (ver `abrirVentanaPdf`); con `null` la mutación devuelve la URL para «Abrir PDF».
    mutationFn: ({ clave, ventana, a_pedido = false, ...pedido }: PedidoEtiquetas & ConClave & { ventana: Window | null }) =>
      imprimirPdf(
        api.POST("/api/v1/etiquetas", {
          params: { header: cabecera(clave) },
          body: { ...pedido, a_pedido },
          parseAs: "blob",
        }),
        ventana,
      ),
  });
}

/** Página de actas; los filtros los aplica la API. */
export function useActas(filtros: { cuenta_id?: string; relacion_id?: string; estado?: EstadoActa; posicion: number }) {
  return useQuery({
    queryKey: claves.actasPagina(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/actas", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

/** Acta con sus renglones congelados y su huella (la API la verifica al leer). */
export function useActa(id: string | undefined) {
  return useQuery({
    queryKey: claves.acta(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () => datos(await api.GET("/api/v1/actas/{acta_id}", { params: { path: { acta_id: id! } } })),
  });
}

/**
 * URL firmada del PDF, pedida al hacer clic: vence a los 300 s, así que no se guarda en caché.
 * 409 PDF_ACTA_NO_LISTO mientras el worker no lo genere.
 */
export function useUrlPdfActa(id: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async () => datos(await api.GET("/api/v1/actas/{acta_id}/pdf", { params: { path: { acta_id: id } } })),
  });
}

/** La ficha del acta cuelga del prefijo `actas`: invalidarlo refresca la lista y la ficha. */
function useInvalidarActas() {
  const cliente = useQueryClient();
  return () => cliente.invalidateQueries({ queryKey: claves.actas });
}

/** Registra la objeción que la cuenta envió (fecha de recibida y motivo). */
export function useObjetarActa(id: string) {
  return useEscritura(
    ({ clave, ...objecion }: Esquemas["ObjecionIn"] & ConClave) =>
      api.POST("/api/v1/actas/{acta_id}/objecion", {
        params: { path: { acta_id: id }, header: cabecera(clave) },
        body: objecion,
      }),
    useInvalidarActas(),
  );
}

export function useResolverActa(id: string) {
  return useEscritura(
    ({ clave, resolucion }: { resolucion: string } & ConClave) =>
      api.POST("/api/v1/actas/{acta_id}/resolucion", {
        params: { path: { acta_id: id }, header: cabecera(clave) },
        body: { resolucion },
      }),
    useInvalidarActas(),
  );
}

/** Vuelve a notificar un acta cuyos correos fallaron todos; la API decide si procede. */
export function useReenviarActa(id: string) {
  return useEscritura(
    ({ clave }: ConClave) =>
      api.POST("/api/v1/actas/{acta_id}/reenvio", { params: { path: { acta_id: id }, header: cabecera(clave) } }),
    useInvalidarActas(),
  );
}

// --- Bodega e inventario (2.5): la API decide zonas, motivos, alcance y resultados; la consola solo muestra ---

export type Zona = Esquemas["ZonaOut"];
export type MotivoBloqueo = Esquemas["MotivoOut"];
export type ResultadoClasificacion = Esquemas["LecturaClasificacionOut"]["resultado"];
export type EstadoOperativo = Esquemas["EstadoOperativo"];
export type ResultadoLecturaConteo = Esquemas["LecturaConteoOut"]["resultado"];
export type EstadoConteo = Esquemas["ConteoResumenOut"]["estado"];
export type LecturaRegistrada = Esquemas["LecturaRegistradaOut"];

/** Zonas activas del catálogo para los selectores de bodega. */
type PantallaConCuentas = "retenidos" | "inventario" | "devoluciones" | "reportes";
type RespuestaCuentas = { data?: { id: string; nombre: string }[]; error?: unknown; response: Response };

const CUENTAS_FILTRO: Record<PantallaConCuentas, () => Promise<RespuestaCuentas>> = {
  retenidos: () => api.GET("/api/v1/bodega/cuentas"),
  inventario: () => api.GET("/api/v1/inventario/cuentas"),
  devoluciones: () => api.GET("/api/v1/devoluciones/cuentas", { params: { query: { con_lotes: true } } }),
  reportes: () => api.GET("/api/v1/reportes/diarios/cuentas"),
};

/**
 * Cuentas (id y nombre) para los filtros de bodega, inventario, devoluciones y reporte diario, con el permiso de cada
 * pantalla (ME-03): el rol bodega no tiene `cuentas.ver`. `retenidos` usa `envios.bloquear`; `inventario`,
 * `inventario.contar`; `devoluciones`, `devoluciones.ver`, y trae también las cuentas que solo tienen lotes;
 * `reportes`, `reportes.ver`, solo las que tienen algún reporte.
 */
export function useCuentasFiltro(pantalla: PantallaConCuentas) {
  return useQuery({
    queryKey: claves.cuentasFiltro(pantalla),
    queryFn: async () => datos(await CUENTAS_FILTRO[pantalla]()),
  });
}

export function useZonasBodega() {
  return useQuery({
    queryKey: claves.zonasBodega,
    queryFn: async () => datos(await api.GET("/api/v1/bodega/zonas")),
  });
}

/**
 * Motivos de bloqueo que se pueden elegir al retener. La API marca cuáles (`seleccionable`): «No ubicado en conteo»
 * solo se usa desde un conteo cerrado (D-10) y no se ofrece en el selector. Con `todos` (filtros de retenidos) vienen
 * también los no seleccionables.
 */
export function useMotivosBloqueo({ todos = false }: { todos?: boolean } = {}) {
  return useQuery({
    queryKey: claves.motivosBloqueo,
    queryFn: async () => datos(await api.GET("/api/v1/bodega/motivos-bloqueo")),
    select: (motivos) => (todos ? motivos : motivos.filter((m) => m.seleccionable)),
  });
}

/** Zona actual, zona propuesta y si desbloquear exige zona; todo lo decide la API. */
export function useZonaEnvio(envioId: string | undefined) {
  return useQuery({
    queryKey: claves.zonaEnvio(envioId ?? ""),
    enabled: envioId !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/bodega/envios/{envio_id}/zona", { params: { path: { envio_id: envioId! } } })),
  });
}

/** Leer un código para clasificar no registra nada: no lleva clave ni invalida. */
export function useLeerParaClasificar() {
  return useMutation({
    networkMode: "always",
    mutationFn: async (lectura: Esquemas["LecturaBodegaIn"]) =>
      datos(await api.POST("/api/v1/bodega/clasificacion/lecturas", { body: lectura })),
  });
}

/**
 * Escritura de bodega: como `useEscritura`, pero invalida el envío que tocó (el de la respuesta o, si falló, el que se
 * mandó; sin ninguno, todos), los retenidos, la búsqueda y lo que se le pida en `ademas`.
 */
function useEscrituraBodega<V extends ConClave & { envio_id?: string | null; conteo_id?: string | null }, T extends object>(
  pedir: (valores: V) => Promise<{ data?: T; error?: unknown; response: Response }>,
  ademas: readonly (readonly string[])[] = [],
) {
  const cliente = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: async (valores: V) => datos(await pedir(valores)),
    onSettled: (respuesta, _error, valores) => {
      const envioId = (respuesta as { envio_id?: string } | undefined)?.envio_id ?? valores.envio_id;
      return Promise.all([
        cliente.invalidateQueries({ queryKey: envioId ? claves.envio(envioId) : ["envio"] }),
        cliente.invalidateQueries({ queryKey: claves.retenidos }),
        cliente.invalidateQueries({ queryKey: ["resolver"] }),
        cliente.invalidateQueries({ queryKey: claves.operacion.todo }),
        // Retener como no ubicado desde un conteo (ME-02): la ficha vuelve a decir qué se puede retener.
        valores.conteo_id ? cliente.invalidateQueries({ queryKey: claves.conteos }) : undefined,
        ...ademas.map((queryKey) => cliente.invalidateQueries({ queryKey })),
      ]);
    },
  });
}

export function useClasificar() {
  return useEscrituraBodega(({ clave, ...clasificacion }: Esquemas["ClasificacionIn"] & ConClave) =>
    api.POST("/api/v1/bodega/clasificaciones", { params: { header: cabecera(clave) }, body: clasificacion }),
  );
}

/** Retiene un envío o un bulto no ubicado; la respuesta trae el alcance («retenidos» de «total_bultos»). */
export function useRetener() {
  return useEscrituraBodega(({ clave, ...retencion }: Esquemas["RetencionIn"] & ConClave) =>
    api.POST("/api/v1/bodega/bloqueos", { params: { header: cabecera(clave) }, body: retencion }),
  );
}

export function useDesbloquear() {
  return useEscrituraBodega(({ clave, ...desbloqueo }: Esquemas["DesbloqueoIn"] & ConClave) =>
    api.POST("/api/v1/bodega/desbloqueos", { params: { header: cabecera(clave) }, body: desbloqueo }),
  );
}

/** La zona puede cambiar el precio (5.1): refresca también por resolver y facturables. */
export function useCorregirZona() {
  return useEscrituraBodega(
    ({ clave, ...correccion }: Esquemas["CorreccionZonaIn"] & ConClave) =>
      api.POST("/api/v1/bodega/correcciones-zona", { params: { header: cabecera(clave) }, body: correccion }),
    [claves.tarifasCuenta.porResolverTodo, ["facturables"]],
  );
}

/** Sube la foto JPEG de un bloqueo y devuelve su `foto_id`; reenviar los mismos bytes da el mismo id. */
export function useSubirFotoBloqueo(envioId: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (archivo: Blob) =>
      datos(
        await api.POST("/api/v1/bodega/envios/{envio_id}/fotos", {
          params: { path: { envio_id: envioId } },
          body: { archivo: "" },
          bodySerializer: () => {
            const formulario = new FormData();
            formulario.append("archivo", archivo, "foto.jpg");
            return formulario;
          },
        }),
      ),
  });
}

/** Página de retenidos; filtros y días retenido los calcula la API. */
export function useRetenidos(filtros: { cuenta_id?: string; motivo?: string; posicion: number }) {
  return useQuery({
    queryKey: claves.retenidosPagina(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(await api.GET("/api/v1/bodega/retenidos", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

export function useBodegasInventario() {
  return useQuery({
    queryKey: claves.bodegasInventario,
    queryFn: async () => datos(await api.GET("/api/v1/inventario/bodegas")),
  });
}

export function useConteos(filtros: { estado?: EstadoConteo; posicion: number }) {
  return useQuery({
    queryKey: claves.conteosPagina(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(await api.GET("/api/v1/inventario/conteos", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

/** Conteo con sus últimas lecturas y, si está cerrado, su reporte congelado. */
export function useConteo(id: string | undefined) {
  return useQuery({
    queryKey: claves.conteo(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/inventario/conteos/{conteo_id}", { params: { path: { conteo_id: id! } } })),
  });
}

/** La ficha del conteo cuelga de `conteos`: invalidar el prefijo refresca la lista y la ficha. */
function useInvalidarConteos() {
  const cliente = useQueryClient();
  return () => cliente.invalidateQueries({ queryKey: claves.conteos });
}

export function useAbrirConteo() {
  return useEscritura(
    ({ clave, ...conteo }: Esquemas["AbrirConteoIn"] & ConClave) =>
      api.POST("/api/v1/inventario/conteos", { params: { header: cabecera(clave) }, body: conteo }),
    useInvalidarConteos(),
  );
}

/** Una lectura del conteo; la pantalla fija la clave y la hora al leer y las conserva al reintentar (regla 4). */
export function useLeerEnConteo(id: string) {
  return useEscritura(
    ({ clave, ...lectura }: Esquemas["LecturaConteoIn"] & ConClave) =>
      api.POST("/api/v1/inventario/conteos/{conteo_id}/lecturas", {
        params: { path: { conteo_id: id }, header: cabecera(clave) },
        body: lectura,
      }),
    useInvalidarConteos(),
  );
}

/** Cierra el conteo: la API congela el reporte (físico contra lógico) y lo devuelve. */
export function useCerrarConteo(id: string) {
  return useEscritura(
    ({ clave }: ConClave) =>
      api.POST("/api/v1/inventario/conteos/{conteo_id}/cierre", {
        params: { path: { conteo_id: id }, header: cabecera(clave) },
      }),
    useInvalidarConteos(),
  );
}

export function useAnularConteo(id: string) {
  return useEscritura(
    ({ clave, ...anulacion }: Esquemas["AnularConteoIn"] & ConClave) =>
      api.POST("/api/v1/inventario/conteos/{conteo_id}/anulacion", {
        params: { path: { conteo_id: id }, header: cabecera(clave) },
        body: anulacion,
      }),
    useInvalidarConteos(),
  );
}

/** URL firmada del PDF del conteo, pedida al hacer clic (vence pronto, no se guarda en caché). */
export function useUrlPdfConteo(id: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async () =>
      datos(await api.GET("/api/v1/inventario/conteos/{conteo_id}/pdf", { params: { path: { conteo_id: id } } })),
  });
}

// --- Vehículos y hojas de ruta (3.1): la API decide aptitud, avisos y resultados; la consola solo los muestra ---

export type FiltrosVehiculos = Consulta<"/api/v1/vehiculos">;
export type Vehiculo = Esquemas["VehiculoOut"];
export type EstadoHoja = Esquemas["HojaOut"]["estado"];
export type ResultadoAsignacion = Esquemas["LecturaAsignacionOut"]["resultado"];
export type AvisoAsignacion = Esquemas["LecturaAsignacionOut"]["avisos"][number];
export type AvisoHoja = Esquemas["AvisoHojaOut"]["codigo"];

export function useVehiculos(filtros: FiltrosVehiculos = {}) {
  return useQuery({
    queryKey: claves.vehiculosLista(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/vehiculos", { params: { query: filtros } })),
  });
}

export function useVehiculo(id: string | undefined) {
  return useQuery({
    queryKey: claves.vehiculo(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/vehiculos/{vehiculo_id}", { params: { path: { vehiculo_id: id! } } })),
  });
}

/** Tipos de vehículo y categorías de licencia activos (regla 8). */
export function useCatalogosVehiculo() {
  return useQuery({
    queryKey: claves.catalogosVehiculo,
    queryFn: async () => datos(await api.GET("/api/v1/vehiculos/catalogos")),
  });
}

/**
 * La ficha cuelga de `vehiculos`: invalidar el prefijo refresca la lista y la ficha. Las hojas muestran la placa, la
 * capacidad y los avisos de SOAT y RTM que la API deriva del vehículo: también se refrescan.
 */
function useInvalidarVehiculos() {
  const cliente = useQueryClient();
  return () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: claves.vehiculos }),
      cliente.invalidateQueries({ queryKey: claves.hojas }),
    ]);
}

export function useCrearVehiculo() {
  return useEscritura(
    ({ clave, ...vehiculo }: Esquemas["VehiculoIn"] & ConClave) =>
      api.POST("/api/v1/vehiculos", { params: { header: cabecera(clave) }, body: vehiculo }),
    useInvalidarVehiculos(),
  );
}

export function useEditarVehiculo(id: string) {
  return useEscritura(
    ({ clave, ...cambios }: Esquemas["VehiculoCambiosIn"] & ConClave) =>
      api.PATCH("/api/v1/vehiculos/{vehiculo_id}", {
        params: { path: { vehiculo_id: id }, header: cabecera(clave) },
        body: cambios,
      }),
    useInvalidarVehiculos(),
  );
}

/** Relación de vehículos en Excel con los mismos filtros de la lista. */
export function descargarRelacionVehiculos(filtros: FiltrosVehiculos = {}) {
  return descargar(
    api.GET("/api/v1/vehiculos/relacion.xlsx", { params: { query: filtros }, parseAs: "blob" }),
    "relacion-vehiculos.xlsx",
  );
}

/** Hojas de una fecha (AAAA-MM-DD) con cuántos bultos están por recibir y recibidos. */
export function useHojas(fecha: string) {
  return useQuery({
    queryKey: claves.hojasFecha(fecha),
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/hojas-ruta", { params: { query: { fecha } } })),
  });
}

export function useHoja(id: string | undefined) {
  return useQuery({
    queryKey: claves.hoja(id ?? ""),
    enabled: id !== undefined,
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () =>
      datos(await api.GET("/api/v1/hojas-ruta/{hoja_id}", { params: { path: { hoja_id: id! } } })),
  });
}

/**
 * Escritura de una hoja: invalida su ficha y las listas por fecha; si toca bultos (`envios`), también los envíos y la
 * búsqueda (la hoja vigente del bulto sale en el detalle del envío). Mover refresca además la hoja de origen.
 */
function useEscrituraRutas<V extends ConClave, T extends object>(
  hojaId: string,
  pedir: (valores: V) => Promise<{ data?: T; error?: unknown; response: Response }>,
  envios: boolean,
  ademas: readonly QueryKey[] = [],
) {
  const cliente = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: async (valores: V) => datos(await pedir(valores)),
    onSettled: (respuesta) => {
      const origen = (respuesta as { hoja_origen_id?: string } | undefined)?.hoja_origen_id;
      return Promise.all([
        cliente.invalidateQueries({ queryKey: claves.hoja(hojaId) }),
        cliente.invalidateQueries({ queryKey: claves.hojasListas }),
        cliente.invalidateQueries({ queryKey: claves.operacion.todo }),
        origen ? cliente.invalidateQueries({ queryKey: claves.hoja(origen) }) : undefined,
        envios ? cliente.invalidateQueries({ queryKey: ["envio"] }) : undefined,
        envios ? cliente.invalidateQueries({ queryKey: ["resolver"] }) : undefined,
        ...ademas.map((queryKey) => cliente.invalidateQueries({ queryKey })),
      ]);
    },
  });
}

/** Crea la hoja; la respuesta trae su id para abrirla. Solo refresca las listas por fecha. */
export function useCrearHoja() {
  const cliente = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ clave, ...hoja }: Esquemas["HojaIn"] & ConClave) =>
      datos(await api.POST("/api/v1/hojas-ruta", { params: { header: cabecera(clave) }, body: hoja })),
    onSettled: () => cliente.invalidateQueries({ queryKey: claves.hojasListas }),
  });
}

export function useCambiarVehiculo(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...cambio }: Esquemas["CambioVehiculoIn"] & ConClave) =>
      api.PATCH("/api/v1/hojas-ruta/{hoja_id}/vehiculo", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: cambio,
      }),
    false,
  );
}

export function useRegistrarSalida(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...salida }: Esquemas["SalidaIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/salida", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: salida,
      }),
    false,
  );
}

/** Leer un código para asignar no registra nada: no lleva clave ni invalida. */
export function useLeerParaAsignar(hojaId: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (lectura: Esquemas["LecturaBodegaIn"]) =>
      datos(
        await api.POST("/api/v1/hojas-ruta/{hoja_id}/lecturas", {
          params: { path: { hoja_id: hojaId } },
          body: lectura,
        }),
      ),
  });
}

export function useAsignar(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...asignacion }: Esquemas["AsignacionIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/asignaciones", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: asignacion,
      }),
    true,
  );
}

export function useDesasignar(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...desasignacion }: Esquemas["DesasignacionIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/desasignaciones", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: desasignacion,
      }),
    true,
  );
}

/** Mueve a esta hoja un bulto asignado en otra; la API exige `confirma: true` (D-12). */
export function useMover(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...movimiento }: Esquemas["MovimientoIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/movimientos", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: movimiento,
      }),
    true,
  );
}

// ---------------------------------------------------------------------------------------------------------------------
// Cierre de ruta y novedades (3.4). Los hooks no deciden nada (regla 5): la API cuenta, valida y responde.

/** Resumen del cierre de la hoja (entregados, sin resolver, retornados, faltantes, recaudo). No escribe nada. */
export function useCierre(hojaId: string | undefined) {
  return useQuery({
    queryKey: claves.cierreRuta(hojaId ?? ""),
    enabled: hojaId !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/hojas-ruta/{hoja_id}/cierre", { params: { path: { hoja_id: hojaId! } } })),
  });
}

/** Hojas EN_CURSO de días anteriores: la API decide cuáles siguen sin cerrar. */
export function useHojasSinCerrar() {
  return useQuery({
    queryKey: claves.hojasSinCerrar,
    queryFn: async () => datos(await api.GET("/api/v1/hojas-ruta", { params: { query: { sin_cerrar: true } } })),
  });
}

/** Bodega escanea un bulto que vuelve; si el envío agotó sus intentos pasa a la lista de novedades. */
export function useRetornar(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...retorno }: Esquemas["RetornoIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/retornos", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: retorno,
      }),
    true,
    [claves.novedades],
  );
}

export function useConfirmarFaltante(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...faltante }: Esquemas["FaltanteIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/faltantes", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: faltante,
      }),
    true,
    [claves.novedades],
  );
}

export function useLegalizar(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...legalizacion }: Esquemas["LegalizacionIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/legalizaciones", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: legalizacion,
      }),
    true,
  );
}

/** Regreso del vehículo: la hoja pasa a CERRADA y lo asignado sin recoger se desasigna, por eso refresca los envíos. */
export function useRegistrarRegreso(hojaId: string) {
  return useEscrituraRutas(
    hojaId,
    ({ clave, ...regreso }: Esquemas["RegresoIn"] & ConClave) =>
      api.POST("/api/v1/hojas-ruta/{hoja_id}/regreso", {
        params: { path: { hoja_id: hojaId }, header: cabecera(clave) },
        body: regreso,
      }),
    true,
  );
}

export type FiltrosNovedades = Consulta<"/api/v1/novedades">;
export type DecisionNovedad = Esquemas["DecisionNovedadIn"]["decision"];

/** Envíos con novedad; `agotados` y `estado` viajan como query: el filtro lo aplica la API. */
export function useNovedades(filtros: FiltrosNovedades = {}) {
  return useQuery({
    queryKey: claves.novedadesLista(filtros),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () => datos(await api.GET("/api/v1/novedades", { params: { query: filtros } })),
  });
}

/** Reintentar, intento extra con motivo o reprogramar; la API valida la decisión y registra el evento. */
export function useDecidirNovedad() {
  const cliente = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ clave, ...decision }: Esquemas["DecisionNovedadIn"] & ConClave) =>
      datos(await api.POST("/api/v1/novedades/decisiones", { params: { header: cabecera(clave) }, body: decision })),
    onSettled: () =>
      Promise.all([
        cliente.invalidateQueries({ queryKey: claves.novedades }),
        cliente.invalidateQueries({ queryKey: ["envio"] }),
        cliente.invalidateQueries({ queryKey: claves.operacion.todo }),
      ]),
  });
}

/**
 * Prueba de cada novedad del envío (nota, fotos, GPS): solo para quien ve entregas. `staleTime: 0`: las URL firmadas
 * vencen pronto y no se guardan (T-3.3-47).
 */
export function usePruebaNovedad(envioId: string, habilitado: boolean) {
  return useQuery({
    queryKey: claves.pruebaNovedad(envioId),
    enabled: habilitado,
    staleTime: 0,
    queryFn: async () =>
      datos(await api.GET("/api/v1/envios/{envio_id}/novedades", { params: { path: { envio_id: envioId } } })),
  });
}

// --- Bandeja de conflictos (3.5, ADR-034): la API decide qué se puede hacer (`acciones_permitidas`) y los avisos ---

export type FiltrosConflictos = Consulta<"/api/v1/conflictos">;
export type FiltrosResumenConflictos = Consulta<"/api/v1/conflictos/resumen">;
export type AccionConflicto = Esquemas["ResolucionConflictoIn"]["accion"];
export type EstadoConflicto = Esquemas["ConflictoOut"]["estado"];
type ResolucionConflicto = Esquemas["ResolucionConflictoIn"] & { conflicto_id: string } & ConClave;

/** Conflictos por estado (ABIERTO por defecto en la API), de una hoja o de un envío si se piden. */
export function useConflictos(filtros: FiltrosConflictos = {}) {
  return useQuery({
    queryKey: claves.conflictosLista(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () => datos(await api.GET("/api/v1/conflictos", { params: { query: filtros } })),
  });
}

/** Detalle para decidir. `staleTime: 0`: las URL firmadas de las fotos vencen pronto y no se guardan (regla 6). */
export function useConflicto(id: string | undefined) {
  return useQuery({
    queryKey: claves.conflicto(id ?? ""),
    enabled: id !== undefined,
    staleTime: 0,
    queryFn: async () =>
      datos(await api.GET("/api/v1/conflictos/{conflicto_id}", { params: { path: { conflicto_id: id! } } })),
  });
}

/**
 * Contador de abiertos (menú, hoja, envío). `habilitado` solo con `conflictos.ver`: sin el permiso la API responde 403
 * y no se pide (Pitfall 11). Un minuto de frescura basta para un contador.
 */
export function useResumenConflictos(filtros: FiltrosResumenConflictos = {}, habilitado: boolean) {
  return useQuery({
    queryKey: claves.conflictosResumen(filtros),
    enabled: habilitado,
    staleTime: 60_000,
    queryFn: async () => datos(await api.GET("/api/v1/conflictos/resumen", { params: { query: filtros } })),
  });
}

/**
 * Aplicar o descartar con motivo (D-05). La clave la fija la pantalla y se conserva al reintentar (regla 4). Aplicar
 * escribe eventos del envío y cambia lo que muestran las hojas: se refrescan conflictos, envíos y hojas.
 */
export function useResolverConflicto() {
  const cliente = useQueryClient();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ conflicto_id, clave, ...resolucion }: ResolucionConflicto) =>
      datos(
        await api.POST("/api/v1/conflictos/{conflicto_id}/resolucion", {
          params: { path: { conflicto_id }, header: cabecera(clave) },
          body: resolucion,
        }),
      ),
    onSettled: () =>
      Promise.all([
        cliente.invalidateQueries({ queryKey: claves.conflictos }),
        cliente.invalidateQueries({ queryKey: ["envio"] }),
        cliente.invalidateQueries({ queryKey: claves.hojas }),
        cliente.invalidateQueries({ queryKey: claves.operacion.todo }),
      ]),
  });
}

// --- Devoluciones (4.1, ADR-035): la API decide qué entra, qué bloquea el cierre y qué acciones hay ---

export type FiltrosPorDevolver = Consulta<"/api/v1/devoluciones">;
export type FiltrosLotes = Consulta<"/api/v1/devoluciones/lotes">;

export type AccionDevolucion = Esquemas["EnvioOut"]["acciones_devolucion"][number];
export type AccionLote = Esquemas["LoteDetalleOut"]["acciones_permitidas"][number];
export type AccionBulto = Esquemas["BultoLoteOut"]["acciones"][number];
export type PermisoDevolucion = `devoluciones.${"ver" | "decidir" | "armar" | "confirmar"}`;

/** El permiso que exige la ruta de cada acción: las acciones que manda la API no dependen del rol. */
const PERMISO_DE_ACCION: Record<AccionDevolucion | AccionLote | AccionBulto, PermisoDevolucion> = {
  DEVOLVER: "devoluciones.decidir",
  CANCELAR: "devoluciones.decidir",
  ESCANEAR: "devoluciones.armar",
  CERRAR: "devoluciones.armar",
  ANULAR: "devoluciones.armar",
  REGISTRAR_SALIDA: "devoluciones.armar",
  EDITAR_REFERENCIA: "devoluciones.armar",
  CONFIRMAR_RECIBO: "devoluciones.confirmar",
  REENVIAR_CORREO: "devoluciones.confirmar",
  DECLARAR_SINIESTRO: "devoluciones.confirmar",
};

/**
 * Cruza lo que ofrece la API con los permisos de quien entra: una acción se muestra solo con las dos cosas (UI-SPEC,
 * «Quién ve qué»). Mientras el perfil no llega no se permite nada.
 */
export function useAccionesDevolucion() {
  const permisos: readonly string[] = useYo().data?.permisos ?? [];
  const puede = (permiso: PermisoDevolucion) => permisos.includes(permiso);
  return {
    puede,
    /** Una API anterior a 4.1 (durante un despliegue) no manda las acciones: no se ofrece ninguna. */
    permitidas: <A extends keyof typeof PERMISO_DE_ACCION>(acciones: readonly A[] | undefined): A[] =>
      (acciones ?? []).filter((a) => puede(PERMISO_DE_ACCION[a])),
  };
}

export function usePorDevolver(filtros: FiltrosPorDevolver = {}) {
  return useQuery({
    queryKey: claves.porDevolver(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(await api.GET("/api/v1/devoluciones", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

/** Con `enUso`, los motivos de los envíos por devolver (para el filtro); sin él, el catálogo que se puede elegir. */
export function useMotivosDevolucion({ enUso = false }: { enUso?: boolean } = {}) {
  return useQuery({
    queryKey: claves.motivosDevolucion(enUso),
    queryFn: async () =>
      datos(await api.GET("/api/v1/devoluciones/motivos", { params: { query: { en_uso: enUso } } })),
  });
}

/** Cuentas con las que se puede abrir un lote, cada una con sus envíos por devolver. */
export function useCuentasPorDevolver() {
  return useQuery({
    queryKey: claves.cuentasPorDevolver,
    queryFn: async () =>
      datos(await api.GET("/api/v1/devoluciones/cuentas", { params: { query: { con_lotes: false } } })),
  });
}

/** Lo que pasaría al devolver el envío; `staleTime: 0` porque sus bultos cambian con la operación. */
export function usePropuestaDevolucion(envioId: string | undefined) {
  return useQuery({
    queryKey: claves.propuestaDevolucion(envioId ?? ""),
    enabled: envioId !== undefined,
    staleTime: 0,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/devoluciones/envios/{envio_id}/propuesta", { params: { path: { envio_id: envioId! } } }),
      ),
  });
}

export function useLotesDevolucion(filtros: FiltrosLotes = {}) {
  return useQuery({
    queryKey: claves.lotesDevolucion(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(await api.GET("/api/v1/devoluciones/lotes", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

const SONDEO_CORREO = 5000;
/** Un correo que no sale en este tiempo se deja de consultar: la ficha se refresca al volver a la ventana. */
const TOPE_SONDEO_CORREO = 120_000;

/** Intervalo de una ficha que espera un correo: cada 5 s mientras esté pendiente, con tope desde que se vio. */
function useSondeoCorreo() {
  const desde = useRef<number | null>(null);
  return (pendiente: boolean) => {
    if (!pendiente) desde.current = null;
    else desde.current ??= Date.now();
    return desde.current !== null && Date.now() - desde.current < TOPE_SONDEO_CORREO ? SONDEO_CORREO : false;
  };
}

/**
 * Ficha del lote; se consulta cada 5 s solo mientras el worker debe algo: el PDF del acta o, con tope, el correo
 * pendiente.
 */
export function useLoteDevolucion(id: string | undefined) {
  const sondeoCorreo = useSondeoCorreo();
  return useQuery({
    queryKey: claves.loteDevolucion(id ?? ""),
    enabled: id !== undefined,
    refetchInterval: (q) => {
      const lote = q.state.data;
      const porCorreo = sondeoCorreo(lote?.correo?.estado === "PENDIENTE");
      return lote?.acta && !lote.pdf_listo ? SONDEO_CORREO : porCorreo;
    },
    queryFn: async () =>
      datos(await api.GET("/api/v1/devoluciones/lotes/{lote_id}", { params: { path: { lote_id: id! } } })),
  });
}

export function useFaltantesLote(id: string, posicion: number) {
  return useQuery({
    queryKey: claves.faltantesLote(id, posicion),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/devoluciones/lotes/{lote_id}/faltantes", {
          params: { path: { lote_id: id }, query: { posicion, limite: LIMITE_PAGINA } },
        }),
      ),
  });
}

export function useBultosLote(id: string, posicion: number) {
  return useQuery({
    queryKey: claves.bultosLote(id, posicion),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/devoluciones/lotes/{lote_id}/bultos", {
          params: { path: { lote_id: id }, query: { posicion, limite: LIMITE_PAGINA } },
        }),
      ),
  });
}

/** Todos los bultos que un recibo puede traer, sin paginar. */
export function usePorConfirmar(id: string) {
  return useQuery({
    queryKey: claves.porConfirmar(id),
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/devoluciones/lotes/{lote_id}/por-confirmar", { params: { path: { lote_id: id } } }),
      ),
  });
}

/**
 * Una devolución cambia las listas y fichas del módulo, sus cuentas, el envío y su búsqueda, novedades, retenidos y,
 * al cerrar, recibir o declarar un siniestro, el tablero.
 */
function useInvalidarDevoluciones() {
  const cliente = useQueryClient();
  return () =>
    Promise.all(
      [
        claves.operacion.todo,
        claves.devoluciones,
        claves.cuentasFiltro("devoluciones"),
        ["envio"],
        ["resolver"],
        claves.novedades,
        claves.retenidos,
        ["resumen"],
        ["vencimientos"],
      ].map((queryKey) => cliente.invalidateQueries({ queryKey })),
    );
}

export function useDevolverEnvio() {
  return useEscritura(
    ({ envio_id, clave, ...decision }: Esquemas["DevolverIn"] & ConClave & { envio_id: string }) =>
      api.POST("/api/v1/devoluciones/envios/{envio_id}", {
        params: { path: { envio_id }, header: cabecera(clave) },
        body: decision,
      }),
    useInvalidarDevoluciones(),
  );
}

export function useCancelarDevolucion() {
  return useEscritura(
    ({ envio_id, clave, ...cancelacion }: Esquemas["CancelarDevolucionIn"] & ConClave & { envio_id: string }) =>
      api.POST("/api/v1/devoluciones/envios/{envio_id}/cancelacion", {
        params: { path: { envio_id }, header: cabecera(clave) },
        body: cancelacion,
      }),
    useInvalidarDevoluciones(),
  );
}

/** Consultar códigos para «Marcar envíos» no escribe: ni clave ni invalidación. */
export function useConsultarCodigos() {
  return useMutation({
    networkMode: "always",
    mutationFn: async (consulta: Esquemas["ConsultaDevolucionIn"]) =>
      datos(await api.POST("/api/v1/devoluciones/consulta", { body: consulta })),
  });
}

export function useMarcarDevoluciones() {
  return useEscritura(
    ({ clave, ...marcas }: Esquemas["MarcarIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/marcas", { params: { header: cabecera(clave) }, body: marcas }),
    useInvalidarDevoluciones(),
  );
}

export function useAbrirLote() {
  return useEscritura(
    ({ clave, ...lote }: Esquemas["AbrirLoteIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/lotes", { params: { header: cabecera(clave) }, body: lote }),
    useInvalidarDevoluciones(),
  );
}

/**
 * Una lectura al armar el lote; la pantalla fija la clave y la hora al leer y las conserva al reintentar. Refresca sin
 * esperar: el resultado y su señal salen en cuanto responde la API.
 */
export function useLeerLote(id: string) {
  const invalidar = useInvalidarDevoluciones();
  return useEscritura(
    ({ clave, ...lectura }: Esquemas["LecturaLoteIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/lecturas", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
        body: lectura,
      }),
    () => void invalidar(),
  );
}

export function useQuitarBulto(id: string) {
  return useEscritura(
    ({ bulto_id, clave }: ConClave & { bulto_id: string }) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/bultos/{bulto_id}/retiro", {
        params: { path: { lote_id: id, bulto_id }, header: cabecera(clave) },
      }),
    useInvalidarDevoluciones(),
  );
}

export function useAnularLote(id: string) {
  return useEscritura(
    ({ clave, ...anulacion }: Esquemas["AnularLoteIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/anulacion", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
        body: anulacion,
      }),
    useInvalidarDevoluciones(),
  );
}

export function useReferenciaLote(id: string) {
  return useEscritura(
    ({ clave, ...referencia }: Esquemas["ReferenciaLoteIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/referencia", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
        body: referencia,
      }),
    useInvalidarDevoluciones(),
  );
}

export function useCerrarLote(id: string) {
  return useEscritura(
    ({ clave }: ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/cierre", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
      }),
    useInvalidarDevoluciones(),
  );
}

export function useSalidaLote(id: string) {
  return useEscritura(
    ({ clave, ...salida }: Esquemas["SalidaLoteIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/salida", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
        body: salida,
      }),
    useInvalidarDevoluciones(),
  );
}

export function useReenviarCorreoLote(id: string) {
  return useEscritura(
    ({ clave }: ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/notificacion", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
      }),
    useInvalidarDevoluciones(),
  );
}

/** URL firmada del PDF del acta: se pide al hacer clic y no se guarda (`gcTime: 0`, T-4.1-40). */
export function useUrlActaDevolucion(id: string) {
  return useMutation({
    networkMode: "always",
    gcTime: 0,
    mutationFn: async () =>
      datos(await api.GET("/api/v1/devoluciones/lotes/{lote_id}/pdf", { params: { path: { lote_id: id } } })),
  });
}

/** URL firmada del acta firmada de un recibo, igual de efímera. */
export function useUrlActaFirmada() {
  return useMutation({
    networkMode: "always",
    gcTime: 0,
    mutationFn: async (reciboId: string) =>
      datos(
        await api.GET("/api/v1/devoluciones/recibos/{recibo_id}/acta-firmada", {
          params: { path: { recibo_id: reciboId } },
        }),
      ),
  });
}

/**
 * Sube la foto o el PDF del acta firmada y devuelve su sha256 y su tipo, que viajan con el recibo. No lleva clave: la
 * API guarda por contenido y reenviar los mismos bytes no duplica.
 */
export function useSubirActaFirmada(id: string) {
  return useEscritura(
    (archivo: File) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/acta-firmada", {
        params: { path: { lote_id: id } },
        body: { archivo: "" },
        bodySerializer: () => {
          const formulario = new FormData();
          formulario.append("archivo", archivo);
          return formulario;
        },
      }),
    useInvalidarDevoluciones(),
  );
}

export function useRegistrarRecibo(id: string) {
  return useEscritura(
    ({ clave, ...recibo }: Esquemas["ReciboIn"] & ConClave) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/recibos", {
        params: { path: { lote_id: id }, header: cabecera(clave) },
        body: recibo,
      }),
    useInvalidarDevoluciones(),
  );
}

export function useDeclararSiniestro(id: string) {
  return useEscritura(
    ({ bulto_id, clave, ...siniestro }: Esquemas["SiniestroIn"] & ConClave & { bulto_id: string }) =>
      api.POST("/api/v1/devoluciones/lotes/{lote_id}/bultos/{bulto_id}/siniestro", {
        params: { path: { lote_id: id, bulto_id }, header: cabecera(clave) },
        body: siniestro,
      }),
    useInvalidarDevoluciones(),
  );
}

/** El lote cerrado en .xlsx, para `descargar`. */
export function pedirLoteXlsx(id: string) {
  return api.GET("/api/v1/devoluciones/lotes/{lote_id}/exportacion", {
    params: { path: { lote_id: id } },
    parseAs: "blob",
  });
}

// --- Reporte diario (4.2, D-05): la API decide estados, cifras y si se puede reenviar ---

export type FiltrosReportesDiarios = Consulta<"/api/v1/reportes/diarios">;

export function useReportesDiarios(filtros: FiltrosReportesDiarios = {}) {
  return useQuery({
    queryKey: claves.reportesDiariosLista(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(await api.GET("/api/v1/reportes/diarios", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

/** Detalle del reporte; mientras haya un correo pendiente (el primero o un reenvío) se consulta como el del lote. */
export function useReporteDiario(id: string | undefined) {
  const sondeoCorreo = useSondeoCorreo();
  return useQuery({
    queryKey: claves.reporteDiario(id ?? ""),
    enabled: id !== undefined,
    refetchInterval: (q) => sondeoCorreo(q.state.data?.correos.some((c) => c.estado === "PENDIENTE") ?? false),
    queryFn: async () =>
      datos(await api.GET("/api/v1/reportes/diarios/{reporte_id}", { params: { path: { reporte_id: id! } } })),
  });
}

/** URL firmada del Excel: se pide al hacer clic y no se guarda (`gcTime: 0`, T-4.2-46). */
export function useUrlReporteDiario(id: string) {
  return useMutation({
    networkMode: "always",
    gcTime: 0,
    mutationFn: async () =>
      datos(await api.GET("/api/v1/reportes/diarios/{reporte_id}/excel", { params: { path: { reporte_id: id } } })),
  });
}

/** La pantalla fija la clave con `useIntencion` y la conserva al reintentar: no sale dos veces (T-4.2-45). */
export function useReenviarReporte(id: string) {
  const cliente = useQueryClient();
  return useEscritura(
    ({ clave }: ConClave) =>
      api.POST("/api/v1/reportes/diarios/{reporte_id}/notificacion", {
        params: { path: { reporte_id: id }, header: cabecera(clave) },
      }),
    () => cliente.invalidateQueries({ queryKey: claves.reportesDiarios }),
  );
}

// --- Facturables (4.2, D-10 a D-16): la API calcula la lista, su verificación y su huella. Calcularla es costoso: no se
// pide de nuevo al volver a la ventana ---

export function useCuentasFacturables() {
  return useQuery({
    queryKey: claves.cuentasFacturables,
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () => datos(await api.GET("/api/v1/facturables/cuentas")),
  });
}

/** Meses de la cuenta y en cuál abre la pantalla. */
export function useMesesFacturables(cuentaId: string | undefined) {
  return useQuery({
    queryKey: claves.mesesFacturables(cuentaId ?? ""),
    enabled: cuentaId !== undefined,
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () =>
      datos(await api.GET("/api/v1/facturables/{cuenta_id}/meses", { params: { path: { cuenta_id: cuentaId! } } })),
  });
}

/** La lista confirmada o el borrador con su verificación previa. */
export function useFacturables(cuentaId: string | undefined, periodo: string | undefined) {
  return useQuery({
    queryKey: claves.listaFacturables(cuentaId ?? "", periodo ?? ""),
    enabled: cuentaId !== undefined && periodo !== undefined,
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/facturables/{cuenta_id}/{periodo}", {
          params: { path: { cuenta_id: cuentaId!, periodo: periodo! } },
        }),
      ),
  });
}

/** Envíos del mes que no suman, paginados por la API. */
export function usePorRevisar(cuentaId: string | undefined, periodo: string | undefined, posicion: number) {
  return useQuery({
    queryKey: claves.porRevisar(cuentaId ?? "", periodo ?? "", posicion),
    enabled: cuentaId !== undefined && periodo !== undefined,
    placeholderData: keepPreviousData,
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/facturables/{cuenta_id}/{periodo}/por-revisar", {
          params: { path: { cuenta_id: cuentaId!, periodo: periodo! }, query: { posicion, limite: LIMITE_PAGINA } },
        }),
      ),
  });
}

/** La lista en .xlsx (borrador o confirmada), para `descargar`. */
export function pedirFacturablesXlsx(cuentaId: string, periodo: string) {
  return api.GET("/api/v1/facturables/{cuenta_id}/{periodo}/excel", {
    params: { path: { cuenta_id: cuentaId, periodo } },
    parseAs: "blob",
  });
}

/**
 * Congela la lista que se vio: viaja su huella (D-14). Al terminar, también si la API la rechazó porque cambió, se
 * vuelve a pedir lo de esa cuenta.
 */
export function useConfirmarFacturables(cuentaId: string, periodo: string) {
  const cliente = useQueryClient();
  return useEscritura(
    ({ clave, ...confirmacion }: Esquemas["ConfirmarFacturablesIn"] & ConClave) =>
      api.POST("/api/v1/facturables/{cuenta_id}/{periodo}/confirmacion", {
        params: { path: { cuenta_id: cuentaId, periodo }, header: cabecera(clave) },
        body: confirmacion,
      }),
    () => cliente.invalidateQueries({ queryKey: claves.facturablesCuenta(cuentaId) }),
  );
}

// --- Operación e indicadores (4.3): cifras, niveles y porcentajes llegan calculados por la API (regla 5) ---

export type FiltrosPendientesOperacion = Consulta<"/api/v1/operacion/pendientes">;
export type FiltroPlazoPendiente = NonNullable<FiltrosPendientesOperacion["plazo"]>;
export type GrupoPendiente = NonNullable<FiltrosPendientesOperacion["grupo"]>;
export type ResumenOperacion = Esquemas["ResumenOperacionOut"];
export type CuentaOperacion = Esquemas["CuentaOperacionOut"];
export type PendienteOperacion = Esquemas["PendienteOperacionOut"];
export type FiltrosIndicadores = Consulta<"/api/v1/operacion/indicadores">;
export type Indicadores = Esquemas["IndicadoresOut"];
export type FilaIndicadores = Esquemas["FilaIndicadoresOut"];

/** Cifras del tablero, de todas las cuentas o de una. */
export function useResumenOperacion(cuentaId?: string) {
  return useQuery({
    queryKey: claves.operacion.resumen(cuentaId ?? ""),
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () =>
      datos(await api.GET("/api/v1/operacion/resumen", { params: { query: { cuenta_id: cuentaId } } })),
  });
}

/** Página de envíos sin entregar de todas las cuentas; los filtros los aplica la API. */
export function usePendientesOperacion(filtros: FiltrosPendientesOperacion) {
  return useQuery({
    queryKey: claves.operacion.pendientes(filtros),
    placeholderData: keepPreviousData,
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/operacion/pendientes", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } }),
      ),
  });
}

/** Contador «Por atender» del menú (D-15). `habilitado` solo con `operacion.ver` confirmado. */
export function useContadorPlazos(habilitado: boolean) {
  return useQuery({
    queryKey: claves.operacion.contador,
    enabled: habilitado,
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () => datos(await api.GET("/api/v1/operacion/contador")),
  });
}

/** Las tres tablas de indicadores. Sin recarga automática; `activo: false` mientras los filtros no sean válidos. */
export function useIndicadores(filtros: FiltrosIndicadores, { activo = true }: { activo?: boolean } = {}) {
  return useQuery({
    queryKey: claves.operacion.indicadores(filtros),
    enabled: activo && filtros.desde !== "" && filtros.hasta !== "",
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () => datos(await api.GET("/api/v1/operacion/indicadores", { params: { query: filtros } })),
  });
}

/** Los indicadores en .xlsx, para `descargar`. */
export function pedirIndicadoresXlsx(filtros: FiltrosIndicadores) {
  return api.GET("/api/v1/operacion/indicadores/excel", { params: { query: filtros }, parseAs: "blob" });
}

// --- PQR (4.3): el plazo, la cuenta, el número y las acciones permitidas los decide la API ---

export type FiltrosPqr = Consulta<"/api/v1/pqr">;
export type PqrDetalle = Esquemas["PqrOut"];
export type PqrFila = Esquemas["PqrFilaOut"];
export type MovimientoPqr = Esquemas["MovimientoPqrOut"];
export type PlazoDePqr = Esquemas["PlazoPqrOut"];
export type ResponsablePqr = Esquemas["ResponsablePqrOut"];
export type ClasePqr = Esquemas["PqrIn"]["clase"];
export type MotivoReclamo = NonNullable<Esquemas["PqrIn"]["motivo_reclamo"]>;
export type RelacionPqr = Esquemas["PqrIn"]["relacion"];
export type CanalPqr = Esquemas["PqrIn"]["canal"];
export type EstadoPqr = PqrDetalle["estado"];
export type AccionPqr = PqrDetalle["acciones_permitidas"][number];
export type AdjuntoPqr = Esquemas["AdjuntoPqrOut"];

/** Página de PQR, las sin cerrar por vencimiento. `activo: false` no pide nada. */
export function usePqrs(filtros: FiltrosPqr = {}, { activo = true }: { activo?: boolean } = {}) {
  return useQuery({
    queryKey: claves.pqr.lista(filtros),
    enabled: activo,
    placeholderData: keepPreviousData,
    refetchInterval: REFRESCO_PLAZOS_MS,
    queryFn: async () =>
      datos(await api.GET("/api/v1/pqr", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } })),
  });
}

/**
 * Ficha de la PQR con su historial. Sin refresco periódico, pero sí se vuelve a pedir al regresar a la pestaña y tras
 * cada escritura, también fallida: los diálogos fijan la que había al abrirlos y no siguen a esta (`useFichaVista`).
 */
export function usePqr(id: string | undefined) {
  return useQuery({
    queryKey: claves.pqr.ficha(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () => datos(await api.GET("/api/v1/pqr/{pqr_id}", { params: { path: { pqr_id: id! } } })),
  });
}

/** Quién puede quedar como responsable. La ruta exige `pqr.gestionar`. */
export function useResponsablesPqr({ activo = true }: { activo?: boolean } = {}) {
  return useQuery({
    queryKey: claves.pqr.responsables,
    enabled: activo,
    queryFn: async () => datos(await api.GET("/api/v1/pqr/responsables")),
  });
}

/** Una escritura de PQR cambia sus listas y ficha, las cifras del tablero y las PQR sin cerrar del envío. */
function useInvalidarPqr() {
  const cliente = useQueryClient();
  return () =>
    Promise.all(
      [claves.pqr.todo, claves.operacion.todo, ["envio"]].map((queryKey) => cliente.invalidateQueries({ queryKey })),
    );
}

export function useRegistrarPqr() {
  return useEscritura(
    ({ clave, ...pqr }: Esquemas["PqrIn"] & ConClave) =>
      api.POST("/api/v1/pqr", { params: { header: cabecera(clave) }, body: pqr }),
    useInvalidarPqr(),
  );
}

export function useNotaPqr(id: string) {
  return useEscritura(
    ({ clave, ...nota }: Esquemas["NotaIn"] & ConClave) =>
      api.POST("/api/v1/pqr/{pqr_id}/notas", { params: { path: { pqr_id: id }, header: cabecera(clave) }, body: nota }),
    useInvalidarPqr(),
  );
}

export function useResponderPqr(id: string) {
  return useEscritura(
    ({ clave, ...respuesta }: Esquemas["RespuestaIn"] & ConClave) =>
      api.POST("/api/v1/pqr/{pqr_id}/respuesta", {
        params: { path: { pqr_id: id }, header: cabecera(clave) },
        body: respuesta,
      }),
    useInvalidarPqr(),
  );
}

export function useReabrirPqr(id: string) {
  return useEscritura(
    ({ clave, ...reapertura }: Esquemas["ReaperturaIn"] & ConClave) =>
      api.POST("/api/v1/pqr/{pqr_id}/reapertura", {
        params: { path: { pqr_id: id }, header: cabecera(clave) },
        body: reapertura,
      }),
    useInvalidarPqr(),
  );
}

export function useResponsablePqr(id: string) {
  return useEscritura(
    ({ clave, ...cambio }: Esquemas["ResponsableIn"] & ConClave) =>
      api.POST("/api/v1/pqr/{pqr_id}/responsable", {
        params: { path: { pqr_id: id }, header: cabecera(clave) },
        body: cambio,
      }),
    useInvalidarPqr(),
  );
}

export function useCorregirPqr(id: string) {
  return useEscritura(
    ({ clave, ...correccion }: Esquemas["CorreccionIn"] & ConClave) =>
      api.POST("/api/v1/pqr/{pqr_id}/correccion", {
        params: { path: { pqr_id: id }, header: cabecera(clave) },
        body: correccion,
      }),
    useInvalidarPqr(),
  );
}

/** Además de lo de la PQR, cambia lo mismo que un siniestro declarado desde un lote de devolución. */
export function useSiniestroPqr(id: string) {
  const pqr = useInvalidarPqr();
  const devoluciones = useInvalidarDevoluciones();
  return useEscritura(
    ({ clave, ...siniestro }: Esquemas["SiniestroPqrIn"] & ConClave) =>
      api.POST("/api/v1/pqr/{pqr_id}/siniestro", {
        params: { path: { pqr_id: id }, header: cabecera(clave) },
        body: siniestro,
      }),
    () => Promise.all([pqr(), devoluciones()]),
  );
}

/**
 * Sube la foto o el PDF de una respuesta y devuelve su sha256 y su tipo, que viajan con ella. No lleva clave (la API
 * guarda por contenido) ni invalida: la PQR no cambia hasta responder.
 */
export function useSubirAdjuntoPqr(id: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (archivo: File) =>
      datos(
        await api.POST("/api/v1/pqr/{pqr_id}/adjuntos", {
          params: { path: { pqr_id: id } },
          body: { archivo: "" },
          bodySerializer: () => {
            const formulario = new FormData();
            formulario.append("archivo", archivo);
            return formulario;
          },
        }),
      ),
  });
}

/** URL firmada del adjunto de una respuesta: se pide al hacer clic y no se guarda (`gcTime: 0`, T-4.3-44). */
export function usePqrUrlAdjunto(id: string) {
  return useMutation({
    networkMode: "always",
    gcTime: 0,
    mutationFn: async (movimientoId: string) =>
      datos(
        await api.GET("/api/v1/pqr/{pqr_id}/movimientos/{movimiento_id}/adjunto", {
          params: { path: { pqr_id: id, movimiento_id: movimientoId } },
        }),
      ),
  });
}

// --- Cruce diario (4.4, ADR-038): la API mide cada día y decide su resultado, su efecto y qué se puede hacer ---

/** Sondeo del día mientras la API diga que se está midiendo. */
const SONDEO_CRUCE_MS = 5000;

type FiltrosDiferencias = Omit<Consulta<"/api/v1/cruce/dias/{dia}/diferencias">, "cuenta_id" | "limite">;

export function useAvanceCruce(cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.cruce.avance(cuenta ?? ""),
    enabled: cuenta !== undefined,
    queryFn: async () => datos(await api.GET("/api/v1/cruce/avance", { params: { query: { cuenta_id: cuenta! } } })),
  });
}

export function useDiasCruce(cuenta: string | undefined, posicion: number, resultado?: Esquemas["Resultado"]) {
  return useQuery({
    queryKey: claves.cruce.dias(cuenta ?? "", { posicion, resultado }),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/cruce/dias", {
          params: { query: { cuenta_id: cuenta!, posicion, resultado, limite: LIMITE_PAGINA } },
        }),
      ),
  });
}

/** Detalle del día. Solo mientras `midiendo` se repite; al terminar refresca lo demás, que la medición nueva cambió. */
export function useDiaCruce(cuenta: string | undefined, dia: string | undefined) {
  const cliente = useQueryClient();
  const consulta = useQuery({
    queryKey: claves.cruce.dia(cuenta ?? "", dia ?? ""),
    enabled: cuenta !== undefined && dia !== undefined,
    refetchInterval: (q) => (q.state.data?.midiendo ? SONDEO_CRUCE_MS : false),
    queryFn: async () =>
      datos(await api.GET("/api/v1/cruce/dias/{dia}", { params: { path: { dia: dia! }, query: { cuenta_id: cuenta! } } })),
  });
  const midiendo = consulta.data?.midiendo;
  const antes = useRef(midiendo);
  useEffect(() => {
    if (antes.current && midiendo === false) {
      for (const parte of ["avance", "dias", "diferencias"]) {
        void cliente.invalidateQueries({ queryKey: [...claves.cruce.todo, parte] });
      }
    }
    antes.current = midiendo;
  }, [cliente, midiendo]);
  return consulta;
}

export function useDiferenciasCruce(cuenta: string | undefined, dia: string | undefined, filtros: FiltrosDiferencias = {}) {
  return useQuery({
    queryKey: claves.cruce.diferencias(cuenta ?? "", dia ?? "", filtros),
    enabled: cuenta !== undefined && dia !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/cruce/dias/{dia}/diferencias", {
          params: { path: { dia: dia! }, query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
        }),
      ),
  });
}

/** Catálogo de causas activas: la consola no lo escribe (regla 8). */
export function useCausasCruce() {
  return useQuery({
    queryKey: claves.cruce.causas,
    queryFn: async () => datos(await api.GET("/api/v1/cruce/causas")),
  });
}

// Las escrituras reciben la `clave` que la pantalla fija con `useIntencion` (T-4.4-41). Una causa puede cambiar los días
// siguientes y un 409 dice que lo visto ya no vale: se invalida todo el cruce, también si falla.
function useEscrituraCruce<V, T>(pedir: (valores: V) => Promise<{ data?: T; error?: unknown; response: Response }>) {
  const cliente = useQueryClient();
  return useEscritura(pedir, () => cliente.invalidateQueries({ queryKey: claves.cruce.todo }));
}

export function useAnotarCausa(cuenta: string, dia: string) {
  return useEscrituraCruce(({ clave, ...causas }: Esquemas["CausasIn"] & ConClave) =>
    api.POST("/api/v1/cruce/dias/{dia}/causas", {
      params: { path: { dia }, query: { cuenta_id: cuenta }, header: cabecera(clave) },
      body: causas,
    }),
  );
}

export function useCorregirCausa(cuenta: string) {
  return useEscrituraCruce(
    ({ causaId, clave, ...correccion }: Esquemas["CorreccionCausaIn"] & { causaId: string } & ConClave) =>
      api.POST("/api/v1/cruce/causas/{causa_id}/correccion", {
        params: { path: { causa_id: causaId }, query: { cuenta_id: cuenta }, header: cabecera(clave) },
        body: correccion,
      }),
  );
}

export function useMarcarErrorCorregido(cuenta: string, dia: string) {
  return useEscrituraCruce(({ clave, ...error }: Esquemas["ErrorCorregidoIn"] & ConClave) =>
    api.POST("/api/v1/cruce/dias/{dia}/error-corregido", {
      params: { path: { dia }, query: { cuenta_id: cuenta }, header: cabecera(clave) },
      body: error,
    }),
  );
}

export function useRegistrarInicio(cuenta: string) {
  return useEscrituraCruce(({ clave, ...inicio }: Esquemas["InicioIn"] & ConClave) =>
    api.POST("/api/v1/cruce/inicio", {
      params: { query: { cuenta_id: cuenta }, header: cabecera(clave) },
      body: inicio,
    }),
  );
}

// --- Tarifas de cuenta, asignación y peso (5.1): la API calcula precios, efectos y qué se puede hacer. Las escrituras
// reciben la `clave` que la pantalla fija con `useIntencion` (T-5.1-44); los efectos preguntan y no la llevan ---

export type FiltrosPorResolver = Consulta<"/api/v1/tarifas/por-resolver">;
export type FiltrosEnviosFacturables = Consulta<"/api/v1/facturables/{cuenta_id}/{periodo}/envios">;
/** De quién es la tarifa nueva. La general se pide por su nombre: una cuenta ausente no la crea por error. */
export type DestinoTarifa = { cuentaId: string } | "GENERAL";

type Exige<T extends true> = T;
type Rechaza<V> = V extends Parameters<typeof useCrearTarifaCuenta>[0] ? false : true;
/** Prueba de tipos (T-5.1-44): si el alta llegara a admitir una cuenta ausente, esto no compila. */
export type AltaSinCuentaAusente = [Exige<Rechaza<undefined>>, Exige<Rechaza<{ cuentaId: undefined }>>];

/** Situación, tarifa vigente, historial y fecha mínima de una cuenta. */
export function useTarifasCuenta(cuentaId: string | undefined) {
  return useQuery({
    queryKey: claves.tarifasCuenta.cuenta(cuentaId ?? ""),
    enabled: cuentaId !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/cuentas/{cuenta_id}/tarifas", { params: { path: { cuenta_id: cuentaId! } } })),
  });
}

export function useTarifaGeneral() {
  return useQuery({
    queryKey: claves.tarifasCuenta.general,
    queryFn: async () => datos(await api.GET("/api/v1/tarifas/general")),
  });
}

/** Una tarifa con sus cambios y lo que esta persona puede hacer con ella. */
export function useTarifa(id: string | undefined) {
  return useQuery({
    queryKey: claves.tarifasCuenta.ficha(id ?? ""),
    enabled: id !== undefined,
    queryFn: async () =>
      datos(await api.GET("/api/v1/tarifas/{tarifa_id}", { params: { path: { tarifa_id: id! } } })),
  });
}

/** Destinos que pueden tener excepción. */
export function useDestinosTarifa() {
  return useQuery({
    queryKey: claves.destinosTarifa,
    staleTime: 5 * 60_000,
    queryFn: async () => datos(await api.GET("/api/v1/tarifas/destinos")),
  });
}

export function usePreciosPorResolver(filtros: FiltrosPorResolver = {}) {
  return useQuery({
    queryKey: claves.tarifasCuenta.porResolver(filtros),
    placeholderData: keepPreviousData,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/tarifas/por-resolver", { params: { query: { ...filtros, limite: LIMITE_PAGINA } } }),
      ),
  });
}

/** Las tarifas que se les pueden asignar a los envíos de la cuenta. */
export function useOpcionesAsignacion(cuentaId: string | undefined) {
  return useQuery({
    queryKey: claves.tarifasCuenta.opciones(cuentaId ?? ""),
    enabled: cuentaId !== undefined,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/tarifas/asignacion/opciones", { params: { query: { cuenta_id: cuentaId! } } }),
      ),
  });
}

/** Envíos de la lista del mes con su valor; en una confirmada, lo congelado. */
export function useEnviosFacturables(
  cuentaId: string | undefined,
  periodo: string | undefined,
  filtros: FiltrosEnviosFacturables = {},
) {
  return useQuery({
    queryKey: claves.enviosFacturables(cuentaId ?? "", periodo ?? "", filtros),
    enabled: cuentaId !== undefined && periodo !== undefined,
    placeholderData: keepPreviousData,
    ...SIN_RECARGA_AUTOMATICA,
    queryFn: async () =>
      datos(
        await api.GET("/api/v1/facturables/{cuenta_id}/{periodo}/envios", {
          params: {
            path: { cuenta_id: cuentaId!, periodo: periodo! },
            query: { ...filtros, limite: LIMITE_PAGINA },
          },
        }),
      ),
  });
}

/** Un cambio de tarifa mueve precios: paneles y por resolver, facturables y el detalle de cualquier envío. */
function useEscrituraTarifas<V, T>(pedir: (valores: V) => Promise<{ data?: T; error?: unknown; response: Response }>) {
  const cliente = useQueryClient();
  return useEscritura(pedir, () =>
    Promise.all([
      cliente.invalidateQueries({ queryKey: claves.tarifasCuenta.todo }),
      cliente.invalidateQueries({ queryKey: ["facturables"] }),
      // Solo los detalles (`claves.envio`): el precio no toca custodia, entregas ni evidencias.
      cliente.invalidateQueries({ queryKey: ["envio"], predicate: (q) => q.queryKey.length === 2 }),
    ]),
  );
}

export function useCrearTarifaCuenta(destino: DestinoTarifa) {
  return useEscrituraTarifas(({ clave, ...tarifa }: Esquemas["TarifaCuentaIn"] & ConClave) =>
    destino === "GENERAL"
      ? api.POST("/api/v1/tarifas/general", { params: { header: cabecera(clave) }, body: tarifa })
      : api.POST("/api/v1/cuentas/{cuenta_id}/tarifas", {
          params: { path: { cuenta_id: destino.cuentaId }, header: cabecera(clave) },
          body: tarifa,
        }),
  );
}

/** Solo una programada; `revision_vista` es la `revision_actual` que se cargó en el formulario. */
export function useEditarTarifaCuenta(id: string) {
  return useEscrituraTarifas(({ clave, ...tarifa }: Esquemas["TarifaEdicionIn"] & ConClave) =>
    api.PATCH("/api/v1/tarifas/{tarifa_id}", {
      params: { path: { tarifa_id: id }, header: cabecera(clave) },
      body: tarifa,
    }),
  );
}

export function useEfectoCorreccion(id: string) {
  return useMutation({
    networkMode: "always",
    mutationFn: async (valores: Esquemas["EfectoCorreccionIn"]) =>
      datos(
        await api.POST("/api/v1/tarifas/{tarifa_id}/correccion/efecto", {
          params: { path: { tarifa_id: id } },
          body: valores,
        }),
      ),
  });
}

export function useCorregirTarifaCuenta(id: string) {
  return useEscrituraTarifas(({ clave, ...correccion }: Esquemas["CorreccionTarifaIn"] & ConClave) =>
    api.POST("/api/v1/tarifas/{tarifa_id}/correccion", {
      params: { path: { tarifa_id: id }, header: cabecera(clave) },
      body: correccion,
    }),
  );
}

export function useEfectoAsignacion() {
  return useMutation({
    networkMode: "always",
    mutationFn: async (valores: Esquemas["EfectoAsignacionIn"]) =>
      datos(await api.POST("/api/v1/tarifas/asignacion/efecto", { body: valores })),
  });
}

export function useAsignarTarifa() {
  return useEscrituraTarifas(({ clave, ...asignacion }: Esquemas["AsignacionTarifaIn"] & ConClave) =>
    api.POST("/api/v1/tarifas/asignacion", { params: { header: cabecera(clave) }, body: asignacion }),
  );
}

/** El peso es del envío completo; refresca ese envío, por resolver y facturables. */
export function useCorregirPeso() {
  const cliente = useQueryClient();
  return useEscritura(
    ({ clave, ...peso }: Esquemas["PesoIn"] & ConClave) =>
      api.POST("/api/v1/bodega/pesos", { params: { header: cabecera(clave) }, body: peso }),
    (_respuesta, _error, { envio_id }) =>
      Promise.all([
        cliente.invalidateQueries({ queryKey: claves.envio(envio_id), exact: true }),
        cliente.invalidateQueries({ queryKey: claves.tarifasCuenta.porResolverTodo }),
        cliente.invalidateQueries({ queryKey: ["facturables"] }),
      ]),
  );
}
