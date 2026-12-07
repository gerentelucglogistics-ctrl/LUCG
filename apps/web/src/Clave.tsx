import { Aviso, Boton, Campo } from "@lucg/ui";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { supabase } from "./lib";

/**
 * Fijar la clave desde el enlace de invitación o de recuperación (D-15, ADR-019). supabase-js toma la sesión del enlace
 * de la URL al iniciar; sin sesión el enlace venció o ya se usó. La clave nunca viaja por otro canal.
 */
export default function Clave() {
  const navigate = useNavigate();
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const [distintas, setDistintas] = useState(false);

  const sesion = useQuery({
    queryKey: ["sesion-enlace"],
    queryFn: async () => (await supabase.auth.getSession()).data.session,
    staleTime: Infinity,
  });

  const guardar = useMutation({
    mutationFn: async () => {
      const { error } = await supabase.auth.updateUser({ password: clave });
      if (error) throw error;
    },
    onSuccess: () => navigate("/consola"),
  });

  function enviar(e: FormEvent) {
    e.preventDefault();
    const noCoinciden = clave !== repetida;
    setDistintas(noCoinciden);
    if (!noCoinciden) guardar.mutate();
  }

  if (sesion.isPending) return <p className="p-6">Cargando…</p>;

  return (
    <main className="mx-auto max-w-sm p-6">
      <h1 className="mb-6 text-2xl font-bold text-navy-900">Fijar tu clave</h1>
      {!sesion.data ? (
        <div className="flex flex-col gap-4">
          <Aviso tipo="error">El enlace venció o ya se usó. Pide uno nuevo.</Aviso>
          <Link to="/login" className="text-navy-900 underline">
            Ir a iniciar sesión
          </Link>
        </div>
      ) : (
        <form onSubmit={enviar} className="flex flex-col gap-4">
          <Campo
            etiqueta="Clave nueva"
            type="password"
            autoComplete="new-password"
            required
            value={clave}
            onChange={(e) => setClave(e.target.value)}
          />
          <Campo
            etiqueta="Repite la clave"
            type="password"
            autoComplete="new-password"
            required
            value={repetida}
            onChange={(e) => setRepetida(e.target.value)}
          />
          <Boton type="submit" ocupado={guardar.isPending}>
            {guardar.isPending ? "Guardando…" : "Guardar clave"}
          </Boton>
          {distintas && <Aviso tipo="error">Las claves no coinciden</Aviso>}
          {guardar.isError && (
            <Aviso tipo="error">No pudimos guardar la clave. Revisa los requisitos e intenta de nuevo.</Aviso>
          )}
        </form>
      )}
    </main>
  );
}
