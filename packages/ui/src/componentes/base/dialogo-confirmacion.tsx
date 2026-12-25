import { AlertDialog } from "radix-ui";
import { useState } from "react";
import { AreaTexto } from "./area-texto";
import { Boton } from "./boton";
import { claseContenido, clasePie, claseSuperposicion, claseTitulo, useDevolverFoco } from "./dialogo";

const MIN_MOTIVO = 10;

export type PropsDialogoConfirmacion = {
  abierto: boolean;
  alCambiarAbierto: (abierto: boolean) => void;
  titulo: string;
  cuerpo: string;
  textoVolver: string;
  textoConfirmar: string;
  variante: "principal" | "peligro";
  pideMotivo?: boolean;
  /** Tope de caracteres del motivo. */
  maxMotivo?: number;
  alConfirmar: (motivo?: string) => void;
  apilado?: boolean;
};

export function DialogoConfirmacion({
  abierto,
  alCambiarAbierto,
  titulo,
  cuerpo,
  textoVolver,
  textoConfirmar,
  variante,
  pideMotivo = false,
  maxMotivo,
  alConfirmar,
  apilado,
}: PropsDialogoConfirmacion) {
  const foco = useDevolverFoco();
  const [motivo, setMotivo] = useState("");
  const motivoLimpio = motivo.trim();
  const habilitado = !pideMotivo || motivoLimpio.length >= MIN_MOTIVO;

  function cambiar(valor: boolean) {
    if (!valor) setMotivo("");
    alCambiarAbierto(valor);
  }

  return (
    <AlertDialog.Root open={abierto} onOpenChange={cambiar}>
      <AlertDialog.Portal>
        <AlertDialog.Overlay className={claseSuperposicion} />
        <AlertDialog.Content className={claseContenido} {...foco}>
          <AlertDialog.Title className={claseTitulo}>{titulo}</AlertDialog.Title>
          <AlertDialog.Description className="text-base text-ink">{cuerpo}</AlertDialog.Description>
          {pideMotivo ? (
            <AreaTexto
              etiqueta="Motivo"
              ayuda={`Escribe al menos ${MIN_MOTIVO} caracteres.`}
              maxLength={maxMotivo}
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
              tamano={apilado ? "pwa" : "consola"}
            />
          ) : null}
          <div className={clasePie(apilado)}>
            <AlertDialog.Cancel asChild>
              <Boton variante="secundario" tamano={apilado ? "pwa" : "consola"}>
                {textoVolver}
              </Boton>
            </AlertDialog.Cancel>
            <Boton
              variante={variante}
              tamano={apilado ? "pwa" : "consola"}
              disabled={!habilitado}
              onClick={() => {
                alConfirmar(pideMotivo ? motivoLimpio : undefined);
                cambiar(false);
              }}
            >
              {textoConfirmar}
            </Boton>
          </div>
        </AlertDialog.Content>
      </AlertDialog.Portal>
    </AlertDialog.Root>
  );
}
