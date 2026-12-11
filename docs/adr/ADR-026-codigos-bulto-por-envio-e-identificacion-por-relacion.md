# ADR-026: Códigos de bulto únicos por envío e identificación por relación en la recepción
**Estado:** Aceptada · **Fecha:** 2026-12-10 · **Deciden:** desarrollador principal (en nombre de LUCG) · Fase 2.3.1
(CONTEXT D-01..D-06) · Enmienda el punto 11 de ADR-024

## Contexto
- La revisión de 2.3 (`02.3-REVIEW.md`) dejó tres hallazgos para decisión de dominio antes de la primera recepción real:
  ME-01 (leer la referencia de un envío cuyos bultos traen código propio recibe una caja cualquiera), ME-03 (la
  `fecha_limite` y el contrato salen del reloj del navegador) y ME-06 (códigos de bulto repetidos dentro de una cuenta).
- El diagnóstico verificado contra la base local (RESEARCH §Resumen) corrige la premisa de ME-06: `app.bultos` sí tiene
  `unique (cuenta_id, codigo)`. Por eso un código repetido nunca llega a AMBIGUO; el defecto real es otro:
  - la segunda relación que trae un rótulo ya usado (por ejemplo `CAJA-0001`) se rechaza en esa fila con
    `CODIGO_DE_OTRO_ENVIO` para siempre, aunque el primer envío se haya entregado hace meses;
  - leer ese código en la sesión de la segunda relación recibe la caja de la primera;
  - un código propio igual a la referencia de otro envío de la misma relación (código `MULTI` en una fila, referencia
    `MULTI` en otra) tapa la referencia: leer `MULTI` recibe la caja equivocada sin aviso.
- ME-01 confirmado: en una relación con la referencia `R` de 2 bultos `CAJA-1;CAJA-2`, leer `R` recibe `CAJA-1` y leer
  después `CAJA-2` completa 2 de 2 aunque `CAJA-1` no llegó.
- ME-03 confirmado: la primera RECEPCION_ESCANEO calcula la llegada con `hora_dispositivo`; un PC de bodega con la fecha
  adelantada corre el plazo de entrega y puede elegir otro contrato (ADR-021).
- La fase no agrega estados ni filas a la matriz (D-10 de 2.3) y no puede cambiar el buscador general de R10.

## Decisión
1. **Unicidad por envío (D-01).** La migración 0018 cambia `unique (cuenta_id, codigo)` por `unique (envio_id, codigo)`
   en `app.bultos` y deja un índice `(cuenta_id, codigo)` para la búsqueda. Una cuenta puede volver a anunciar un rótulo
   genérico en otro envío; dentro de un envío cada código sigue siendo único.
2. **Archivo sin códigos repetidos (D-02).** La plantilla de relación rechaza con `CODIGO_EN_OTRA_FILA` un código de
   bulto que se repite en otra fila del archivo o que es igual a la referencia de otra fila. El código sintético de un
   bulto igual a la referencia de su propia fila es válido. `CODIGO_DE_OTRO_ENVIO` recibe texto en la consola.
3. **Identificación propia de la recepción (D-03).** La recepción identifica cada lectura con su propia función, en este
   orden:
   - primero la relación de la sesión, aunque el bulto ya esté recibido: así un daño o una doble lectura caen en el
     bulto correcto en lugar de buscar un homónimo en otra relación;
   - luego las otras relaciones de la cuenta en `ABIERTA`, `EN_RECEPCION` o `CERRADA` (D-07 y punto 4 de ADR-024);
   - en cada nivel, el bulto antes que el envío (un código propio no tapa una referencia ni al revés);
   - un código por recibir en varias relaciones responde AMBIGUO con `relacion_id` y `fecha_anunciada` por candidato,
     para que la consola enlace a la relación que corresponde.
   `resolver_referencia` (R10) no cambia: sigue siendo el buscador general del escáner y de la consola.
