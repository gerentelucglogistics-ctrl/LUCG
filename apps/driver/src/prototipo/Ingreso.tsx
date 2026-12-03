import { Aviso, Boton, Campo, useEstadoDemo } from "@lucg/ui";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useEnLinea } from "../cola/contadores";
import { supabase } from "../lib";
import { Marco } from "./Marco";

export default function Ingreso() {
  const navegar = useNavigate();
  const demo = useEstadoDemo();
  const enLinea = useEnLinea();
  const [correo, setCorreo] = useState("");
  const [clave, setClave] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sinConexion = !enLinea || demo === "sin-conexion";
  const ocupado = enviando || demo === "cargando";
  const mensaje = demo === "error" ? "Correo o contraseña incorrectos" : error;

  async function entrar(e: FormEvent) {
    e.preventDefault();
    if (sinConexion) return;
    setEnviando(true);
    setError(null);
    try {
      const { error: fallo } = await supabase.auth.signInWithPassword({ email: correo, password: clave });
      if (fallo) {
        setError("Correo o contraseña incorrectos");
        return;
      }
      navegar(localStorage.getItem("lucg.dispositivo_id") ? "/prototipo/ruta" : "/prototipo/dispositivo");
    } catch {
      setError("No pudimos iniciar sesión. Intenta de nuevo.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <Marco titulo="Iniciar sesión">
      <form onSubmit={entrar} className="flex flex-col gap-4" noValidate>
        {mensaje ? (
          <Aviso
            tipo="error"
            accion={
              <Boton variante="secundario" tamano="pwa" onClick={() => setError(null)}>
                Reintentar
              </Boton>
            }
          >
            {mensaje}
          </Aviso>
        ) : null}
        <Campo etiqueta="Correo" type="email" autoComplete="username" tamano="pwa" value={correo} onChange={(e) => setCorreo(e.target.value)} required />
        <Campo etiqueta="Contraseña" type="password" autoComplete="current-password" tamano="pwa" value={clave} onChange={(e) => setClave(e.target.value)} required />
        <p className="text-base text-ink">Si instalaste la app en la pantalla de inicio, inicia sesión desde aquí, no desde Safari.</p>
        {sinConexion ? <p className="text-base text-ink">Necesitas señal para iniciar sesión.</p> : null}
        <Boton type="submit" tamano="pwa-principal" ocupado={ocupado} disabled={sinConexion}>
          {ocupado ? "Entrando…" : "Entrar"}
        </Boton>
      </form>
    </Marco>
  );
}
