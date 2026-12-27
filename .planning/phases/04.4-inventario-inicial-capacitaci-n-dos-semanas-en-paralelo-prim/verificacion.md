# Verificación de la fase 4.4: inventario inicial, capacitación y operación en paralelo

Solo ids técnicos, conteos, códigos y estados.

## Comprobaciones tempranas

2026-12-26, plan 04.4-03. Todo contra dev (A4 es de la organización de Sentry; la segunda mitad de P2, contra el stack
local). La única escritura fue la de P1, dentro de una transacción revertida. Prod no se consultó.

| Supuesto | Resultado | Evidencia | Salida si falla |
|----------|-----------|-----------|-----------------|
| A1 `postgres` de dev puede crear el rol de copias | **Sí** (probado creando el rol y leído en el catálogo) | P1: `create role … login bypassrls` y `grant pg_read_all_data` funcionaron; dentro de la transacción `rolcanlogin`, `rolbypassrls` y la pertenencia salieron verdaderas. MCP, 2026-12-26: `rolbypassrls`, `rolcreaterole` y `admin_option` verdaderos | No aplica en dev. Si en prod fallara: rol sin BYPASSRLS y volcado con `postgres`, riesgo en ADR-039 |
| A2 versión de Postgres de dev | **17.12**: sirve la imagen `postgres:17` | MCP, 2026-12-26. Prod no se consulta: la versión se anota para el runbook | Si no es 17, cambiar la imagen del plan 05 |
| A3 Railway llega a la base y a los archivos | **Conecta**, con evidencia indirecta. `railway ssh` respondió `Unauthorized` con el token de proyecto: no hay conexión ni código HTTP tomados desde el contenedor | Run `52009152395` (Despliegue a dev, job `e2e / verificar`): `importaciones-api.spec.ts:36` pasó, el worker de dev dejó la importación COMPLETADA, y para eso lee la base y descarga el original de Storage (`conectores/imile/servicio.py:501`). No prueba el endpoint S3 | Copias desde otro proveedor |
| A4 monitor de Sentry Crons libre | **Libre**: 0 monitores en la organización | API de monitores de la organización: HTTP 200, lista vacía. Documentación de Sentry: cada plan incluye 1 monitor de cron; los adicionales exigen plan de pago. No se probó dev y prod como entornos de un mismo monitor | healthchecks.io o pagar un segundo monitor (USD 0,78 al mes) |
| P1 escritura en dev para poner la contraseña del rol | **agente** | `psql` de `postgres:17-alpine` por el pooler de sesión con `lucg-dev-postgres`, contraseña como verificador SCRAM ya calculado, `rollback`; después, en la misma sesión, 0 roles con ese nombre; el MCP lo confirma (0). No se probó iniciar sesión con el rol | Persona: el plan 28 la pide en su punto de control |
| P2 clave propia de Storage para las copias | **Posible con una clave `sb_secret_` nueva** (probado en local). La clave actual de dev es **JWT** y no sirve sola en `apikey` | Dev, con las variables del worker leídas por `railway run` desde esta Mac: con `apikey` y `Authorization` 200; solo `apikey` 400. Local, clave secreta de `supabase status`, solo `apikey`: 200. No se creó ni probó una `sb_secret_` en dev | Clave de la API por referencia, con el riesgo de ADR-039 §7 |
| P3 configuración viva de Railway y crear el servicio | `api` y `worker` de dev: `cronSchedule` nulo, `restartPolicyType` `ON_FAILURE`, máximo 10 reintentos. **Crear un servicio: hará falta el panel** | `railway api` con el token de proyecto. Hay sesión de cuenta del CLI (`whoami` responde), pero no ve el proyecto de LUCG; el token de cuenta `railway-lucg` responde no autorizado. No se probó crear con el token de proyecto: dejaría algo creado | El plan 09 pide a una persona crear el servicio en el panel |

### SQL que corrió el orquestador (MCP de dev, solo lectura, 2026-12-26)

```sql
-- A1: los tres deben ser verdaderos
select r.rolbypassrls, r.rolcreaterole,
       exists (select 1 from pg_auth_members m
                where m.roleid = 'pg_read_all_data'::regrole and m.member = r.oid and m.admin_option) as admin_option
  from pg_roles r where r.rolname = 'postgres';

-- A2
show server_version;

-- P1: debe dar 0
select count(*) from pg_roles where rolname like 'zz\_prueba\_%';
```

## Servicio de copias en dev

2026-12-26, plan 04.4-09. Solo dev. **Incompleto:** faltan la clave propia y dos variables por referencia.

| Qué | Estado |
|-----|--------|
| Servicio `respaldo` en Railway dev | **Creado** con el token de proyecto (`railway add --service respaldo`), al contrario de lo previsto en P3. El comando terminó con «Project not found» y código 1, pero la lectura posterior muestra el servicio |
| Reinicio | `NEVER`, leído del servicio vivo |
| Región | `us-east4-eqdc4a` con 1 réplica, la del `worker`, leída de la configuración del entorno |
| Horario | Ninguno (`cronSchedule` nulo) |
| Despliegue | Ninguno. `RESPALDO_ACTIVO` no se creó |
| Variables puestas | `AMBIENTE`, `COPIAR_BASE`, `COPIAR_ARCHIVOS`, `DESTINO` (con `--skip-deploys`), leídos sus nombres |
| `SUPABASE_URL` y `SENTRY_DSN` por referencia a `api` | **Pendientes:** la guardia de Bash negó el comando que llevaba las referencias; no se intentó por otra vía |
| `SUPABASE_SERVICE_KEY` | **Pendiente.** No se creó la clave `respaldo`: no hay credencial de la API de administración documentada para el agente. No se usó la de la API |
| Presencia del servicio en el entorno prod de Railway | No comprobada: el token es de dev |
