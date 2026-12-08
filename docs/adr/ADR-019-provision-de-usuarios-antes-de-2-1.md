# ADR-019: Provisión de usuarios internos antes de 2.1
**Estado:** Aceptado · **Fecha:** 2026-12-07 · **Deciden:** desarrollador principal (en nombre de LUCG)
**Enmendado por ADR-020** (puntos de trigger y `app_metadata`: el trigger solo crea filas que faltan y `app_metadata` ya no autoriza).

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
6. **Workflow `.github/workflows/usuarios.yml`** (`workflow_dispatch`, plan 10 de 1.5): un solo job `provisionar` con
   `environment: ${{ inputs.entorno }}` y `permissions: contents: read`. En prod lo dispara jaras97 **desde `main`**
   después de `just promover-prod` y lo aprueba en el entorno `prod`; el paso de validación rechaza prod desde otra rama.
   El primer paso enmascara el correo y el operador con `::add-mask::`; las entradas llegan a los scripts solo por `env`
   (nunca `${{ }}` dentro de un `run`); cada secreto va solo en el paso que lo usa; nunca se usa `generate_link`.
   - Modo `usuario`: corre `provisionar-usuario.sh` con `URL_CLAVE` = `vars.URL_WEB_PROD` o `vars.URL_WEB_DEV` + `/clave`.
     `usuario_e2e` (solo dev) usa el secreto `E2E_USER_ADMIN` en vez del correo; no se aceptan los dos juntos.
   - Modo `cuenta-imile` (**paso 0 del arranque**): `scripts/provisionar-cuenta-imile.sh` crea de forma idempotente la
     cuenta ALIADO «IMILE» y su contrato SUBCONTRATISTA vigente con las reglas por defecto G-02 (plazo 2, `fin_de_dia`,
     multa y flete nulos) y el operador responsable (razón social y NIT validados con listas blancas) por
     `supabase db query --remote` (CLI 3.5.0, Management API). Sin esa cuenta, la consola de prod no carga nada
     (`CuentaSinContrato`).
7. **Guardia del agente: opción A, elegida por jaras97 el 2026-12-07.** `guardia_prod.py` permite
   `gh workflow run usuarios.yml` (o `usuarios`) solo sin `--json`, con al menos un `entorno=` y todos iguales a `dev`
   (más estricta que la regla de `migrate.yml`, que acepta el entorno por defecto). Siguen bloqueados `entorno=prod` con
   `-f`, `-F` o `--field`, la mezcla dev/prod, sin entorno, por id numérico y `gh api …/dispatches`
   (`scripts/tests/guardia.test.sh`). El agente nunca dispara con `entorno=prod` ni lee secretos o variables de prod.

## Consecuencias
- Un trigger en `auth.users` corre en cada alta y cada cambio de metadatos; quitarlo o cambiarlo es otra migración.
- **Enmienda de `deploy-prod.yml`**: su regla pasa a «No crear otros jobs con environment: prod salvo usuarios.yml
  (ADR-019) ni entornos sin revisores con secretos de prod.». Es un segundo job con secretos de prod; lo mitigan el mismo
  revisor (jaras97), `contents: read`, los secretos por paso y la rama `main`.
- El correo y los datos del operador son entradas de `workflow_dispatch` visibles a quien lee Actions (aceptado,
  T-01.5-42): no son secretos y no se guardan en el repositorio. `::add-mask::` los oculta en los logs de los pasos, pero
  la cabecera `env` del primer paso puede mostrar el correo una vez antes de que la máscara aplique (también aceptado
  dentro de T-01.5-42).
- **SMTP**: el correo integrado de Supabase solo envía a miembros del equipo (A3). Sin SMTP propio en prod, las
  invitaciones a coordinadores terminan con código 3. Configurar SMTP propio y agregar `<web prod>/clave` a las Redirect
  URLs de Auth de prod es un paso humano (runbook `arranque-prod.md`).
- `SUPABASE_SECRET_KEY` y `SUPABASE_ACCESS_TOKEN` en el entorno prod no se pudieron verificar (A2: la guardia bloquea leer
  secretos de prod): jaras97 los verifica antes del paso 0.
- La prueba en dev la corre el agente en el plan 16 de 1.5 (opción A).
- 2.1 reemplaza este workflow por la gestión de usuarios en la consola.
