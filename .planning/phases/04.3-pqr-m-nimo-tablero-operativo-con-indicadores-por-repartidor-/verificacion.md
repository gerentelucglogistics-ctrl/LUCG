# Verificación de la fase 4.3: PQR, tablero Operación, indicadores y semáforo

Solo ids técnicos, conteos, semillas, tiempos y estados.

## Revisión final

2026-12-26. La revisión del diff contra `origin/dev` la hicieron **tres revisores independientes de solo lectura** (backend de
PQR, backend de operación y frontend), no las skills `/simplify` y `/code-review`. Una **segunda revisión independiente**
miró las correcciones (`b80f432e..24775d1f`). Los commits de este plan tuvieron revisión propia del diff.

### Primera revisión: 0 críticos, 5 importantes, 13 menores

| Hallazgo | Nivel | Resolución |
|---|---|---|
| PQR M-01: un bulto siniestrado desaparecía del cierre de la hoja | Menor | `d2fa929c` |
| PQR M-02: responder consultaba Storage con la transacción abierta | Menor | `c181c2b5` |
| PQR M-03: un siniestro deshecho no se podía volver a declarar | Menor | `48c9a8f4` |
| PQR M-04: ninguna prueba con dos sesiones | Menor | `f2458de6`, para la respuesta. El candado del envío al declarar un siniestro sigue sin prueba de dos sesiones |
| Operación 1: la entrega de un conflicto sin hoja se atribuía a otro o a nadie | Importante | `9075e13c` |
| Operación 2: la entrega de IMILE tardía salía «sin hoja de ruta» | Importante | `89653d39` |
| Operación 3: «Pendientes al cierre» contaba un día sin terminar | Menor | `c1f81d8a` |
| Operación 4: detalle e indicadores discrepaban en la hora de entrega | Menor | `7de7c623` |
| Operación 5: la entrega por transportador tercero cuenta como tarde | Menor | Sin corregir: ningún módulo emite ese evento. ADR-037 «Límites conocidos» (`c1f81d8a`) y `deferred-items.md` |
| Web I-1: un reintento tras perder la respuesta llevaba otra clave y otra versión | Importante | `6afbf5ab` |
| Web I-2: volver a la pestaña cambiaba la versión en silencio | Importante | `6afbf5ab` |
| Web I-3: un refresco fallido desmontaba la hoja y el envío | Importante | `1ab03c13`, `a21c889c` |
| Web M-1: devolver no refrescaba el tablero ni el contador | Menor | `cb2f2190` |
| Web M-2: la nota que se escribía desaparecía | Menor | `cdad94e5` |
| Web M-3: el foco se perdía al elegir o quitar el envío | Menor | `dd035562` |
| Web M-4: la guarda de la regla 5 quedó más floja | Menor | `f6a4cb6d`. Pasar `new Date()` sin argumentos como hora de cálculo en `HojaRuta.tsx` sigue sin detectarse |
| Web M-5: `operacion.spec` dejaba vencidos para siempre en dev | Menor | `29868057` |
| Web M-6: la primera pantalla no se comprobaba en `preview` sin el permiso | Menor | `67a8df9b` |

Simplificaciones propuestas: consulta de eventos común, `exigir_existente` y serializador común (`24775d1f`); «hoy en
Bogotá», rechazo por campo y textos sin uso (`857eb1eb`); el total de PQR que se comparaba consigo mismo (`fdf61f4f`);
`leer()` sin corregir (`deferred-items.md`).

### Segunda revisión, sobre las correcciones: 0 críticos, 0 importantes, 3 menores

| Hallazgo | Resolución |
|---|---|
| Con `SINIESTRO_NO_ADMITIDO` el diálogo seguía ofreciendo el bulto | `cab8ead4` |
| El foco saltaba al envío aunque ya se escribiera en otro campo | `38ab02c7` |
| Deshacer una entrega no devolvía los tramos a como estaban | `807f711b` |

### Encontrado en este plan

- `pnpm --filter web build` fallaba por un tipo en `DialogosPqr.test.tsx` (lo trajo `6afbf5ab`; `pnpm typecheck` no mira las
  pruebas). Corregido en `f2ce10f0`.
