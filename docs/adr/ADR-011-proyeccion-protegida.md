# ADR-011: Proyección protegida por la base y eventos inmutables para todos los roles
**Estado:** Aceptada · amplía ADR-004 · **Fecha:** 2026-12-04 · **Deciden:** desarrollador principal

## Contexto
ADR-004 fija que el estado de un envío se deriva de `app.eventos` y se guarda desnormalizado en `app.envios`
(regla 3 de CLAUDE.md: «el estado se deriva, nunca se escribe a mano»). Hasta 1.1 eso solo lo garantizaba la
disciplina del código: cualquier `UPDATE app.envios set estado_operativo = ...` desde SQL u otro módulo pasaba. Además,
el `revoke update, delete on app.eventos` de 0001 solo cubre a `lucg_api`; `postgres` y `service_role` podían editar la
historia en dev y prod. D-02 de la fase 1.1 pide que la base rechace los cambios de proyección sin evento.

## Decisión
- La proyección se sigue calculando en Python (`modules/envios`, función pura `aplicar`), y la migración 0004 agrega los
  triggers `t_envios_proyeccion` y `t_bultos_proyeccion` (`before insert or update`).
- `registrar_evento` inserta el evento y anuncia su id en el GUC transaccional `app.evento_en_curso`
  (`set_config(..., true)`) antes de escribir la proyección. El trigger permite el cambio de las columnas protegidas
  (`estado_operativo`, `custodia_tipo`, `custodia_id`, `estado_recaudo`, `estado_facturacion`, `marcas`; en bultos
  `estado`, `custodia_tipo`, `custodia_id`) solo si ese evento es el **más reciente** del envío
  (`order by hora_servidor desc, id desc`) y es **de la transacción en curso** (`hora_servidor >= now()`, que es el
  inicio de la transacción). Así no sirve reusar un evento viejo ni el de otro envío.
- No se compara `xmin` del evento con el xid actual: los SAVEPOINT (`begin_nested` de `registrar_evento` y de las
  pruebas) insertan con un subxid distinto y la comparación fallaría con escrituras legítimas.
- Un INSERT de envío o bulto solo admite la proyección inicial (GUIA_CREADA, REMITENTE, sin custodio, NO_FACTURABLE,
  sin marcas; recaudo NO_APLICA o PENDIENTE según `monto_recaudo`).
- Las funciones no son `security definer`: el dueño (`postgres`) tiene BYPASSRLS y obligaría a revalidar la cuenta a
  mano. Corren como invocador; sin contexto interno no ven el evento y fallan cerrado.
- `marcas` se protege aunque D-02 no la nombre: es parte de la proyección (D-01) y la prueba de propiedades la compara.
  Las marcas de calidad de 1.2 van en el payload del evento.
- `t_eventos_inmutables` (`before update or delete on app.eventos`) rechaza la edición de la historia para cualquier
  rol, incluidos `postgres` y `service_role`. Las correcciones son eventos `CORRECCION`.

## Consecuencias
+ La regla 3 se cumple en la base, también para conexiones privilegiadas; un error de otro módulo o un SQL manual en
  dev falla en vez de corromper la proyección. + La historia de eventos es defendible ante aliados y reclamos.
− Las pruebas no pueden borrar eventos: limpian con el rollback de la transacción externa o con `supabase db reset`
(TRUNCATE sigue funcionando porque los triggers de fila no se disparan). − Un arreglo de datos en dev o prod también
tiene que pasar por un evento `CORRECCION`. − Cada cambio de proyección hace una consulta más sobre
`app.eventos (envio_id, hora_servidor)`, que ya tiene índice.

## Aclaración (2026-12-08)
Desde ADR-023 los bultos tienen su propia proyección; el mecanismo del trigger no cambia.
