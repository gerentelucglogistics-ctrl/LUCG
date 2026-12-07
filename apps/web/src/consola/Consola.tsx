import { useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { supabase } from "../lib";
import Marco from "./Marco";
import { rutasConsola } from "./rutas";

/** Enrutador de la consola: sin sesión va a /login; el índice abre el tablero IMILE (D-04). */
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
        <Route index element={<Navigate to="imile" replace />} />
        {rutasConsola.map(({ path, Pantalla }) => (
          <Route key={path} path={path} element={<Pantalla />} />
        ))}
      </Route>
    </Routes>
  );
}
