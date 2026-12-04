import { Aviso, Boton, Dialogo, EstadoLista, InsigniaEstado, Tarjeta, useEstadoDemo, type GrupoPanel } from "@lucg/ui";
import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { liveQuery } from "dexie";
import { useContadoresCola, useEnLinea } from "../cola/contadores";
import { db, type RutaLocal } from "../db";
import { descargarRuta, leerRutaLocal, type RutaOut } from "../cola/ruta";
import { supabase } from "../lib";
import { horaBogota } from "./formato";
import { Marco } from "./Marco";

const TEXTO_ERROR = "No pudimos descargar tu ruta. Revisa la señal y toca «Reintentar».";

export default function RutaDelDia() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const enLinea = useEnLinea();
  const { porSincronizar } = useContadoresCola();
  const [local, setLocal] = useState<RutaLocal | undefined>();
  const [leida, setLeida] = useState(false);
  const [descargando, setDescargando] = useState(false);
  const [fallo, setFallo] = useState(false);
  const [sinSesion, setSinSesion] = useState(false);
  const [porRecibir, setPorRecibir] = useState(0);
  const [confirmarSalida, setConfirmarSalida] = useState(false);

  const descargar = useCallback(async () => {
    const { data } = await supabase.auth.getSession();
    setSinSesion(!data.session);
    if (!data.session || !navigator.onLine) return;
    setDescargando(true);
    try {
      setLocal(await descargarRuta());
    } catch {
      setFallo(true);
    } finally {
      setDescargando(false);
    }
  }, []);

  useEffect(() => {
    let activo = true;
    leerRutaLocal()
      .then((r) => activo && setLocal(r))
      .catch(() => activo && setFallo(true))
      .finally(() => activo && setLeida(true));
    // eslint-disable-next-line react-hooks/set-state-in-effect -- los setState de `descargar` ocurren después de await (sincronización con la red)
    void descargar();
    const sub = liveQuery(() => db.bultos.where("estado_local").notEqual("recibido").count()).subscribe({ next: setPorRecibir, error: () => {} });
    return () => {
      activo = false;
      sub.unsubscribe();
    };
  }, [descargar]);

  function actualizar() {
    setFallo(false);
    void descargar();
  }

  async function salir() {
    // La cola nunca se borra al salir (Pitfall 12): solo se cierra la sesión.
    await supabase.auth.signOut();
    navegar("/prototipo/ingreso");
  }

  const ruta = local?.datos as RutaOut | undefined;
  const paradas = ruta?.paradas ?? [];
  const bultos = paradas.reduce((n, p) => n + p.bultos.length, 0);
  const entregadas = paradas.filter((p) => p.grupo === "entregados").length;

  const estado: "cargando" | "vacio" | "error" | "normal" =
    demo === "cargando" ? "cargando" : demo === "vacio" ? "vacio" : demo === "error" ? "error"
    : !leida || (descargando && !ruta) ? "cargando"
    : fallo && !ruta ? "error"
    : paradas.length === 0 ? "vacio"
    : "normal";

  const reintentar = <Boton variante="secundario" tamano="pwa" onClick={actualizar}>Reintentar</Boton>;
  const intentarSalir = () => (porSincronizar > 0 ? setConfirmarSalida(true) : void salir());

  return (
    <Marco
      titulo="Mi ruta de hoy"
      accion={
        estado === "normal" && porRecibir > 0 ? (
          <Boton tamano="pwa-principal" onClick={() => navegar("/prototipo/recepcion")}>
            Recibir bultos
          </Boton>
        ) : undefined
      }
      secundaria={
        estado === "normal" ? (
          <Boton variante="fantasma" tamano="pwa" onClick={intentarSalir}>
            Salir
          </Boton>
        ) : undefined
      }
    >
      {sinSesion && estado !== "cargando" ? (
        <Aviso tipo="info" accion={<Link to="/prototipo/ingreso" className="font-bold text-navy-900 underline">Iniciar sesión</Link>}>
          Inicia sesión para descargar tu ruta.
        </Aviso>
      ) : null}
      {fallo && ruta && estado === "normal" ? <Aviso tipo="error" accion={reintentar}>{TEXTO_ERROR}</Aviso> : null}

      {estado === "cargando" ? <EstadoLista estado="cargando" forma="tarjetas" /> : null}
      {estado === "error" ? <EstadoLista estado="error" mensaje={TEXTO_ERROR} alReintentar={actualizar} /> : null}
      {estado === "vacio" ? (
        <EstadoLista
          estado="vacio"
          titulo="No tienes envíos asignados hoy"
          instruccion="Cuando el coordinador te asigne envíos, aparecerán aquí. Toca «Actualizar ruta» para revisar de nuevo."
          accion={
            <Boton tamano="pwa" disabled={!enLinea && demo !== "vacio"} onClick={actualizar}>
              Actualizar ruta
            </Boton>
          }
        />
      ) : null}

      {estado === "normal" ? (
        <>
          <div className="flex flex-col gap-1 text-base text-ink">
            <p className="font-bold">
              {paradas.length} paradas · {bultos} bultos · {entregadas} entregadas
            </p>
            {local?.descargada_en ? <p>Ruta descargada a las {horaBogota(local.descargada_en)}</p> : null}
          </div>
          <ul className="flex flex-col gap-3">
            {paradas.map((p) => (
              <li key={p.id}>
                <Link to={`/prototipo/parada/${p.id}`} className="block rounded-tarjeta focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-foco">
                  <Tarjeta className="flex min-h-[72px] flex-col gap-1 !p-4">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-base font-bold text-ink">
                        {p.orden}. {p.destinatario}
                      </p>
                      <InsigniaEstado nombre={p.estado_nombre} grupo={p.grupo as GrupoPanel} />
                    </div>
                    <p className="text-base text-ink">
                      {p.direccion}, {p.municipio}
                    </p>
                    <p className="text-base text-ink">{p.bultos.length} bultos</p>
                  </Tarjeta>
                </Link>
              </li>
            ))}
          </ul>
        </>
      ) : null}

      <nav aria-label="Más opciones" className="flex flex-col items-start gap-1">
        {estado === "normal" ? (
          <Boton variante="fantasma" tamano="pwa" onClick={() => navegar("/prototipo/cierre")}>
            Cerrar ruta
          </Boton>
        ) : null}
        <Boton variante="fantasma" tamano="pwa" onClick={() => navegar("/prototipo/cola")}>
          Sincronización
        </Boton>
        <Boton variante="fantasma" tamano="pwa" onClick={() => navegar("/prototipo/prueba")}>
          Prueba de campo
        </Boton>
      </nav>

      <Dialogo
        abierto={confirmarSalida}
        alCambiarAbierto={setConfirmarSalida}
        titulo={`Tienes ${porSincronizar} registros sin enviar`}
        descripcion="Se quedan guardados en este teléfono y se enviarán cuando vuelvas a entrar."
        apilado
        pie={
          <>
            <Boton variante="secundario" tamano="pwa" onClick={() => setConfirmarSalida(false)}>
              Seguir en la app
            </Boton>
            <Boton tamano="pwa" onClick={() => void salir()}>
              Salir de todos modos
            </Boton>
          </>
        }
      />
    </Marco>
  );
}
