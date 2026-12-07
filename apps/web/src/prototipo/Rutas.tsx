import { BandaPrototipo } from "@lucg/ui";
import { Navigate, Route, Routes } from "react-router-dom";
import { Marco } from "./Marco";
import { Ingreso } from "./pantallas/Ingreso";
import { rutasConsola } from "./rutasConsola";

export default function RutasPrototipo() {
  return (
    <>
      <BandaPrototipo />
      <Routes>
        <Route path="consola/ingreso" element={<Ingreso />} />
        <Route path="consola" element={<Navigate to="recepcion" replace />} />
        <Route element={<Marco />}>
          {rutasConsola.map(({ path, Pantalla }) => (
            <Route key={path} path={path} element={<Pantalla />} />
          ))}
        </Route>
        <Route path="*" element={<Navigate to="consola/ingreso" replace />} />
      </Routes>
    </>
  );
}
