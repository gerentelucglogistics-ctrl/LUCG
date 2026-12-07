import { Aviso, Boton, DialogoConfirmacion } from "@lucg/ui";
import * as Sentry from "@sentry/react";
import { useState } from "react";
import { api } from "../../lib";
import { useSalud, useYo } from "../lib/consultas";
import { useSalir } from "../lib/useSalir";

type ErrorDePrueba = "api" | "consola";

/** Diagnóstico de la fase 0.1 (D-04): versión de la API, perfil de /yo y errores de prueba a Sentry. */
export default function Diagnostico() {
  const salud = useSalud();
  const yo = useYo();
  const salir = useSalir();
  const [estado, setEstado] = useState<string | null>(null);
  const [confirmar, setConfirmar] = useState<ErrorDePrueba | null>(null);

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
    <section className="flex max-w-2xl flex-col gap-4">
      <h1 className="text-2xl font-bold text-navy-900">Diagnóstico</h1>
      <p data-testid="api-version" className="text-sm text-muted">
        API: {salud.data ? `${salud.data.status} · ${salud.data.version}` : "…"}
      </p>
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
        <Boton variante="secundario" onClick={() => void salir()}>
          Salir
        </Boton>
      </div>
      {estado && (
        <p role="status" className="text-sm text-estado-info">
          {estado}
        </p>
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
    </section>
  );
}
