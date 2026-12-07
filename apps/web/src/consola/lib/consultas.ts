import { keepPreviousData, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../../lib";
import { claveImportacion } from "./clave";
import { errorDe } from "./errores";

// Claves de TanStack Query en un solo sitio: las mutaciones invalidan por aquí.
export const claves = {
  yo: ["yo"] as const,
  cuentas: ["cuentas", "IMILE"] as const,
  resumen: (cuenta: string) => ["resumen", cuenta] as const,
  resolver: (ref: string, cuenta: string) => ["resolver", cuenta, ref] as const,
  envio: (id: string) => ["envio", id] as const,
  pendientes: (cuenta: string, filtros: object) => ["pendientes", cuenta, filtros] as const,
  vencimientos: (cuenta: string, tipo: string, posicion: number) => ["vencimientos", cuenta, tipo, posicion] as const,
  municipios: ["municipios"] as const,
  importaciones: ["importaciones"] as const,
  importacionesPagina: (cuenta: string, filtros: object) => ["importaciones", cuenta, filtros] as const,
  importacion: (id: string, resultado: string) => ["importacion", id, resultado] as const,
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
};

/** Filas por página de las tablas del tablero. */
export const LIMITE_PAGINA = 50;
export type RangoPendiente = "0" | "1" | "2" | "3-5" | "6+";
export type TipoVencimiento = "VENCIDO" | "TARDE";

/** Cuentas del conector IMILE; sin el throw `isError` nunca se activaría (openapi-fetch no lanza en 4xx/5xx). */
export function useCuentas() {
  return useQuery({
    queryKey: claves.cuentas,
    queryFn: async () => {
      const r = await api.GET("/api/v1/cuentas", { params: { query: { conector: "IMILE" } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Resumen de seguimiento de una cuenta (indicadores, multa y aviso de datos). */
export function useResumen(cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resumen(cuenta ?? ""),
    enabled: cuenta !== undefined,
    queryFn: async () => {
      const r = await api.GET("/api/v1/seguimiento/resumen", { params: { query: { cuenta_id: cuenta! } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Perfil de la persona con sesión (usuario y contexto que aplica la API). */
export function useYo(habilitada: boolean) {
  return useQuery({
    queryKey: claves.yo,
    enabled: habilitada,
    queryFn: async () => {
      const r = await api.GET("/api/v1/yo");
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Versión de la API (diagnóstico). */
export function useSalud() {
  return useQuery({ queryKey: ["health"], queryFn: async () => (await api.GET("/api/v1/health")).data });
}

/** Resuelve cualquier referencia (guía LUCG, bulto o externa); la API recorta, mide y filtra por cuenta (T-01.5-22/23). */
export function useResolver(ref: string, cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resolver(ref, cuenta ?? ""),
    enabled: ref !== "" && cuenta !== undefined,
    queryFn: async () => {
      const r = await api.GET("/api/v1/envios/resolver", { params: { query: { ref, cuenta_id: cuenta } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Envío con su proyección, bultos, referencias y eventos en el orden de la API. */
export function useEnvio(id: string) {
  return useQuery({
    queryKey: claves.envio(id),
    queryFn: async () => {
      const r = await api.GET("/api/v1/envios/{envio_id}", { params: { path: { envio_id: id } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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
    queryFn: async () => {
      const r = await api.GET("/api/v1/seguimiento/pendientes", {
        params: { query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Página de vencidos o entregados tarde con retraso y multa calculados por la API. */
export function useVencimientos(cuenta: string | undefined, tipo: TipoVencimiento, posicion: number) {
  return useQuery({
    queryKey: claves.vencimientos(cuenta ?? "", tipo, posicion),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const r = await api.GET("/api/v1/seguimiento/vencimientos", {
        params: { query: { cuenta_id: cuenta!, tipo, posicion, limite: LIMITE_PAGINA } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Catálogo de municipios: el código es estable, el nombre se muestra. */
export function useMunicipios() {
  return useQuery({
    queryKey: claves.municipios,
    staleTime: 5 * 60_000,
    queryFn: async () => {
      const r = await api.GET("/api/v1/catalogos/municipios");
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Descarga de los vencimientos filtrados en .xlsx (la API responde 422 sobre 50 000 filas). */
export function pedirVencimientosXlsx(cuenta: string, tipo: TipoVencimiento | undefined) {
  return api.GET("/api/v1/seguimiento/vencimientos.xlsx", {
    params: { query: { cuenta_id: cuenta, tipo } },
    parseAs: "blob",
  });
}

export type EstadoImportacion = "PENDIENTE" | "PROCESANDO" | "COMPLETADA" | "COMPLETADA_CON_ERRORES" | "FALLIDA";
export type TipoArchivo = "LLEGADA" | "ENTREGAS";
export type ResultadoFila = "creada" | "aplicada" | "repetida" | "conflicto" | "error";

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
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ archivo, cuentaId }: { archivo: File; cuentaId: string }) => {
      const r = await api.POST("/api/v1/importaciones/imile", {
        // El tipo generado dice `archivo: string`; el serializador manda el File real y deja el boundary al navegador.
        body: { archivo: "", cuenta_id: cuentaId },
        bodySerializer: () => {
          const datos = new FormData();
          datos.append("archivo", archivo);
          datos.append("cuenta_id", cuentaId);
          return datos;
        },
        headers: { "Idempotency-Key": await claveImportacion(archivo, cuentaId) },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: () =>
      Promise.all([
        cliente.invalidateQueries({ queryKey: claves.importaciones }),
        cliente.invalidateQueries({ queryKey: ["resumen"] }),
      ]),
  });
}

/** Reporte de una importación, página a página por `siguiente_fila`; se sondea cada 2 s mientras esté en curso. */
export function useImportacion(id: string | undefined, resultado: ResultadoFila | undefined) {
  async function pedirPagina(desdeFila: number) {
    const r = await api.GET("/api/v1/importaciones/{importacion_id}", {
      params: { path: { importacion_id: id! }, query: { resultado, desde_fila: desdeFila, limite: LIMITE_FILAS } },
    });
    if (!r.data) throw errorDe(r.response, r.error);
    return r.data;
  }
  return useInfiniteQuery({
    queryKey: claves.importacion(id ?? "", resultado ?? "todas"),
    enabled: id !== undefined,
    // La fila 1 del Excel es el encabezado: la API acepta desde_fila >= 2 (con 0 responde 422).
    initialPageParam: PRIMERA_FILA,
    queryFn: ({ pageParam }) => pedirPagina(pageParam),
    getNextPageParam: (ultima) => ultima.siguiente_fila ?? undefined,
    refetchInterval: (q) => (estaEnCurso(q.state.data?.pages[0]?.estado) ? 2000 : false),
  });
}

/** Primera fila de datos del Excel (la 1 es el encabezado); el mínimo que acepta la API. */
const PRIMERA_FILA = 2;

/** Filas del reporte por página. */
export const LIMITE_FILAS = 100;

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
    queryFn: async () => {
      const r = await api.GET("/api/v1/importaciones", {
        params: { query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

export type ControlCalidad =
  | "WEB_SIN_APP"
  | "SIN_COORDENADAS"
  | "MISMO_PUNTO"
  | "RAFAGA"
  | "RECEPTOR_OTROS_SIN_NOMBRE"
  | "FUERA_HORARIO"
  | "OFFLINE_TARDIO"
  | "MUNICIPIO_DISTINTO";

/** Hallazgos de calidad de la cuenta (solo lectura, D-02); los filtros los aplica la API. */
export function useHallazgos(
  cuenta: string | undefined,
  filtros: { control?: ControlCalidad; dia?: string; da?: string; posicion: number },
) {
  return useQuery({
    queryKey: claves.hallazgos(cuenta ?? "", filtros),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const r = await api.GET("/api/v1/calidad/hallazgos", {
        params: { query: { cuenta_id: cuenta!, ...filtros, limite: LIMITE_PAGINA } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

export type EstadoEquivalencia = "PENDIENTE" | "CONFIRMADA" | "NO_LIQUIDABLE";

/** Página de DA por estado, con conteos de las tres pestañas y sugerencia (solo ayuda visible, D-13 de 1.4). */
export function useEquivalencias(cuenta: string | undefined, estado: EstadoEquivalencia, posicion: number) {
  return useQuery({
    queryKey: claves.equivalenciasPagina(cuenta ?? "", estado, posicion),
    enabled: cuenta !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const r = await api.GET("/api/v1/equivalencias", {
        params: { query: { cuenta_id: cuenta!, estado, posicion, limite: LIMITE_PAGINA } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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
 * enviarse después por sorpresa; las pantallas ya deshabilitan los botones sin conexión.
 */
export function useConfirmarEquivalencia() {
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ id, repartidorId }: { id: string; repartidorId: string }) => {
      const r = await api.POST("/api/v1/equivalencias/{equivalencia_id}/confirmar", {
        params: { path: { equivalencia_id: id } },
        body: { repartidor_id: repartidorId },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

export function useNoLiquidable() {
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ id, motivo }: { id: string; motivo: string }) => {
      const r = await api.POST("/api/v1/equivalencias/{equivalencia_id}/no-liquidable", {
        params: { path: { equivalencia_id: id } },
        body: { motivo },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

/** `repartidorId: null` deja la equivalencia confirmada sin repartidor. */
export function useReasignar() {
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ id, repartidorId, motivo }: { id: string; repartidorId: string | null; motivo: string }) => {
      const r = await api.POST("/api/v1/equivalencias/{equivalencia_id}/reasignar", {
        params: { path: { equivalencia_id: id } },
        body: { repartidor_id: repartidorId, motivo },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

/** Lista completa de repartidores (la API no pagina). */
export function useRepartidores() {
  return useQuery({
    queryKey: claves.repartidores,
    queryFn: async () => {
      const r = await api.GET("/api/v1/repartidores");
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

export type TipoDocumento = "CC" | "CE" | "PPT" | "PEP" | "PA" | "NIT";
type RepartidorEntrada = {
  nombre: string;
  tipo_documento?: TipoDocumento | null;
  numero_documento?: string | null;
  activo: boolean;
};
type RepartidorCambios = Partial<Omit<RepartidorEntrada, "activo">> & { activo?: boolean };

export function useCrearRepartidor() {
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async (datos: RepartidorEntrada) => {
      const r = await api.POST("/api/v1/repartidores", { body: datos });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

export function useEditarRepartidor() {
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({ id, cambios }: { id: string; cambios: RepartidorCambios }) => {
      const r = await api.PATCH("/api/v1/repartidores/{repartidor_id}", {
        params: { path: { repartidor_id: id } },
        body: cambios,
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

export function useTarifas(repartidor: string | undefined) {
  return useQuery({
    queryKey: claves.tarifas(repartidor ?? ""),
    enabled: repartidor !== undefined,
    queryFn: async () => {
      const r = await api.GET("/api/v1/repartidores/{repartidor_id}/tarifas", {
        params: { path: { repartidor_id: repartidor! } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async (datos: TarifaNueva) => {
      const r = await api.POST("/api/v1/repartidores/{repartidor_id}/tarifas", {
        params: { path: { repartidor_id: repartidor } },
        body: { ...datos, corregir: datos.motivo !== undefined },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

/** Corregir exige motivo y manda `corregir: true`; si afecta cargos ya generados, la API decide y responde. */
export function useCorregirTarifa(repartidor: string) {
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async ({
      id,
      valor,
      vigenteHasta,
      motivo,
    }: {
      id: string;
      valor?: string;
      vigenteHasta?: string | null;
      motivo: string;
    }) => {
      const r = await api.PATCH("/api/v1/repartidores/{repartidor_id}/tarifas/{tarifa_id}", {
        params: { path: { repartidor_id: repartidor, tarifa_id: id } },
        body: { valor, vigente_hasta: vigenteHasta, corregir: true, motivo },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

/** Periodos de liquidación (globales) con su estado y, si están cerrados, quién y cuándo. */
export function usePeriodos() {
  return useQuery({
    queryKey: claves.periodos,
    queryFn: async () => {
      const r = await api.GET("/api/v1/liquidacion/periodos");
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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

/** Verificación previa del cierre: la misma función que decide el 409 del POST (plan 05). */
export function useVerificacionCierre(periodo: string) {
  return useQuery({
    queryKey: claves.verificacionCierre(periodo),
    queryFn: async () => {
      const r = await api.GET("/api/v1/cierres/imile/{periodo}/verificacion", { params: { path: { periodo } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
  });
}

/** Reporte IMILE del periodo: borrador calculado o congelado, según el estado que da la API. */
export function useReporteCierre(periodo: string, cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.reporteCierre(periodo, cuenta ?? ""),
    enabled: cuenta !== undefined,
    queryFn: async () => {
      const r = await api.GET("/api/v1/cierres/imile/{periodo}", {
        params: { path: { periodo }, query: { cuenta_id: cuenta! } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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
  const invalidar = useInvalidarLiquidacion();
  return useMutation({
    networkMode: "always",
    mutationFn: async (periodo: string) => {
      const r = await api.POST("/api/v1/cierres/imile/{periodo}/cerrar", { params: { path: { periodo } } });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
    onSettled: invalidar,
  });
}

/** Resumen por repartidor del periodo; se refresca cada 5 s mientras la API diga que faltan cargos por generar. */
export function useResumenLiquidacion(periodo: string | undefined, cuenta: string | undefined) {
  return useQuery({
    queryKey: claves.resumenLiquidacion(periodo ?? "", cuenta ?? ""),
    enabled: periodo !== undefined,
    refetchInterval: (q) => (q.state.data?.por_repartidor.some((r) => r.entregas_por_generar > 0) ? 5000 : false),
    queryFn: async () => {
      const r = await api.GET("/api/v1/liquidacion/periodos/{periodo}/resumen", {
        params: { path: { periodo: periodo! }, query: { cuenta_id: cuenta } },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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
    enabled: periodo !== undefined && repartidor !== undefined,
    placeholderData: keepPreviousData,
    queryFn: async () => {
      const r = await api.GET("/api/v1/liquidacion/periodos/{periodo}/cargos", {
        params: {
          path: { periodo: periodo! },
          query: { repartidor_id: repartidor, cuenta_id: cuenta, posicion, limite: LIMITE_PAGINA },
        },
      });
      if (!r.data) throw errorDe(r.response, r.error);
      return r.data;
    },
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
