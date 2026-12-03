import { CircleAlert, CloudCheck, CloudUpload } from "lucide-react";

export interface PropsContadorPendientes {
  porSincronizar: number;
  rechazados: number;
  alActivar: () => void;
}

/** Contador de la cabecera de la PWA: cuántos registros faltan por subir y cuántos fueron rechazados. */
export function ContadorPendientes({ porSincronizar, rechazados, alActivar }: PropsContadorPendientes) {
  const todoListo = porSincronizar === 0 && rechazados === 0;
  const Icono = todoListo ? CloudCheck : CloudUpload;
  return (
    <button
      type="button"
      data-testid="contador-pendientes"
      onClick={alActivar}
      className="inline-flex min-h-tactil-pwa items-center gap-2 rounded-control px-3 text-base font-medium text-ink"
    >
      <Icono className="size-5 shrink-0" aria-hidden="true" />
      {todoListo ? (
        <span>Todo sincronizado</span>
      ) : (
        <>
          <span>{porSincronizar} por sincronizar</span>
          {rechazados > 0 ? (
            <span className="inline-flex items-center gap-1">
              <span aria-hidden="true">·</span>
              <CircleAlert className="size-5 shrink-0 text-estado-error" aria-hidden="true" />
              <span>{rechazados} rechazados</span>
            </span>
          ) : null}
        </>
      )}
    </button>
  );
}
