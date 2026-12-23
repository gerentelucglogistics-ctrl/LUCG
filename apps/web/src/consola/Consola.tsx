import { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { supabase } from "../lib";
import { ConConector } from "./lib/ConConector";
import Marco, { IndiceConsola } from "./Marco";
import { rutasConsola } from "./rutas";

/** Enrutador de la consola: sin sesión va a /login; el índice abre la primera pantalla que permite el rol (Pitfall 10). */
export default function Consola() {
  const [conSesion, setConSesion] = useState<boolean | null>(null);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => setConSesion(!!data.session));
    const { data } = supabase.auth.onAuthStateChange((_evento, sesion) => setConSesion(!!sesion));
    return () => data.subscription.unsubscribe();
  }, []);

  if (conSesion === null) return <p className="p-6">Cargando…</p>;
  if (!conSesion) return <Navigate to="/login" replace />;

  return (
    <Routes>
      <Route element={<Marco />}>
        <Route index element={<IndiceConsola />} />
        {rutasConsola.map(({ path, Pantalla, conector }) => (
          <Route
            key={path}
            path={path}
            element={
              conector ? (
                <ConConector>
                  <Pantalla />
                </ConConector>
              ) : (
                <Pantalla />
              )
            }
          />
        ))}
      </Route>
    </Routes>
  );
}
