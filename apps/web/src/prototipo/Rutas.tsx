import { BandaPrototipo } from "@lucg/ui";
import { Navigate, Route, Routes } from "react-router-dom";
import { Marco } from "./Marco";
import { Ingreso } from "./pantallas/Ingreso";
import RecepcionEscaneo from "./pantallas/RecepcionEscaneo";

export default function RutasPrototipo() {
  return (
    <>
      <BandaPrototipo />
      <Routes>
        <Route path="consola/ingreso" element={<Ingreso />} />
        <Route path="consola" element={<Navigate to="recepcion" replace />} />
        <Route element={<Marco />}>
          {/* D-03 de 1.5: el resto de la consola ya es real (/consola/...); solo se conserva la recepción por escaneo (H2). */}
          <Route path="consola/recepcion" element={<RecepcionEscaneo />} />
        </Route>
        <Route path="*" element={<Navigate to="consola/ingreso" replace />} />
      </Routes>
    </>
  );
}
