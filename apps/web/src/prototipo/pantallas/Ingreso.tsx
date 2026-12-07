import { Aviso, AvisoSinConexion, Boton, Campo, Tarjeta, useEstadoDemo } from "@lucg/ui";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import logo from "../../../../../brand/LUCG_Logistics_logo_transparente.svg?url";

// Ingreso del prototipo: no autentica ni llama a la API (D-05, T-00.3-53). ?demo= cambia solo lo que se ve.
export function Ingreso() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const cargando = demo === "cargando";
  const sinConexion = demo === "sin-conexion";

  function entrar(e: FormEvent) {
    e.preventDefault();
    navegar("/prototipo/consola/recepcion");
  }

  return (
    <main className="flex min-h-[calc(100vh-2rem)] items-center justify-center bg-paper p-4">
      <Tarjeta className="flex w-full max-w-[400px] flex-col gap-4">
        <img src={logo} alt="LUCG LOGISTICS" className="h-12 w-auto self-start" />
        <h1 className="text-2xl font-bold text-navy-900">Iniciar sesión</h1>
        {sinConexion ? (
          <AvisoSinConexion>
            Sin conexión. Los datos pueden estar desactualizados. Reintentaremos al volver la conexión.
          </AvisoSinConexion>
        ) : null}
        <form onSubmit={entrar} className="flex flex-col gap-4">
          <Campo etiqueta="Correo" type="email" autoComplete="username" />
          <Campo etiqueta="Contraseña" type="password" autoComplete="current-password" />
          {demo === "error" ? <Aviso tipo="error">Correo o contraseña incorrectos</Aviso> : null}
          <Boton type="submit" ocupado={cargando} disabled={cargando || sinConexion}>
            {cargando ? "Entrando…" : "Entrar"}
          </Boton>
          {sinConexion ? <p className="text-sm text-muted">Entrar no está disponible sin conexión.</p> : null}
        </form>
      </Tarjeta>
    </main>
  );
}
