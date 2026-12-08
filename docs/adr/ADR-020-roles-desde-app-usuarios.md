# ADR-020: Roles, organización y estado desde app.usuarios
**Estado:** Aceptado · **Fecha:** 2026-12-09 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- D-01: hasta 2.1 la API tomaba roles y organización de `app_metadata` del JWT. Ese token de Supabase dura 3600 s y no
  refleja bajas ni cambios de rol hasta que vence.
- D-04: los permisos hay que probarlos de forma explícita, sin atajos implícitos.
- D-18: el trigger `t_sincronizar_usuario` (ADR-019, migración 0010) pisaba roles al actualizar `app_metadata`, lo que choca con
  la gestión de usuarios desde la consola.

## Decisión
1. **La fuente de roles, organización y estado es `app.usuarios`.** El JWT solo aporta `sub`.
2. **La API lee la fila en cada petición con `app.usuario_sesion(uuid)`**, función `security definer` con `search_path = ''`
   que devuelve `org_tipo`, `cuenta_id`, `roles`, `estado` y `estado_cuenta`; solo `lucg_api` la ejecuta. Sin caché entre
   peticiones (la caché por petición de FastAPI basta; una caché con TTL rompería D-01 con varias réplicas). Sin fila: 401;
   usuario o cuenta INACTIVOS: 403.
3. **`app.set_contexto` lleva `usuario_id`** (cuarto parámetro opcional) y `app.usuario_id()` lo expone a las políticas RLS.
4. **Permisos por matriz en código** (`app/core/permisos.py`), documentada en `docs/dominio/permisos.md` y probada (D-04), sin
   atajo de superadministrador.
5. **Catálogo `app.roles` por migración** (ADR-010) con ámbito (`lucg` o `cuenta`) y un trigger en `app.usuarios` que rechaza
   roles inexistentes, inactivos o de otro ámbito (D-02). Un trigger adicional impide dejar la base sin superadministrador
   activo (D-16).
   - 5b. **`app.auditoria` es de solo escritura para contextos de cuenta** (política `cuenta_inserta`, sin lectura): el
     registro lo consulta LUCG. Si el portal (5.2) necesita mostrarlo, su fase agrega la política y la prueba de RLS
     completa. `app.idempotencia` es propia de cada cuenta (`cuenta_propia`).
6. **D-18: `t_sincronizar_usuario` solo crea filas que faltan** (`on conflict (id) do nothing`); nunca pisa roles ni estado.
   `app_metadata` es histórico y no autoriza. Acepta `org_tipo = 'cuenta'` con `org_id` de una cuenta existente solo para el
   arranque e2e, y sigue sin bloquear Auth (errores como warning). `usuarios.yml` y `scripts/provisionar-usuario.sh` quedan
   solo para el arranque (paso 0 `cuenta-imile` y primer superadministrador de prod); el resto se hace en la consola.
7. Los 5 catálogos de 0001 pasan a tener RLS (lectura con contexto lucg o cuenta, escritura interna) y el administrador de
   cuenta solo crea o edita usuarios `operador` y `consulta` de su propia cuenta.

## Consecuencias
- Las bajas y cambios de rol valen en la siguiente petición.
- `scripts/provisionar-usuario.sh` sobre un usuario existente ya no cambia sus roles: eso se hace en la consola.
- Las pruebas que sembraban usuarios con roles de otro ámbito deben usar roles del catálogo.