4. **Leer el rótulo de la caja (D-05).** Si el envío tiene bultos con código propio, leer su referencia o su guía LUCG
   responde `LEER_CODIGO_BULTO`: no registra eventos y la consola pide leer el rótulo de cada caja. Aplica también con
   un solo bulto. Los envíos sin códigos propios siguen con D-05 de 2.3 (cada lectura de la referencia recibe un bulto
   pendiente).
5. **Plazo con la hora del servidor (D-06).** En RECEPCION_ESCANEO la llegada es la `hora_servidor` del evento: con ella
   se calcula `fecha_limite` y se elige el contrato vigente en esa fecha en America/Bogota (ADR-021). La
   `hora_dispositivo` se sigue guardando en el evento (regla 7). IMILE_LLEGADA no cambia: usa el Scan Time del archivo.
   Enmienda el punto 11 de ADR-024.
6. **Comentario de la columna.** La 0018 corrige el comentario de `relacion_bultos.codigo_propio` para que describa la
   regla nueva (el bulto se recibe solo leyendo su propio código).

## Alternativas descartadas
- **Índice único parcial «solo bultos vigentes»:** no cubre un rótulo reutilizado mientras la caja anterior sigue en
  bodega, y una CORRECCION que devuelve un bulto a vigente podría violarlo.
- **Cambiar `resolver_referencia` para todos:** rompe R10 (el buscador general por referencia, guía o código).
- **Preferir «por recibir» sobre la relación de la sesión:** desvía daños y dobles lecturas hacia un homónimo de otra
  relación.
- **Listar en `LEER_CODIGO_BULTO` los códigos pendientes:** reintroduce ME-01 (el operador lee el código de la pantalla
  en lugar del de la caja).
- **Hora del servidor para toda llegada:** correría también IMILE_LLEGADA, cuyo Scan Time del archivo es la hora real.
- **Acotar el desfase del reloj del dispositivo:** fuera de alcance; con la hora del servidor ya no afecta el plazo.

## Consecuencias
+ Las cuentas pueden usar rótulos genéricos y reutilizarlos entre relaciones.
+ El plazo de entrega y el contrato no se pueden manipular desde el navegador.
+ Nadie recibe una caja que no llegó por leer la referencia del envío.
− Los escaneos operativos futuros que usen `resolver_referencia` (clasificación en 2.5, ruta en 3.1) verán AMBIGUO para
  rótulos genéricos vigentes repetidos; la salida es la etiqueta LUCG de 2.4.
− Un homónimo de otra relación leído desde la sesión que ya recibió ese código da YA_RECIBIDO; para recibirlo hay que
  abrir la otra relación (supuesto A4 de RESEARCH).

### Riesgos
- **Un único homónimo por recibir fuera de la sesión se recibe en la otra relación (WR-03 de `02.3.1-REVIEW.md`).**
  Con rótulos genéricos, si la sesión no anunció el código y en toda la cuenta hay un solo bulto por recibir con ese
  rótulo, la lectura lo recibe en su relación (RECIBIDO_OTRA_RELACION), aunque la caja física sea otra (de más, o de
  otro envío de la cuenta). La caja real de esa relación, al leerse después en su sesión, da YA_RECIBIDO y no admite
  sobrante: queda un bulto «recibido» que no está en bodega y una caja sin registro. Se mantiene D-03 tal cual
  (decisión del desarrollador); el comportamiento queda fijado por
  `test_un_solo_homonimo_por_recibir_fuera_de_la_sesion_se_recibe_en_su_relacion`.
  Mitigación: leer cada caja desde la sesión de la relación que la anunció (la consola enlaza a ella cuando el
  resultado es de otra relación) y, desde la fase 2.4, la etiqueta LUCG de cada bulto, que es única.

**Enmendada por ADR-027** (fase 2.4): la etiqueta LUCG `guía-posición` se identifica antes del orden de esta decisión.
