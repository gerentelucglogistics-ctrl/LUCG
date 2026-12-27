# Runbook: restauración de la base y los archivos

Dos cosas distintas: el **ensayo** (en el equipo de una persona, no toca ningún ambiente) y la **restauración real** (después
de un daño). Las copias se explican en [`copias.md`](copias.md) (ADR-039).

**Todo lo que toca prod lo hace una persona.** El agente no restaura, no para servicios y no cambia variables de prod.
Aquí no se escriben claves, contraseñas ni hosts.

## De dónde sale cada copia

| Copia | De dónde sale | Qué trae |
|-------|---------------|----------|
| Base de prod | Bucket de Backblaze B2, `base/diaria/` (30 días) y `base/mensual/` (12 meses) | Esquemas `app`, `public`, `supabase_migrations`, `auth` y `storage` (de `storage`, la lista de archivos, no los archivos) |
| Archivos de prod | Mismo bucket, `archivos/` | Fotos, firmas, actas, reportes y Excel, en paquetes cifrados |
| Dev | Se prepara para cada ensayo: el servicio de dev escribe en una carpeta que se pierde al terminar y no copia archivos ([`copias.md`](copias.md), «Dev») | Lo que se haya copiado |
| Plan de pago de Supabase | Panel de Supabase › Backups | Solo la base. **No incluye los archivos**: esos siguen saliendo de `archivos/` |

La copia se baja con la cuenta de Backblaze de una persona, no con la llave del servicio (que no puede leer). Se abre con una
de las dos llaves privadas `age`. Los datos descargados son personales: se borran al terminar.

## Ensayo: `scripts/restaurar-ensayo.sh`

Levanta una base de Supabase aparte en el equipo, restaura la copia más reciente, sube los archivos, compara y la borra.

- **Quién:** la persona que custodia una llave (con una copia de prod); el agente, solo con copias de dev o locales.
- **Requisitos:** Docker en marcha, CLI de Supabase, `age`, `jq`, `uv` y `curl`; los puertos 57320 a 57322 y 57800 libres.

### Cómo

1. **Con red:** bajar la copia a una carpeta **fuera del repositorio**, con la misma forma del bucket (`base/diaria`,
   `base/mensual`, `archivos/`). Ni la ruta de la carpeta ni la de la llave pueden tener la palabra «prod».
2. **Con red:** dejar listas las imágenes de Docker (`supabase start` y luego `supabase stop` en el repositorio, una vez) y
   las dependencias de la API (`cd apps/api && uv sync --frozen`).
3. **Cortar la red antes de correrlo.** Mientras corre, Docker abre los puertos **57321 y 57322 a toda la red local**, con las
   claves locales por defecto, y la copia trae datos de personas. Crear una red de Docker atada a `127.0.0.1` no lo evita.
   **Apagar el Wi-Fi y desconectar el cable.** Si no se puede, hacerlo solo en una red de confianza.
4. En una terminal limpia (sin `.env.dev` ni otras variables con direcciones remotas: el script sale con 3), exportar **solo**
   `E2E_USER_ADMIN` y `E2E_PASS_ADMIN`, de un coordinador o superadministrador **que esté en la copia** (solo se usa contra
   la base del equipo):

   ```bash
   read -r E2E_USER_ADMIN; read -rs E2E_PASS_ADMIN; export E2E_USER_ADMIN E2E_PASS_ADMIN
   ./scripts/restaurar-ensayo.sh <carpeta> <llave privada age>
   ```

   `--sin-api` omite la prueba con la API y `--solo-base` omite los archivos; en un ensayo completo no se usan.
5. **Volver a conectar la red** solo cuando el script haya impreso «Tiempo total» y haya borrado la pila. Si dice
   `FALLÓ no se pudo borrar la pila`, borrarla antes de reconectar:
   `supabase stop --project-id lucg-restauracion --no-backup`.
6. Borrar la carpeta de la copia, cerrar la terminal y anotar el resultado abajo.

### Resultado

| Código | Significa |
|--------|-----------|
| 0 | «restauración: todo en ok» |
| 1 | Falló un paso o una comprobación |
| 2 | Argumentos mal puestos, o carpeta o llave dentro del repositorio |
| 3 | Destino no permitido: hay una dirección remota o la palabra «prod» en un argumento o una variable |

Comprueba filas por tabla, última migración, el permiso de `lucg_api` sobre `app`, el trigger `t_sincronizar_usuario`, RLS,
archivos (cantidad y tamaño), el ingreso, que un usuario nuevo quede en `app.usuarios` y que la API lea, incluido el cruce
diario.

