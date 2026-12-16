// «Salir» sin perder pendientes (D-04, D-09). Con recepciones por subir (o rechazos sin ver) del usuario de la sesión no
// se sale: un diálogo pide conectarse y esperar. Sin pendientes se vuelve a contar en Dexie, se borran los datos locales
// y solo después se cierra la sesión: si el borrado falla (otro ítem llegó a la cola entretanto), la sesión sigue
// abierta. Los ítems de otro usuario no impiden salir (CR-01): se quedan en la cola hasta que su dueño ingrese aquí.
import { Aviso, Boton, Dialogo } from "@lucg/ui";
import { useQueryClient } from "@tanstack/react-query";
import { LogOut } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { leerContadores } from "../cola/contadores";
import { borrarDatosLocales } from "../cola/ruta";
import { supabase } from "../lib";

const TEXTOS = {
  salir: "Salir",
  titulo: "Aún no puedes salir",
  entendido: "Entendido",
  fallo: "No pudimos salir. Toca «Salir» de nuevo.",
} as const;

const textoSinSubir = (n: number) =>
  `Tienes ${n} ${n === 1 ? "recepción" : "recepciones"} sin subir. Conéctate y espera a que suban antes de salir.`;

/** Pendientes del usuario de la sesión que impiden salir: por subir más rechazados no vistos. */
async function contarPendientes(): Promise<number> {
  const c = await leerContadores();
  return c.porSincronizar + c.rechazadosNoVistos;
}

export function Salir() {
  const cliente = useQueryClient();
  const navegar = useNavigate();
  const [aviso, setAviso] = useState<string | null>(null);
  const [fallo, setFallo] = useState(false);
  const [ocupado, setOcupado] = useState(false);

  async function salir() {
    setFallo(false);
    setOcupado(true);
    try {
      // Se cuenta en Dexie al tocar (el contador de la cabecera puede ir atrasado) con los mismos criterios de la cabecera.
      const n = await contarPendientes();
      if (n > 0) return setAviso(textoSinSubir(n));
      try {
        await borrarDatosLocales();
      } catch (e) {
        if (!(e instanceof Error && e.message === "HAY_PENDIENTES")) throw e;
        // Carrera: algo del usuario entró a la cola entre el conteo y el borrado. Si ya subió, se vuelve a tocar «Salir».
        const ahora = await contarPendientes();
        if (ahora > 0) return setAviso(textoSinSubir(ahora));
        return setFallo(true);
      }
      // Cierre local: funciona aunque no haya señal.
      await supabase.auth.signOut({ scope: "local" });
      cliente.clear();
      navegar("/ingreso", { replace: true });
    } catch {
      setFallo(true);
    } finally {
      setOcupado(false);
    }
  }

  return (
    <>
      <Boton variante="secundario" tamano="pwa" ocupado={ocupado} disabled={ocupado} onClick={() => void salir()}>
        <LogOut className="size-5" aria-hidden="true" />
        {TEXTOS.salir}
      </Boton>
      {fallo ? <Aviso tipo="error">{TEXTOS.fallo}</Aviso> : null}
      <Dialogo
        abierto={aviso !== null}
        alCambiarAbierto={(a) => {
          if (!a) setAviso(null);
        }}
        titulo={TEXTOS.titulo}
        descripcion={aviso ?? undefined}
        apilado
        pie={
          <Boton tamano="pwa" onClick={() => setAviso(null)}>
            {TEXTOS.entendido}
          </Boton>
        }
      />
    </>
  );
}
