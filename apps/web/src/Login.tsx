import { Aviso, Boton, Campo } from "@lucg/ui";
import { useMutation } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { supabase } from "./lib";

export default function Login() {
  const navigate = useNavigate();
  const [correo, setCorreo] = useState("");
  const [clave, setClave] = useState("");

  const entrar = useMutation({
    mutationFn: async () => {
      const { error } = await supabase.auth.signInWithPassword({ email: correo, password: clave });
      if (error) throw error;
    },
    onSuccess: () => navigate("/consola"),
  });

  function enviar(e: FormEvent) {
    e.preventDefault();
    entrar.mutate();
  }

  const error = entrar.error as { code?: string; status?: number } | null;
  const credencialesMalas = error?.code === "invalid_credentials" || error?.status === 400;

  return (
    <main className="mx-auto max-w-sm p-6">
      <h1 className="mb-6 text-2xl font-bold text-navy-900">Iniciar sesión</h1>
      <form onSubmit={enviar} className="flex flex-col gap-4">
        <Campo
          etiqueta="Correo"
          type="email"
          autoComplete="username"
          required
          value={correo}
          onChange={(e) => setCorreo(e.target.value)}
        />
        <Campo
          etiqueta="Contraseña"
          type="password"
          autoComplete="current-password"
          required
          value={clave}
          onChange={(e) => setClave(e.target.value)}
        />
        <Boton type="submit" ocupado={entrar.isPending}>
          {entrar.isPending ? "Entrando…" : "Entrar"}
        </Boton>
        {entrar.isError && (
          <Aviso tipo="error">
            {credencialesMalas ? "Correo o contraseña incorrectos" : "No pudimos iniciar sesión. Intenta de nuevo."}
          </Aviso>
        )}
      </form>
    </main>
  );
}
