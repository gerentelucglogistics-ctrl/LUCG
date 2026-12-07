# Cobertura de API externa — Fase 1.5 Consola

Superficie: Supabase Auth (Admin API y cliente supabase-js) y Supabase Management API, usadas por la provisión de
usuarios (D-15 a D-18) y la cuenta IMILE de arranque (resolución 1 del orquestador).

| Endpoint / método | Decisión | Plan | Motivo |
|---|---|---|---|
| `POST /auth/v1/invite` | INTEGRATE | 01.5-08, 01.5-10 | Alta de usuarios de prod con correo de invitación (registro cerrado, D-19 de 0.1) |
| `GET /auth/v1/admin/users` (listar / buscar por correo) | INTEGRATE | 01.5-08 | Idempotencia: no invitar dos veces |
| `PUT /auth/v1/admin/users/{id}` (app_metadata, user_metadata) | INTEGRATE | 01.5-08 | Fijar `org_tipo=lucg`, rol y nombre; la migración 0010 sincroniza `app.usuarios` |
| `POST /auth/v1/admin/users` (sin clave) | INTEGRATE | 01.5-08 | Solo local/dev y usuario e2e (`enlace=no`) |
| `POST /auth/v1/recover` | INTEGRATE | 01.5-08 | Reenviar el enlace a un usuario ya existente que no fijó clave |
| supabase-js `auth.updateUser({password})` | INTEGRATE | 01.5-08 | Pantalla `/clave` tras el enlace |
| supabase-js `auth.signOut` | INTEGRATE | 01.5-04 | Salir desde el marco de la consola |
| Management API `POST /v1/projects/{ref}/database/query` (vía `supabase db query --remote`) | INTEGRATE | 01.5-10 | Modo cuenta-imile: SQL idempotente sin exponer la cadena de conexión |
| Management API `GET/PATCH /v1/projects/{ref}/config/auth` (`uri_allow_list`) | INTEGRATE (solo dev) | 01.5-14 | Agregar `/clave` a las redirecciones de dev |
| `POST /auth/v1/admin/generate_link` | OPT-OUT | — | Devuelve el enlace en la respuesta: sin canal privado para entregarlo, filtraría una credencial en logs |
| `DELETE /auth/v1/admin/users/{id}` | OPT-OUT | — | Gestión de usuarios en la consola es de 2.1; la baja se hace desactivando en `app.usuarios` |
| MFA (`/auth/v1/factors`) | OPT-OUT | — | No requerido aún; se revisa en 2.1 |
| `PATCH /v1/projects/{ref}/config/auth` en prod (SMTP, redirecciones) | OPT-OUT | — | El agente no toca prod (regla 9); paso humano en `docs/runbooks/arranque-prod.md` (resolución 2) |
| supabase-js `auth.resetPasswordForEmail` (autoservicio) | OPT-OUT | — | Sin autoservicio por ahora; el workflow reenvía la recuperación |

## Assumption-delta

`gsd_run query assumption-delta scan 1.5 --json` → `detected: false`. Decisión: sin cambios a los supuestos A1-A5 de
RESEARCH; se registran con su resultado en `verificacion.md` (plan 16).