Si falla un paso, sale `FALLÓ paso <nombre>` y, si fue de SQL, `código de Postgres: <código de cinco caracteres>`. El
mensaje de Postgres no se muestra porque trae filas. Si el paso es `auth` con `42703` o `42P01`, lo probable es que el
Supabase de origen tenga un esquema `auth` más nuevo: actualizar la CLI de Supabase y repetir.

## Restauración real en prod

**Se restaura siempre en un proyecto nuevo, nunca encima del dañado**: se conserva la evidencia y se puede comparar antes de
cambiar nada. Estos pasos **no se han probado contra un proyecto alojado**; el ensayado es el script, en local.

- **Quién:** jaras97, con el desarrollador. Coordinación avisa a la operación.
- **Cuándo:** si se puede esperar, fuera de 5:00 a 20:00. Es un incidente S1 ([`incidentes.md`](incidentes.md)).
- **Qué se pierde:** todo lo registrado en la base después de la copia (la diaria se hace hacia la 01:00 de Bogotá).

### 1. Detener

1. No aprobar ningún despliegue a prod mientras dure.
2. Railway › prod › servicio `respaldo` › Settings: quitar el Cron Schedule.
3. Railway › prod: detener **primero el `worker` y después la `api`** (Deployments › despliegue activo › ⋮ › Remove).

Los teléfonos no pierden lo que no han subido: lo guardan en su cola y lo suben cuando la API vuelva. Pedir a los
repartidores que **no borren la app ni sus datos**. Mientras tanto la consola no permite ni consultar.

### 2. Proyecto nuevo y copia

1. Crear un proyecto nuevo de Supabase (PostgreSQL 17). Si el plan no deja crear otro, resolverlo antes (plan de pago).
   **No borrar el dañado.**
2. Bajar la copia elegida y descifrarla en una carpeta fuera del repositorio:
   `age -d -i <llave privada> -o base.dump <fecha>.dump.age`.

### 3. Base

Con `psql` y `pg_restore` 17 o posteriores. La contraseña va en `PGPASSWORD`, no en el comando:

```bash
read -rs PGPASSWORD; export PGPASSWORD
NUEVA='postgresql://postgres.<ref>@<host del pooler de sesión>:5432/postgres?sslmode=require'

# Lo que pg_restore no crea: rol, extensiones y esquemas
psql "$NUEVA" -v ON_ERROR_STOP=1 -1 <<'SQL'
do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'lucg_api') then create role lucg_api login nobypassrls; end if;
end $$;
create extension if not exists pgcrypto with schema extensions;
create extension if not exists pg_trgm with schema public;
create extension if not exists btree_gist with schema extensions;
create schema if not exists app;
create schema if not exists supabase_migrations;
SQL
psql "$NUEVA" -v ON_ERROR_STOP=1 -1 -f supabase/migrations/*_0033_rol_respaldo.sql

# Datos y estructura, sin los permisos por defecto de supabase_admin (detienen la restauración)
pg_restore -l -n app -n public -n supabase_migrations base.dump | grep -v 'DEFAULT ACL.* supabase_admin' > lista
pg_restore -d "$NUEVA" --no-owner --exit-on-error --single-transaction -L lista base.dump

# Usuarios e identidades
{ echo "set session_replication_role = replica;"; pg_restore -f - --data-only -n auth -t users -t identities base.dump; } \
  | psql "$NUEVA" -q -v ON_ERROR_STOP=1 -1
```

### 4. Permiso, trigger y contraseñas

Sin estos dos primeros, la API no puede leer y los usuarios nuevos no aparecen; **se pierden sin ningún error**.

```bash
psql "$NUEVA" -c "grant usage on schema app to lucg_api;"
sed -n '/^drop trigger if exists t_sincronizar_usuario/,/execute function app.sincronizar_usuario();/p' \
  supabase/migrations/*_0011_roles_y_rls.sql | psql "$NUEVA" -v ON_ERROR_STOP=1 -1
```

El segundo comando crea el trigger `t_sincronizar_usuario` en `auth.users`. Después, en el SQL Editor del proyecto nuevo,
poner contraseña nueva a `lucg_api` y a `lucg_respaldo` (`alter role <rol> password '<generada>';`).

### 5. Archivos