- A `CIERRE_VACIO` de `HojaRuta.test.tsx` le faltaba `siniestrados` (`fdf61f4f`).

### Puntos revisados a mano

Rutas relativas a `apps/api/app/` salvo que digan otra cosa.

1. **Una sola definición.**
   - «Sin asignar»: solo en `modules/operacion/consulta.py` (`SITUACION`); el resumen, la lista y el contador la reusan.
   - Nivel del semáforo: una regla, escrita tres veces: `modules/envios/vencimientos.py` (`nivel`), el SQL de
     `modules/operacion/consulta.py` (`SITUACION`, mismos bordes, `test_pendientes.py::test_bordes`) y
     `packages/ui/src/lib/plazo.ts` (excepción de ADR-037 §8). La primera y la última comparten `plazo.casos.json`.
   - Plazo de PQR: `modules/pqr/plazos.py` (`plazo_de`, `tope_por_vencer`); `filtros.py` usa el mismo tope y el
     vencimiento sale siempre de `envios/festivos.sumar_habiles`. La consola no calcula plazos.
2. **PR-11.** Fuera de `modules/operacion` solo `api/v1/router.py` la importa, para registrar las rutas. En la consola solo
   `Indicadores.tsx` pide los indicadores.
3. **Sin DELETE en `pqr`.** No hay ruta ni sentencia de borrado; la migración 0031 revoca `update, delete` a `lucg_api`,
   concede `update` solo por columnas en `pqr` y un disparador hace inmutable `pqr_movimientos`.
4. **Datos personales.** La auditoría (`modules/pqr/servicio.py`, `movimientos.py`) lleva códigos, fechas e ids, sin nombre,
   contacto, descripción, notas, motivos ni valor declarado. `app.idempotencia` guarda el id y el hash del cuerpo
   (`core/idempotency.py`). `modules/pqr` no escribe registros y Sentry no recoge cuerpos ni variables
   (`core/observabilidad.py`). **Salvedad:** el motivo del siniestro es texto libre y va al evento como `soporte`; nada
   impide que quien escribe ponga ahí datos de quien reclama (`deferred-items.md`).
5. **C1 a C11.**

| C | Resuelto en |
|---|---|
| C1 | `apps/web/src/consola/pantallas/DialogosPqr.tsx` (un valor por bulto marcado) y `modules/pqr/siniestro.py` |
| C2 | `supabase/migrations/20261227000000_0031_pqr.sql` (`pqr_movimientos`), `docs/legal/datos-personales.md` (DP-06) e `impacto-por-fase.md` |
| C3 | `docs/legal/impacto-por-fase.md` y `docs/legal/polizas-y-siniestros.md`: indemnización desde 5.1 |
| C4 | La migración 0031 no tiene columna CUN; anotado en `docs/legal/impacto-por-fase.md` |
| C5 | `docs/adr/ADR-015-derivados-recalculables-con-huella.md` (enmienda) y ADR-037 §8 |
| C6 | `modules/operacion/indicadores.py` (`ORIGENES`, los cinco) |
| C7 | `apps/web/src/consola/lib/textosIndicadores.ts` y `modules/operacion/exportacion.py`: «por bulto, no por envío» |
| C8 | `modules/operacion/indicadores.py` y el texto de «Cumplimiento» en `textosIndicadores.ts` |
| C9 | `packages/ui/src/componentes/consola/semaforo-plazo.tsx` y su prueba: «Por vencer» |
| C10 | `apps/api/tests/envios/test_plazos.py`: con el 8 de diciembre festivo, vence el 9 |
| C11 | `.planning/ROADMAP.md`, fase 4.3: criterios y requisitos R51, R53 y R54 |

6. **Nada de lo aplazado quedó construido.** Sin portal, seguimiento ni formulario público, montos, tarifas o indemnización,
   avisos por WhatsApp ni correos (WhatsApp es solo un canal por el que llega una PQR), rol de gerencia ni indicadores de
   costos. `envios/estados.py` y `jobs/` no cambian: sin estados, tipos de evento ni tareas nuevas. `core/permisos.py` suma
   los cuatro permisos de ADR-037 §13.
