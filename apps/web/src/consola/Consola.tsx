import { Aviso, Boton, DialogoConfirmacion } from "@lucg/ui";
import * as Sentry from "@sentry/react";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, supabase } from "../lib";

type ErrorDePrueba = "api" | "consola";

export default function Consola() {
  const salud = useQuery({ queryKey: ["health"], queryFn: async () => (await api.GET("/api/v1/health")).data });
  const [conSesion, setConSesion] = useState<boolean | null>(null);
  const [estado, setEstado] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState<ErrorDePrueba | null>(null);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => setConSesion(!!data.session));
    const { data } = supabase.auth.onAuthStateChange((_evento, sesion) => setConSesion(!!sesion));
    return () => data.subscription.unsubscribe();
  }, []);

  const yo = useQuery({
    queryKey: ["yo"],
    enabled: conSesion === true,
    queryFn: async () => {
      const r = await api.GET("/api/v1/yo");
      if (!r.data) throw new Error("No se pudo cargar tu perfil");
      return r.data;
    },
  });

  async function errorApi() {
    try {
      const r = await api.POST("/api/v1/diagnostico/error");
      const codigo = r.response.status;
      setEstado(codigo === 401 || codigo === 403 ? "Sin permiso" : "Error de prueba enviado a la API");
    } catch {
      // Un 500 no manejado sale sin cabeceras CORS: el navegador rechaza la promesa; el error sí llegó a la API.
      setEstado("Error de prueba enviado a la API");
    }
  }

  function errorConsola() {
    Sentry.captureException(new Error("Error de prueba Sentry (consola)"));
    setEstado("Error de prueba enviado desde la consola");
  }

  function alConfirmar() {
    if (confirmar === "api") void errorApi();
    else if (confirmar === "consola") errorConsola();
  }

  return (
    <main className="mx-auto max-w-2xl p-6">
      <h1 className="mb-2 text-2xl font-bold text-navy-900">Consola administrativa</h1>
      <p data-testid="api-version" className="mb-6 text-sm text-muted">
        API: {salud.data ? `${salud.data.status} · ${salud.data.version}` : "…"}
      </p>

      {conSesion === false && (
        <Boton asChild variante="fantasma">
          <Link to="/login">Iniciar sesión</Link>
        </Boton>
      )}

      {conSesion && (
        <section className="flex flex-col gap-4">
          {yo.isPending && <p>Cargando…</p>}
          {yo.isError && (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" onClick={() => yo.refetch()}>
                  Reintentar
                </Boton>
              }
            >
              No pudimos cargar tu perfil.
            </Aviso>
          )}
          {yo.data && (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
              <dt className="text-muted">Usuario</dt>
              <dd data-testid="yo-usuario">{yo.data.usuario}</dd>
              <dt className="text-muted">Rol de base</dt>
              <dd data-testid="yo-rol-db">{yo.data.rol_db}</dd>
              <dt className="text-muted">Tipo de organización</dt>
              <dd data-testid="yo-org-tipo">{yo.data.org_tipo}</dd>
            </dl>
          )}
          <div className="flex flex-wrap gap-3">
            <Boton variante="secundario" onClick={() => setConfirmar("api")}>
              Enviar error de prueba (API)
            </Boton>
            <Boton variante="secundario" onClick={() => setConfirmar("consola")}>
              Enviar error de prueba (consola)
            </Boton>
            <Boton variante="secundario" onClick={() => supabase.auth.signOut()}>
              Salir
            </Boton>
          </div>
          {estado && (
            <p role="status" className="text-sm text-estado-info">
              {estado}
            </p>
          )}
        </section>
      )}

      <DialogoConfirmacion
        abierto={confirmar !== null}
        alCambiarAbierto={(abierto) => {
          if (!abierto) setConfirmar(null);
        }}
        titulo="Enviar error de prueba"
        cuerpo={
          confirmar === "api"
            ? "Se enviará un error de prueba desde la API a Sentry. ¿Continuar?"
            : "Se enviará un error de prueba de la consola a Sentry. ¿Continuar?"
        }
        textoVolver="Cancelar"
        textoConfirmar="Enviar error"
        variante="principal"
        alConfirmar={alConfirmar}
      />
    </main>
  );
}