Se suben **por la API de Storage, a la misma ruta**; nunca insertando filas en `storage.objects`. **Todavía no hay un comando
para un proyecto alojado** (el script solo admite el equipo local): el desarrollador lo prepara siguiendo `subir_archivos` en
`scripts/restaurar-ensayo.sh`:

1. Crear los buckets privados con los mismos límites
   (`pg_restore -f - --data-only -n storage -t buckets base.dump` los muestra).
2. Descifrar y desempaquetar los paquetes de cada clase en orden (fecha y número); después, de `rezagados/`, solo la versión
   que diga la copia de la base.
3. Subir cada archivo: `POST /storage/v1/object/<bucket>/<ruta>`, con la clave secreta del proyecto nuevo y `x-upsert: true`.
4. Revisar `archivos/<clase>/pendientes/`: esos archivos no están en la copia.

### 6. Comparar antes de cambiar nada

```sql
select count(*) from app.envios;
select count(*) from app.eventos;
select max(version) from supabase_migrations.schema_migrations;
select has_schema_privilege('lucg_api', 'app', 'usage');
select count(*) from pg_trigger where tgname = 't_sincronizar_usuario';
select count(*) from storage.objects;
```

Comparar con la copia (y con el proyecto dañado, si todavía responde): conteos de `envios` y `eventos`, misma migración que
`supabase/migrations`, permiso en verdadero, un trigger y los archivos esperados. Abrir una muestra de evidencias. **Si algo
no coincide, no seguir.** Si hubo una supresión pedida por un titular después de la copia, repetirla ahora
([`copias.md`](copias.md), sección 12).

### 7. Cambiar variables y arrancar

1. En el proyecto nuevo: configurar Auth (SMTP y Redirect URLs, [`arranque-prod.md`](arranque-prod.md)) y crear las claves.
2. Railway › prod › `api`: cambiar `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_JWKS_URL` y `SUPABASE_SERVICE_KEY`, y
   desplegar. **La API arranca primero.** Comprobar que `/api/v1/health` responde con `rol_db` igual a `lucg_api`.
3. **Después el `worker`**, con las mismas variables. Al arrancar ejecuta los trabajos pendientes que traía la copia: puede
   volver a salir un correo ya enviado.
4. Vercel › web y repartidor (Production): `VITE_SUPABASE_URL` y `VITE_SUPABASE_ANON_KEY`, y volver a desplegar.
5. GitHub › entorno `prod`: `SUPABASE_PROJECT_REF`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_DB_PASSWORD` y
   `SUPABASE_SECRET_KEY`.
6. Servicio `respaldo`: actualizar `URL_BASE` y `SUPABASE_SERVICE_KEY`, y volver a poner el horario
   ([`copias.md`](copias.md), secciones 4 a 6).

### 8. Verificar y registrar

1. `just smoke prod` y Sentry sin errores nuevos.
2. Cada persona vuelve a entrar; los teléfonos suben su cola. Revisar Consola › Conflictos.
3. Volver a cargar los archivos de IMILE cargados después de la copia (repetir un archivo no duplica).
4. Anotar en `.planning/STATE.md` y en Sentry (release con nota): qué pasó, qué copia se usó, cuánto tardó y qué se perdió.
5. Borrar `base.dump`, los archivos descifrados y cerrar la terminal.

## Prueba trimestral (N03)

Cada trimestre, cada custodio abre una copia con su llave ([`copias.md`](copias.md), sección 10) y se hace un ensayo completo
con `restaurar-ensayo.sh`. Se anota en la tabla, sin contenido.

| Fecha | Quién | Copia | Resultado | La siguiente, a más tardar |
|-------|-------|-------|-----------|----------------------------|
| 2026-12-27 | agente (plan 04.4-12) | Local, de prueba | Todo en ok con las dos llaves de prueba | La primera con una copia de prod, antes del piloto; luego cada tres meses |
| 2026-12-27 | agente (plan 04.4-28) | Dev | Todo en ok con las dos llaves de prueba | Igual que la anterior |

## Tiempos medidos

| Copia | Fecha | Tiempo total | Tamaño | Notas |
|-------|-------|--------------|--------|-------|
| Local | 2026-12-27 | 27 s | 83 tablas, 443 archivos | En una Mac, con el script |
| Dev | 2026-12-27 | 32 s | 82 tablas, 921 archivos (56 MB) | En una Mac, con el script. Solo la base: 17 s. Hacer la copia tardó 6 min 14 s |
| Prod | Por medir | | | Antes del piloto |

El tiempo de una restauración real no se ha medido: los pasos manuales tardan bastante más que el script.
