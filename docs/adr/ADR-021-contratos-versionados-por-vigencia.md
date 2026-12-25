# ADR-021: Contratos versionados por vigencia
**Estado:** Aceptado · **Fecha:** 2026-12-09 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- Fase 2.1 (D-07 a D-10, R02): las reglas de una cuenta (plazo, intentos, multa, evidencias, receptores, evento
  facturable, controles de calidad) viven en `app.contratos.reglas`. Hoy un `UPDATE` las cambia en el sitio y mueve en
  silencio los plazos, multas y cierres ya calculados.
- La migración 0012 (plan 05) endurece `app.contratos`; el esquema `ReglasContrato` (plan 23) valida su contenido.
- Dev y prod ya tienen contratos creados con el seed y con `scripts/provisionar-cuenta-imile.sh`.

## Decisión
1. **Cambiar una regla = contrato nuevo** (D-07). Un contrato nunca se edita para cambiar sus reglas.
2. **Garantías en la base** (D-08): restricción de exclusión `gist` (una cuenta no tiene dos contratos que se
   traslapen), constraint trigger diferido que exige cadena sin huecos, trigger de inmutabilidad y `revoke delete`.
   En un contrato vigente o cerrado solo cambia `vigente_hasta`: cerrarlo (nulo → fecha >= hoy Bogotá - 1) o
   re-cerrarlo mientras su siguiente no haya empezado (fecha >= hoy → otra >= hoy - 1). El re-cierre es lo que
   necesita mover el `vigente_desde` de un contrato programado.
3. **Cadena en el servicio.** El cierre del anterior con D - 1 y la inserción del nuevo ocurren en el servicio bajo
   `select ... for update` de la cuenta. Al mover un contrato programado, el servicio ordena los dos `UPDATE` para no
   traslapar en ningún momento.
4. **Nada retroactivo** (A5, pregunta abierta 2 de RESEARCH, adoptada). El primer contrato de una cuenta empieza hoy en
   Bogotá; un contrato nuevo sobre una cuenta que ya tiene contrato empieza como pronto mañana (422
   `CONTRATO_RETROACTIVO`). Los envíos que ya llegaron hoy tomaron el contrato anterior y las lecturas «al día»
   (cierre, multa al corte) no deben ver el nuevo. La base lo exige también (revisión de 2.1, WR-03):
   `t_contratos_inmutables` rechaza en INSERT un contrato que no es el primero de su cuenta y empieza antes de hoy, y
   en UPDATE llevar un contrato futuro al pasado o cambiarle cuenta, id o `creado_en`. Solo las fábricas de pruebas
   escriben historia pasada, con `set_config('app.contratos_historia', 'on', true)`; una prueba impide usarlo en la API.
   **Reanudación** (WR-02): si el último contrato de una cuenta ya terminó antes de hoy sin siguiente (dato heredado;
   la API nunca cierra un contrato sin crear el siguiente), la cuenta no tiene contrato hoy y la continuidad exigiría
   un contrato retroactivo. El nuevo empieza desde hoy (o después) y `t_contratos_sin_huecos` admite ese único hueco:
   el anterior terminó antes del día en que se creó el nuevo (`creado_en` en Bogotá) y el nuevo no empieza antes de
   ese día, así que el hueco queda entero en el pasado. Cualquier otro hueco sigue prohibido (D-08).
5. **Contrato de la fecha de llegada** (D-09, pregunta 7). Un envío usa el contrato vigente en su fecha de llegada
   (Bogotá); si no hay contrato en esa fecha (llegada anterior al primer contrato) usa el vigente hoy, que es el
   comportamiento actual. Tiene prueba.
6. **`clausula_transmision` en `app.cuentas`** (pregunta 5), no en aceptaciones: la cláusula se firma fuera de la
   plataforma y no la acepta un usuario. Se edita con auditoría por `cuentas.editar`.
7. **`ReglasContrato` es la única validación** (D-10): `extra="forbid"`, tipos estrictos, rangos con nombre
   [ASSUMED] (A1) y `controles_calidad` validado con `umbrales_efectivos` (una sola fuente). `FormatoReporte` valida
   `formato_reporte` con una plantilla [ASSUMED] (A9). El default de la columna, el seed y el script de provisión
   pasan el esquema (prueba). La lista de claves de 0012 se compara por prueba con el esquema.
8. **Contratos existentes de dev y prod** (D-10). 0012 normaliza sola (estado de cuenta, cadenas con la regla de D-07)
   y avisa con `raise warning` de solo conteos, incluidos los contratos con claves fuera del esquema. Nadie edita
   prod a mano: si un aviso trae un conteo mayor que 0, la corrección es una migración de datos en una fase
   siguiente. 0012 solo aborta en dos casos, imposibles de normalizar sin borrar ni inventar fechas, ambos con un
   `raise exception` que solo trae conteos: dos contratos de una cuenta con el mismo inicio, y contratos con
   `vigente_hasta < vigente_desde` (sin el conteo previo, `contratos_vigencia_valida` haría fallar la migración en
   prod sin contexto). El plan 19 los comprueba en dev antes del ciclo.
9. **Corrección de datos de contratos en vigor** (migración 0014 de dev del plan 19, o la de una fase siguiente para
   prod). `t_contratos_inmutables` rechaza el `UPDATE` de `reglas` y `formato_reporte` de un contrato vigente o
   cerrado también como `postgres`. Camino por defecto: **versionar**, es decir, cerrar el vigente en hoy Bogotá - 1
   e insertar en la misma migración un contrato desde hoy con las reglas corregidas, los mismos datos legales y el
   `vigente_hasta` del anterior. Los contratos futuros sí se corrigen con `UPDATE`; nunca se corrige con `UPDATE` un
   contrato en vigor. Último recurso, solo si versionar no alcanza (contrato cerrado en el pasado cuyas reglas se
   leen en un corte): `disable trigger` + `UPDATE` mínimo + `enable trigger` dentro de la transacción de la
   migración, justificado y con una prueba que demuestre que el trigger queda habilitado y sigue rechazando.

## Enmienda (2026-12-25, fase 4.2, ADR-036)
`formato_reporte` admite la clave `envio_diario` (booleana, apagada por defecto), que enciende el reporte diario por
cuenta y, como toda regla, cambia con un contrato nuevo. `evento_facturable` ya no admite DEVUELTO_REMITENTE en
contratos nuevos ni editados; los guardados con ese valor se leen y un devuelto nunca suma. La migración 0012 no se
edita. Ver [ADR-036](ADR-036-reporte-diario-y-lista-de-facturables.md) §2 y §9.

## Consecuencias
- Las pruebas modelan un cambio de reglas como un contrato nuevo (`versionar_reglas`).
- La única prueba que desactiva `t_contratos_inmutables` (aparte de las de normalización de 0012) es la del relleno
  histórico de 0007, dentro de un savepoint de su transacción revertida para simular el mundo previo a 0012, y afirma
  después que `pg_trigger.tgenabled = 'O'`. El `UPDATE` sin cambios se compara como texto (3 → 3.0 es un cambio).
- Los rangos de `ReglasContrato` son supuestos: si un contrato legítimo se rechaza, se ajusta la constante.
- Un cambio de reglas toma efecto al día siguiente como pronto; LUCG que necesite uno para hoy exige revisar este ADR
  (A5) y documentar el efecto sobre los envíos del día.
