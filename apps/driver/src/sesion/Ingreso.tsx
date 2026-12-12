// Ingreso real del repartidor (D-01): Supabase Auth y comprobación del rol en /yo. Sin dispositivo (llega en 3.2).
import { Aviso, Boton, Campo } from "@lucg/ui";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { useEnLinea } from "../cola/contadores";
import { api, supabase } from "../lib";

export function Ingreso() {
  const navegar = useNavigate();
  const enLinea = useEnLinea();
  const [correo, setCorreo] = useState("");
  const [clave, setClave] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function entrar(e: FormEvent) {
    e.preventDefault();
    if (!enLinea) return;
    setEnviando(true);
    setError(null);
    try {
      const { error: fallo } = await supabase.auth.signInWithPassword({ email: correo, password: clave });
      if (fallo) {
        setError("Correo o contraseña incorrectos");
        return;
      }
      // La app no decide permisos (regla 5): solo evita abrir la PWA a quien no reparte; la API exige el suyo en cada ruta.
      // Si /yo no responde, la sesión se cierra: no queda abierta sin comprobar el rol. `scope: "local"` la borra del
      // teléfono aunque no haya señal (el cierre global solo la borra si el servidor responde).
      const { data: yo } = await api.GET("/api/v1/yo").catch(() => ({ data: undefined }));
      if (yo?.roles.includes("repartidor")) {
        navegar("/", { replace: true });
        return;
      }
      await supabase.auth.signOut({ scope: "local" });
      setError(yo ? "Esta app es para repartidores" : "No pudimos iniciar sesión. Intenta de nuevo.");
    } catch {
      setError("No pudimos iniciar sesión. Intenta de nuevo.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="min-h-dvh bg-white text-ink">
      <header className="box-content flex h-14 items-center border-b border-line bg-white pt-[env(safe-area-inset-top)] pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]">
        <span className="font-display text-2xl font-bold text-navy-900">LUCG</span>
      </header>
      <main className="flex flex-col gap-4 pt-4 pb-8 pr-[max(1rem,env(safe-area-inset-right))] pl-[max(1rem,env(safe-area-inset-left))]">
        <h1 className="text-2xl font-bold text-navy-900">Iniciar sesión</h1>
        <form onSubmit={entrar} className="flex flex-col gap-4" noValidate>
          {error ? (
            <Aviso
              tipo="error"
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={() => setError(null)}>
                  Reintentar
                </Boton>
              }
            >
              {error}
            </Aviso>
          ) : null}
          <Campo etiqueta="Correo" type="email" autoComplete="username" tamano="pwa" value={correo} onChange={(e) => setCorreo(e.target.value)} required />
          <Campo etiqueta="Contraseña" type="password" autoComplete="current-password" tamano="pwa" value={clave} onChange={(e) => setClave(e.target.value)} required />
          <p className="text-base text-ink">Si instalaste la app en la pantalla de inicio, inicia sesión desde aquí, no desde Safari.</p>
          {!enLinea ? <p className="text-base text-ink">Necesitas señal para iniciar sesión.</p> : null}
          <Boton type="submit" tamano="pwa-principal" ocupado={enviando} disabled={!enLinea}>
            {enviando ? "Entrando…" : "Entrar"}
          </Boton>
        </form>
      </main>
    </div>
  );
}
