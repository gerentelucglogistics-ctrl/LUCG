import { Aviso, Boton, Esqueleto, Tarjeta, useEstadoDemo } from "@lucg/ui";
import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { datosDispositivo, obtenerDispositivoId } from "../cola/dispositivo";
import { Marco } from "./Marco";

type Datos = Awaited<ReturnType<typeof datosDispositivo>>;
const CLAVE = "lucg.dispositivo_id";

function Fila({ etiqueta, valor }: { etiqueta: string; valor: string }) {
  return (
    <div className="flex flex-col">
      <dt className="text-base font-bold text-ink">{etiqueta}</dt>
      <dd className="text-base text-ink">{valor}</dd>
    </div>
  );
}

export default function Dispositivo() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const [datos, setDatos] = useState<Datos | null>(null);
  const [fallo, setFallo] = useState(false);
  const [id, setId] = useState<string | null>(() => localStorage.getItem(CLAVE));
  const [registrado, setRegistrado] = useState(false);

  const cargar = useCallback(() => datosDispositivo().then(setDatos, () => setFallo(true)), []);
  useEffect(() => {
    void cargar();
  }, [cargar]);
  function leer() {
    setFallo(false);
    setDatos(null);
    void cargar();
  }

  function registrar() {
    setId(obtenerDispositivoId());
    setRegistrado(true);
  }

  const cargando = demo === "cargando" || (!datos && !fallo);
  const error = demo === "error" || fallo;

  return (
    <Marco
      titulo="Tu teléfono"
      atras="/prototipo/ruta"
      accion={
        registrado ? (
          <Boton tamano="pwa-principal" onClick={() => navegar("/prototipo/ruta")}>
            Ir a mi ruta de hoy
          </Boton>
        ) : (
          <Boton tamano="pwa-principal" onClick={registrar} disabled={cargando || error}>
            Registrar este teléfono
          </Boton>
        )
      }
    >
      {error ? (
        <Aviso
          tipo="error"
          accion={
            <Boton variante="secundario" tamano="pwa" onClick={leer}>
              Reintentar
            </Boton>
          }
        >
          No pudimos leer los datos del teléfono. Toca «Reintentar».
        </Aviso>
      ) : cargando ? (
        <div role="status" className="flex flex-col gap-3">
          <span className="sr-only">Cargando…</span>
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-12 w-full" />
          <Esqueleto className="h-12 w-full" />
        </div>
      ) : (
        <Tarjeta>
          <dl className="flex flex-col gap-3">
            <Fila etiqueta="Modelo" valor={datos?.modelo ?? "No disponible"} />
            <Fila etiqueta="Sistema" valor={datos?.sistema ?? "No disponible"} />
            <Fila etiqueta="Navegador" valor={datos?.navegador ?? "No disponible"} />
            <div className="flex flex-col">
              <dt className="text-base font-bold text-ink">Identificador del teléfono</dt>
              <dd className="break-all text-sm text-ink">{id ?? "Sin registrar"}</dd>
            </div>
          </dl>
        </Tarjeta>
      )}
      {registrado ? <Aviso tipo="ok">Teléfono registrado.</Aviso> : null}
    </Marco>
  );
}
