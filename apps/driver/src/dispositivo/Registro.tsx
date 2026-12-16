// «Registrar este teléfono» (D-01, D-05, Guía de pantallas 2). El aviso de privacidad y la autorización siempre están a
// la vista (DP-04, DP-13). Con versión publicada la casilla es obligatoria y la aceptación se registra antes del
// teléfono; la API la exige igual (409 AUTORIZACION_REQUERIDA), el teléfono no decide (regla 5).
import { Aviso, Boton, Casilla } from "@lucg/ui";
import { WifiOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { datosDispositivo } from "../cola/dispositivo";
import { guardarEstadoTelefono, type Autorizacion } from "../cola/telefono";
import { estaInstalada, leerPersistencia } from "../instalacion/useInstalacion";
import { VERSION_EMPAQUETADA, textoPara } from "../legal/textos";
import { FalloApi, useAceptarAutorizacion, useRegistrarTelefono } from "./consultas";

const AUTORIZACION = "AUTORIZACION_REPARTIDOR";
type Datos = Awaited<ReturnType<typeof datosDispositivo>>;
type Problema = { tipo: "red" | "error" | "casilla"; texto: string };

/** Claves de un intento de registro: se reusan al reintentar tras un corte y se cambian tras una respuesta 4xx. */
const nuevasClaves = () => ({ aceptacion: crypto.randomUUID(), registro: crypto.randomUUID() });

function TextoLegal({ titulo, texto, borrador }: { titulo: string; texto: string; borrador: boolean }) {
  return (
    <section aria-label={titulo} className="flex flex-col gap-2 rounded-tarjeta border border-line p-3">
      <h2 className="font-display text-xl font-bold">{titulo}</h2>
      {borrador && <p className="text-sm font-bold text-muted">Borrador, pendiente de validación</p>}
      <div className="flex max-h-60 flex-col gap-2 overflow-y-auto text-base">
        {texto.split("\n\n").map((parrafo) => (
          <p key={parrafo}>{parrafo}</p>
        ))}
      </div>
    </section>
  );
}

export function Registro({ autorizacion }: { autorizacion: Autorizacion | null }) {
  const [datos, setDatos] = useState<Datos | null>(null);
  const [marcada, setMarcada] = useState(false);
  // Versión que pidió la API en un 409 AUTORIZACION_REQUERIDA (vuelve a pedir la casilla aunque se viera BORRADOR).
  const [versionPedida, setVersionPedida] = useState<string | null>(null);
  const [problema, setProblema] = useState<Problema | null>(null);
  const claves = useRef(nuevasClaves());
  const aceptar = useAceptarAutorizacion();
  const registrarTelefono = useRegistrarTelefono();

  useEffect(() => {
    let activo = true;
    datosDispositivo().then((d) => activo && setDatos(d), () => undefined);
    return () => {
      activo = false;
    };
  }, []);

  const estado = autorizacion?.estado ?? "BORRADOR";
  const pideCasilla = versionPedida !== null || estado === "PENDIENTE";
  const version = versionPedida ?? (estado === "BORRADOR" ? VERSION_EMPAQUETADA : (autorizacion?.version ?? null));
  // ACEPTADA con una versión que esta app no trae: se muestra el borrador empaquetado (ya está aceptada).
  const textoAutorizacion =
    (version && textoPara(AUTORIZACION, version)) ?? (pideCasilla ? null : textoPara(AUTORIZACION, VERSION_EMPAQUETADA));
  const borrador = estado === "BORRADOR" && !pideCasilla;
  const aviso = textoPara("AVISO_PRIVACIDAD", VERSION_EMPAQUETADA)!;
  const ocupado = aceptar.isPending || registrarTelefono.isPending;

  async function registrar() {
    setProblema(null);
    try {
      if (pideCasilla && version) {
        await aceptar.mutateAsync({ clave: claves.current.aceptacion, texto_codigo: AUTORIZACION, version, hora: new Date().toISOString() });
      }
      const d = datos ?? (await datosDispositivo());
      const telefono = await registrarTelefono.mutateAsync({
        clave: claves.current.registro,
        modelo: d.modelo,
        sistema: d.sistema,
        navegador: d.navegador,
        instalada: estaInstalada(),
        almacenamiento_persistente: await leerPersistencia(),
      });
      await guardarEstadoTelefono(telefono.estado);
    } catch (e) {
      if (!(e instanceof FalloApi)) {
        setProblema({ tipo: "red", texto: "Sin señal. Conéctate y toca «Reintentar»." });
        return;
      }
      if (e.estado < 500) claves.current = nuevasClaves();
      if (e.codigo === "SESION_REVOCADA") {
        await guardarEstadoTelefono("SESION_REVOCADA");
      } else if (e.codigo === "AUTORIZACION_REQUERIDA") {
        const pedida = e.extra?.version;
        setVersionPedida(typeof pedida === "string" ? pedida : (autorizacion?.version ?? VERSION_EMPAQUETADA));
        setMarcada(false);
        setProblema({ tipo: "casilla", texto: "Marca la casilla para autorizar el tratamiento de tus datos." });
      } else {
        setProblema({ tipo: "error", texto: e.detalle ?? "No se pudo registrar el teléfono." });
      }
    }
  }

  return (
    <main className="flex min-h-dvh flex-col gap-4 bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))] text-ink">
      <h1 className="font-display text-2xl font-bold">Registrar este teléfono</h1>
      <p className="text-base">Para trabajar, registra este teléfono con tu usuario. Si tenías otro teléfono registrado, ese quedará desactivado.</p>
      {(datos?.modelo || datos?.sistema) && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-base">
          {datos.modelo && (
            <>
              <dt className="text-muted">Modelo</dt>
              <dd className="font-bold">{datos.modelo}</dd>
            </>
          )}
          {datos.sistema && (
            <>
              <dt className="text-muted">Sistema</dt>
              <dd className="font-bold">{datos.sistema}</dd>
            </>
          )}
        </dl>
      )}
      <TextoLegal titulo="Aviso de privacidad" texto={aviso} borrador={borrador} />
      {textoAutorizacion ? (
        <>
          <TextoLegal titulo="Autorización de tratamiento de datos" texto={textoAutorizacion} borrador={borrador} />
          {pideCasilla && <Casilla tamano="pwa" etiqueta="Autorizo el tratamiento de mis datos" marcada={marcada} alCambiar={setMarcada} />}
          {problema?.tipo === "casilla" && <Aviso tipo="alerta">{problema.texto}</Aviso>}
          {problema && problema.tipo !== "casilla" && (
            <Aviso
              tipo={problema.tipo === "red" ? "alerta" : "error"}
              icono={problema.tipo === "red" ? WifiOff : undefined}
              accion={
                <Boton variante="secundario" tamano="pwa" onClick={() => void registrar()}>
                  Reintentar
                </Boton>
              }
            >
              {problema.texto}
            </Aviso>
          )}
          <Boton tamano="pwa-principal" ocupado={ocupado} disabled={pideCasilla && !marcada} onClick={() => void registrar()}>
            Registrar este teléfono
          </Boton>
        </>
      ) : (
        <Aviso tipo="alerta">Actualiza la app para ver el texto nuevo</Aviso>
      )}
    </main>
  );
}
