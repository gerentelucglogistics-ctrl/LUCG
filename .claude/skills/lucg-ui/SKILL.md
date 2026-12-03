---
name: lucg-ui
description: Identidad visual y convenciones de interfaz del sitio público, consola, portal y PWA: tokens de marca, tipografías, componentes compartidos, tamaños táctiles, estados de pantalla, textos en español operativo. Cárgala junto con frontend-design antes de crear o cambiar pantallas.
---

# Interfaz LUCG

## Identidad (una sola para sitio público, consola, portal y PWA)
- Fuente única: `packages/ui/src/tokens.css` (Tailwind 4 `@theme`). Cada app hace `@import "tailwindcss"; @import "@lucg/ui/tokens.css";`.
  Un cambio de marca se hace solo ahí y lo heredan las cuatro interfaces. El sitio público (`apps/site`) se adapta a estos tokens, no al revés.
- Paleta del logo: azul `navy-900` (#011C52) y naranja `brand-600` (#DA6106). Texto pequeño y botones sobre blanco: `brand-700` (AA).
  Neutros: `ink`, `muted`, `line`, `paper`. Estados: `estado-ok`, `estado-alerta`, `estado-error`, `estado-info` (+ `-fondo`). Nunca hex sueltos.
- Tipografías: Inter (texto) y Montserrat 600–800 (títulos, `font-display`). En `apps/site` vía `next/font`; en las apps Vite
  (web y driver), auto-alojadas con Fontsource en `packages/ui/src/fuentes.css` desde la fase 0.3 (el sitio no la importa).
- Logos originales en `brand/` (SVG). No redibujar ni recolorear el logo.
- Tono visual: sobrio y operativo. Fondos oscuros `navy-900/950` con retícula sutil solo en cabeceras del sitio; la consola y la PWA son claras.
- Prototipos y decisiones de diseño de la fase 0.3 se reflejan en `tokens.css` y en esta skill el mismo día.

## Tokens (fase 0.3)
Reglas: todo token vive en el único `@theme` de `tokens.css`, con nombre propio (nunca redefinir una clave por defecto de
Tailwind ni una existente: `tokens.css` también se compila en el sitio, D-20). Sin `@source`, `@layer` ni `@import` ahí.
Cada token nuevo se registra en `packages/ui/src/lib/utils.ts` (`cn` con `extendTailwindMerge`) y la prueba
`tokens.test.ts` verifica contraste AA y la lista prohibida. Apps web y driver importan además `base.css` (foco global,
animaciones, movimiento reducido) y `fuentes.css`, y declaran `@source "../../../packages/ui/src"`.

| Token | Clase | Uso |
|-------|-------|-----|
| `--radius-control` (8 px) | `rounded-control` | Botones, campos, selectores |
| `--radius-tarjeta` (12 px) | `rounded-tarjeta` | Tarjetas, diálogos, tablas |
| `--shadow-tarjeta` / `--shadow-dialogo` | `shadow-tarjeta` / `shadow-dialogo` | Tarjeta en reposo / diálogo y hoja |
| `--spacing-tactil` (44 px) / `--spacing-tactil-pwa` (48 px) | `h-tactil`, `min-h-tactil-pwa` | Altura mínima de controles en consola / PWA |
| `--color-foco` (#173c85) | `outline-foco` | Anillo de foco visible (2 px, offset 2 px) |
| `--color-borde-campo` (#55607a) | `border-borde-campo` | Borde de campos, casillas y radios (≥ 3:1). `line` nunca es borde de campo |
| `--color-grupo-<g>` y `-fondo` | `text-grupo-entregados`, `bg-grupo-entregados-fondo` | Insignia por grupo del panel |

Grupos del panel (`GrupoPanel`): `por-recibir`, `en-inventario`, `asignados`, `en-ruta`, `con-novedades`,
`devueltos-bodega`, `en-devolucion`, `entregados`, `cerrados`. La insignia muestra el nombre del estado; el grupo llega
calculado, no se deriva del código en el navegador.

Regla de color de estado: el texto va en `ink`; el color de estado se usa solo en ícono, punto y borde izquierdo de 4 px.

### Escala tipográfica
Se usa la escala por defecto de Tailwind, sin tokens `--text-*` (D-20: `tokens.css` se compila en el sitio y agregar o
redefinir claves `--text-*` arriesga cambiar su CSS). Tamaños y pesos:

| Uso | Clase | Tamaño | Peso |
|-----|-------|--------|------|
| Metadatos, ayuda, insignias | `text-sm` | 14 px | 400 |
| Cuerpo y etiquetas | `text-base` | 16 px | 400 (énfasis 700) |
| Títulos de sección | `text-xl` | 20 px | 700 (`font-display`) |
| Título de pantalla | `text-2xl` | 24 px | 700 (`font-display`) |
| Acción principal de la PWA | `text-xl` | 20 px | 700, sobre `brand-700` con texto blanco |

## Convenciones
- Estructura de `packages/ui/src/componentes/{base,consola,pwa}`; cada familia exporta por su barril. Los componentes se importan de `@lucg/ui`.
- PWA: controles de 48 px (`h-tactil-pwa`); consola: 44 px (`h-tactil`).
- Componentes desde `packages/ui` (shadcn/ui + Tailwind). No crear botones o inputs sueltos en las apps.
- Textos en español de Colombia, operativos y cortos: "Confirmar entrega", "Reportar novedad", "Escanear bulto".
  Términos del dominio exactos (ver `lucg-dominio`). Sin tecnicismos ("sincronizar" sí; "idempotente" no).
- PWA: objetivos táctiles ≥ 44×44 px; una acción principal por pantalla; flujo de entrega en ≤ 4 toques sin contar
  fotos; contraste AA para sol directo; zonas seguras de iOS (`env(safe-area-inset-*)`); sin hover como único estado.
- Estados obligatorios en toda lista o formulario: cargando, vacío con instrucción, error con reintento, sin conexión.
- Consola: tablas con filtros persistentes, acciones en lote por escaneo, confirmaciones con motivo en acciones sensibles.
- Plazos: semáforo `estado-ok` / `estado-alerta` / `estado-error` siempre acompañado de fecha límite y tiempo restante (nunca solo color).
- Fechas en America/Bogota con formato `d MMM yyyy, HH:mm`; cifras en pesos con separador de miles.
- Iconografía Lucide. Accesibilidad: etiquetas en inputs, foco visible, lectores de pantalla en botones de icono.
- Sitio público (`apps/site`, Next.js 16): leer `apps/site/AGENTS.md` antes de tocarlo; textos en `src/content/*` y `src/lib/site.ts`.
