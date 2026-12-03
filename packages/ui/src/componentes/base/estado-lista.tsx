import { Inbox, WifiOff } from "lucide-react";
import type { ReactNode } from "react";
import { Aviso } from "./aviso";
import { Boton } from "./boton";
import { Esqueleto } from "./esqueleto";
import { Tarjeta } from "./tarjeta";

export type PropsEstadoLista = {
  estado: "cargando" | "vacio" | "error" | "sin-conexion";
  titulo?: string;
  instruccion?: string;
  mensaje?: string;
  accion?: ReactNode;
  alReintentar?: () => void;
  forma?: "tabla" | "tarjetas";
};

const TRES = [0, 1, 2];

export function EstadoLista({ estado, titulo, instruccion, mensaje, accion, alReintentar, forma = "tabla" }: PropsEstadoLista) {
  if (estado === "cargando") {
    return (
      <div role="status" className="flex flex-col gap-3">
        <span className="sr-only">Cargando…</span>
        {TRES.map((i) =>
          forma === "tarjetas" ? (
            <Tarjeta key={i} className="flex flex-col gap-2">
              <Esqueleto className="h-5 w-1/3" />
              <Esqueleto className="h-4 w-2/3" />
            </Tarjeta>
          ) : (
            <Esqueleto key={i} className="h-tactil w-full" />
          ),
        )}
      </div>
    );
  }
  if (estado === "error") {
    return (
      <Aviso
        tipo="error"
        accion={
          alReintentar ? (
            <Boton variante="secundario" onClick={alReintentar}>
              Reintentar
            </Boton>
          ) : undefined
        }
      >
        {mensaje}
      </Aviso>
    );
  }
  const Icono = estado === "sin-conexion" ? WifiOff : Inbox;
  return (
    <div role="status" className="flex flex-col items-center gap-2 px-4 py-10 text-center">
      <Icono className="size-8 text-muted" aria-hidden="true" />
      {estado === "vacio" ? (
        <>
          {titulo ? <p className="font-display text-xl font-bold text-navy-900">{titulo}</p> : null}
          {instruccion ? <p className="text-base text-muted">{instruccion}</p> : null}
        </>
      ) : (
        <p className="text-base text-ink">{mensaje}</p>
      )}
      {accion}
    </div>
  );
}
