# ADR-019: Provisión de usuarios internos antes de 2.1
**Estado:** Aceptado · **Fecha:** 2026-12-07 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- La fase 1.5 abre la consola en prod para jaras97 y los coordinadores de LUCG (D-16). La gestión de usuarios con
  pantallas es de 2.1; hasta entonces hace falta una vía segura para darles acceso (D-15).
- El registro público está cerrado (D-19 de 0.1): un usuario solo existe si lo crea la clave de servicio.
- El cierre de periodo valida al actor contra `app.usuarios` con rol coordinador o superadministrador (R14, plan 05 de
  1.5, ADR-016 punto 7). En dev la única fila era manual (superadministrador e2e de 1.4); los demás usuarios e2e no
  tenían fila (D-18).
- Regla 9: el agente no administra prod ni crea usuarios reales; la provisión en prod la aprueba jaras97.
- D-15: nunca se entrega ni se imprime una clave en texto, un enlace de invitación ni el correo del usuario.

## Decisión
1. **Un trigger es el servicio único de dev y prod.** La migración 0010 crea `app.sincronizar_usuario()` y el trigger
   `t_sincronizar_usuario` (`after insert or update of raw_app_meta_data on auth.users`). Si
   `app_metadata.org_tipo = 'lucg'`, hace upsert en `app.usuarios`: roles desde `app_metadata.roles` (solo si es un
   arreglo), nombre desde `user_metadata.nombre` o la parte local del correo, estado `ACTIVO` y `cuenta_id` nulo. En
   conflicto solo actualiza `roles`: el nombre y el estado (por ejemplo `INACTIVO`) se conservan para 2.1. Los usuarios
   de cuenta (`org_tipo = 'cuenta'`) se ignoran hasta 2.1. La migración rellena las filas de los usuarios internos que ya
   existían y conserva la fila manual de 1.4.
2. **La función es defensiva.** `security definer` con `search_path = ''` y nombres calificados; todo el cuerpo va en un
   bloque `exception when others then raise warning` y siempre `return new`, para que un error nunca bloquee un alta,
   una invitación ni un inicio de sesión. Sin ejecución para `public`, `anon` ni `authenticated`. Solo la clave de
   servicio escribe `app_metadata`: un usuario no puede darse roles.
3. **`scripts/provisionar-usuario.sh <dev|prod|local> <superadministrador|coordinador>`** es idempotente sobre la Admin
   API de Supabase. Lee el correo de `PROVISION_CORREO` (nunca como argumento). Si el usuario no existe, lo invita
   (`POST /auth/v1/invite` con `redirect_to` a `/clave`) y le asigna el rol en `app_metadata`; si existe, actualiza el
   rol y manda recuperación (`POST /auth/v1/recover`). Con `PROVISION_ENLACE=no` no manda correo. Nunca imprime el
   correo, el id ni enlaces, nunca usa ni pide clave. Si el correo integrado de Supabase no puede enviar a la dirección
   (`email_address_not_authorized`), termina con código 3 y pide configurar SMTP.
4. **La clave la fija el usuario en `/clave`** con la sesión del enlace (`supabase.auth.updateUser({ password })`).
5. `scripts/sembrar-usuario-e2e.sh` (solo dev y local) pone `user_metadata.nombre`; su fila la crea el mismo trigger.

## Consecuencias
- Un trigger en `auth.users` corre en cada alta y cada cambio de metadatos; quitarlo o cambiarlo es otra migración.
- La provisión en prod depende de que el correo llegue: con el servicio integrado de Supabase solo llega a miembros del
  equipo. El paso humano probable es configurar SMTP propio en prod (runbook del plan 10).

## Pendiente (plan 10)
- Workflow `.github/workflows/usuarios.yml` (`workflow_dispatch`, entorno dev o prod, correo enmascarado) que corre el
  script; en prod lo dispara y aprueba jaras97.
- Modo `cuenta-imile` para usuarios de la cuenta IMILE.
- Decisión sobre la guardia del agente (`guardia_prod.py`): permitir disparar el workflow solo con `entorno=dev`.
- Enmienda explícita de la regla de `deploy-prod.yml` («No crear otros jobs con environment: prod»), porque el workflow
  de usuarios usa el entorno `prod` con revisor jaras97.
