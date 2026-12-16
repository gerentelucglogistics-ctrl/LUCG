// Pantallas de instalación (D-18, Guía de pantallas 1). Los dibujos imitan los botones de Safari para que el
// repartidor los reconozca; son SVG en línea (sin imágenes que descargar).
import { Boton, Tarjeta } from "@lucg/ui";
import type { ReactNode } from "react";

const MARCO = "size-14 shrink-0 rounded-control border border-line bg-paper p-2 text-navy-900";

/** Botón Compartir (cuadro con flecha hacia arriba) y el «···» de iOS 26. */
function DibujoCompartir() {
  return (
    <svg viewBox="0 0 40 40" className={MARCO} aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M14 15h-3v17h18V15h-3" />
      <path d="M20 5v18M14 11l6-6 6 6" />
      <circle cx="33" cy="35" r="1" fill="currentColor" />
      <circle cx="29" cy="35" r="1" fill="currentColor" />
      <circle cx="37" cy="35" r="1" fill="currentColor" />
    </svg>
  );
}

/** Fila del menú «Agregar a inicio» (cuadro con un más). */
function DibujoAgregar() {
  return (
    <svg viewBox="0 0 40 40" className={MARCO} aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
      <rect x="8" y="8" width="24" height="24" rx="5" />
      <path d="M20 14v12M14 20h12" />
    </svg>
  );
}

/** Interruptor encendido de «Abrir como app web». */
function DibujoInterruptor() {
  return (
    <svg viewBox="0 0 40 40" className={MARCO} aria-hidden="true">
      <rect x="4" y="12" width="32" height="16" rx="8" className="fill-estado-ok" />
      <circle cx="28" cy="20" r="6" fill="white" />
    </svg>
  );
}

function Paso({ dibujo, children }: { dibujo: ReactNode; children: ReactNode }) {
  return (
    <li className="flex items-center gap-4 rounded-tarjeta border border-line bg-white p-3 text-base text-ink">
      {dibujo}
      <span>{children}</span>
    </li>
  );
}

/** iPhone o iPad sin instalar: bloquea el ingreso; no hay botón para seguir en Safari. */
export function InstalarIOS() {
  return (
    <main className="flex min-h-dvh flex-col gap-4 bg-white p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))] text-ink">
      <h1 className="font-display text-2xl font-bold">Instala la app para trabajar</h1>
      <p className="text-base">
        En el iPhone la app solo guarda tu ruta y tus recepciones si la abres desde la pantalla de inicio. Hazlo antes de
        ingresar:
      </p>
      <ol className="flex flex-col gap-3">
        <Paso dibujo={<DibujoCompartir />}>
          Toca <strong>Compartir</strong> en la barra de Safari. Si no lo ves, toca <strong>«···»</strong> y luego{" "}
          <strong>Compartir</strong>.
        </Paso>
        <Paso dibujo={<DibujoAgregar />}>
          Baja en el menú y toca <strong>«Agregar a inicio»</strong>.
        </Paso>
        <Paso dibujo={<DibujoInterruptor />}>
          Deja activado <strong>«Abrir como app web»</strong> y toca <strong>«Agregar»</strong>.
        </Paso>
      </ol>
      <p className="text-base">Después abre LUCG desde la pantalla de inicio e ingresa con tu correo y tu clave.</p>
    </main>
  );
}

/**
 * Android (o Chrome de computador): recomendación que no bloquea. Con el aviso del navegador, «Instalar» lo abre; sin
 * él, se explica cómo hacerlo desde el menú.
 */
export function TarjetaInstalar({ puedeInstalar, alInstalar, alDescartar }: { puedeInstalar: boolean; alInstalar: () => void; alDescartar: () => void }) {
  return (
    <Tarjeta className="flex flex-col gap-3 p-4">
      <h2 className="font-display text-xl font-bold text-ink">Instala la app en tu teléfono</h2>
      <p className="text-base text-ink">
        {puedeInstalar
          ? "Así la abres desde la pantalla de inicio y tu ruta queda guardada aunque no tengas señal."
          : "Abre el menú del navegador (⋮) y toca «Instalar app» o «Agregar a la pantalla de inicio»."}
      </p>
      {puedeInstalar && (
        <Boton tamano="pwa-principal" onClick={alInstalar}>
          Instalar
        </Boton>
      )}
      <Boton variante="fantasma" tamano="pwa" onClick={alDescartar}>
        Ahora no
      </Boton>
    </Tarjeta>
  );
}
