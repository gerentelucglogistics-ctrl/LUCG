# Runbook: copias propias, cifradas, fuera de Supabase

Puesta en marcha y operación del servicio `respaldo` (ADR-039). Cada paso dice **Quién**, **Cómo** y **Resultado**.
Para restaurar una copia: [`restauracion.md`](restauracion.md).

Aquí solo van nombres de variables. Ninguna clave, contraseña, llave privada ni host se escribe en este archivo, en el
repositorio ni en una conversación.

## Qué hace el servicio

- Copia cada noche la base completa (`COPIAR_BASE`) y los archivos de Storage que falten (`COPIAR_ARCHIVOS`), cifrados con
  `age` para dos llaves, hacia `DESTINO`.
- Sale con 0 si todo quedó copiado, con 1 si algo falló o quedan archivos sin copiar y con 2 si la configuración es mala.
- Avisa a Sentry Crons (monitor `respaldo`) al empezar y al terminar.
- El código es `respaldo/`. Se despliega con `deploy-dev.yml` y `deploy-prod.yml`, solo si la variable `RESPALDO_ACTIVO`
  vale `1` en ese entorno de GitHub.

## Quién hace qué

| Parte | Persona | Agente |
|-------|---------|--------|
| Cuenta, bucket y llave de Backblaze B2 | Sí | No |
| Llaves `age` (privadas) | Sí, cada custodio la suya | Nunca |
| Todo lo de prod (contraseña, claves, servicio, variables, horario) | jaras97 | Nada |
| Servicio de dev: configuración y variables que no son secretos | Solo lo que el agente no pueda | Sí |
| Cambios al código de `respaldo/` y a los workflows | Aprueba la promoción | Sí |

## Antes de empezar

La fase 4.4 debe estar promovida a prod: la migración `0033` crea allí el rol `lucg_respaldo`, sin contraseña.

## 1. Cuenta de Backblaze B2

- **Quién:** gerencia de LUCG con jaras97.
- **Cómo:**
  1. Crear la cuenta **a nombre de LUCG**, con un correo de LUCG y segundo factor. Elegir la región a conciencia:
     **no se puede cambiar después**. Anotar el país en `docs/legal/datos-personales.md`.
  2. Crear un bucket **privado** con **bloqueo de objetos** y retención por defecto en modo *Governance*, entre 7 y 30 días.
     No usar *Compliance*: no se puede deshacer.
  3. Poner las reglas de vida útil, una por prefijo. En cada una, `daysFromUploadingToHiding` es el plazo de la tabla y
     `daysFromHidingToDeleting` es 1.

     | Prefijo | Días antes de ocultar | Retención |
     |---------|----------------------:|-----------|
     | `base/diaria/` | 30 | 30 días |
     | `base/mensual/` | 365 | 12 meses |
     | `archivos/evidencias/` | 1095 | 3 años |
     | `archivos/documentos/` | 3650 | 10 años |

     Los plazos de la base son una propuesta que LUCG debe confirmar (`docs/dominio/riesgos-abiertos.md`).
- **Resultado:** bucket privado, con bloqueo y cuatro reglas. Las reglas suponen que `DESTINO` es el bucket sin subcarpeta.

## 2. Llave del bucket

- **Quién:** jaras97.
- **Cómo:** la llave lleva solo `listBuckets`, `listFiles` y `writeFiles`, y solo sobre ese bucket. Sin leer ni borrar.
  El panel web ofrece tipos de acceso fijos, no capacidades sueltas, así que se crea con la CLI de Backblaze en el equipo
  de la persona:

  ```bash
  b2 account authorize          # pide la llave maestra; no escribirla en el comando
  b2 key create --bucket <bucket> respaldo-lucg listBuckets,listFiles,writeFiles
  b2 account clear              # borra la sesión local
  ```

- **Resultado:** un `keyID` y una `applicationKey`, que B2 muestra una sola vez. Van directo a Railway (paso 5).

## 3. Dos llaves `age`

- **Quién:** gerencia de LUCG genera la suya y jaras97 la suya, cada uno en su equipo.
- **Cómo:** `age-keygen -o llave-respaldo-lucg.txt`. El comando imprime la llave **pública** (`age1...`). La privada es el
  archivo: guardarla fuera de línea, en un gestor de contraseñas, **con una copia impresa**, y borrar el archivo del equipo.
  La privada **nunca** va a GitHub, Railway, Supabase, B2 ni al repositorio.
  Las dos llaves tienen que ser **del mismo tipo**: las dos públicas empiezan por `age1pq` o ninguna. `age` no deja mezclarlas y
  la copia fallaría. Lo más fácil es que las dos personas usen la misma versión (`age --version`).
- **Resultado:** dos llaves públicas. Cualquiera de las dos privadas abre las copias por separado.

## 4. Contraseña del rol y clave de Storage, en prod

- **Quién:** jaras97.
- **Cómo:**
  1. Generar la contraseña con `openssl rand -base64 32 | tr -d '/+='` y ponerla en Supabase prod → SQL Editor:
     `alter role lucg_respaldo password '<generada>';`
  2. Supabase prod → Settings → API Keys → clave secreta nueva, llamada `respaldo`.

  Sobre esa clave: **esta clave puede escribir y borrar archivos: si el servicio se ve comprometido, bórrela en Settings →
  API Keys; la API sigue con la suya.**
- **Resultado:** la contraseña queda en el gestor de contraseñas y la clave, lista para pegarla en Railway.

## 5. Servicio en prod

El orden importa: la variable de GitHub va **después** de que el servicio exista y tenga credenciales. Un `railway.json` no
sirve en este proyecto; el reinicio, la región y el horario se fijan en el panel.

1. **Crear el servicio vacío** `respaldo`, sin repositorio.
   - **Quién:** jaras97. **Cómo:** Railway → proyecto de LUCG → entorno prod → New → Empty Service. Si ya aparece uno vacío
     con ese nombre, usarlo y no crear otro.
2. **Cargar las variables.**
   - **Quién:** jaras97. **Cómo:** servicio `respaldo` → Variables. Las «referencia» se escriben tal cual aparecen.

   | Variable | Valor | Quién la conoce |
   |----------|-------|-----------------|
   | `URL_BASE` | `postgresql://lucg_respaldo.<ref>:<contraseña>@<host del pooler de sesión>:5432/postgres?sslmode=require` | jaras97 |
   | `SUPABASE_URL` | referencia: `${{api.SUPABASE_URL}}` | — |
   | `SUPABASE_SERVICE_KEY` | la clave `respaldo` del paso 4 | jaras97 |
   | `SENTRY_DSN` | referencia: `${{api.SENTRY_DSN}}` | — |
   | `DESTINO` | `b2:<bucket>` | jaras97 |
   | `RCLONE_CONFIG_B2_TYPE` | `b2` | — |
   | `RCLONE_CONFIG_B2_ACCOUNT` | el `keyID` del paso 2 | jaras97 |
   | `RCLONE_CONFIG_B2_KEY` | la `applicationKey` del paso 2 | jaras97 |
   | `AGE_DESTINATARIOS` | las dos llaves **públicas**, separadas por coma | cualquiera |
   | `AMBIENTE` | `prod` | — |
   | `COPIAR_BASE` | `1` | — |
   | `COPIAR_ARCHIVOS` | `1` | — |

   Al pegar, revisar que ningún valor empiece ni termine con un espacio: Railway lo guarda y la dirección deja de servir (pasó
   en dev). El panel deja las variables como **cambios pendientes** y el servicio no las ve hasta confirmarlos: antes de
   hacerlo, comprobar que la lista solo trae `respaldo`. **Resultado:** al recargar, las variables siguen ahí y no hay cambios
   pendientes.

   Opcionales: `LOTE_MB` (512), `CUOTA_STORAGE_MB` (1024) y `AVISO_PORCENTAJE` (60). El contenedor necesita disco temporal
   para el volcado de la base y cerca de dos veces `LOTE_MB`.

3. **Reinicio y región.**
   - **Quién:** jaras97. **Cómo:** servicio → Settings → Deploy: Restart Policy **Never** y la misma región del `worker`
     (US East). **Sin** Cron Schedule todavía.
4. **Activar el despliegue.**
   - **Quién:** jaras97. **Cómo:** GitHub → Settings → Environments → prod → Variables: `RESPALDO_ACTIVO` = `1`. Luego
     Actions → Despliegue a prod → Run workflow sobre `main`, y aprobar el entorno.
   - **Resultado:** el paso «Desplegar copias (Railway)» corre. Como el servicio no tiene horario, **corre al desplegarse**:
     esa es la primera corrida.

## 6. Primera corrida y horario

- **Quién:** jaras97.
- **Cómo:** la primera corrida va **sin horario** y con archivos (`COPIAR_ARCHIVOS=1`). Quedó bien si se cumplen las tres:
  1. el proceso terminó con código 0 (registro del despliegue: líneas `base: lista` y `... : lista`);
  2. en B2 hay objetos en `base/diaria/`, `base/mensual/` y, si prod tiene archivos, en `archivos/`;
  3. Sentry → Crons muestra el monitor `respaldo` con un aviso correcto, y las alertas llegan al correo de jaras97.

  **Solo entonces**, en el panel: servicio → Settings → Cron Schedule `0 6 * * *` (UTC, o sea 01:00 en Bogotá, antes del
  reporte de las 7:00). Es el mismo horario que declara el script a Sentry; si se cambia uno, se cambia el otro.
- **Resultado:** comprobar en el servicio vivo que muestra la **próxima corrida** a las 06:00 UTC. A la mañana siguiente,
  comprobar en Cron Runs y en Sentry que corrió.

### Si la subida a B2 falla con «unauthorized»

La llave mínima **no se ha probado con rclone**. El registro del servicio solo dice la etapa (por ejemplo `base: falló la
subida de la copia diaria`): el script descarta los errores de las herramientas porque pueden traer claves o rutas. Para ver
qué operación rechaza B2, la persona prueba la llave en su equipo, con las variables `RCLONE_CONFIG_B2_*` en su terminal:

```bash
rclone lsf --files-only b2:<bucket>/base/mensual/ -vv
rclone copyto <un archivo sin datos> b2:<bucket>/prueba-llave/nota.txt -vv
```

- Si nombra `writeBuckets`, revisar primero que el bucket de `DESTINO` exista y esté bien escrito.
- Si nombra otra operación, crear otra llave con **solo la capacidad que falta** (lo más probable, `readFiles`), **nunca
  `deleteFiles`**, cargarla en Railway y borrar la anterior.

## 7. Cuando llega un aviso

| Aviso | Qué significa | Qué hacer |
|-------|---------------|-----------|
| Fallo del monitor `respaldo` | La corrida terminó en 1 o 2 | Leer el registro de la corrida: dice la etapa. Con `configuración inválida`, corregir la variable que nombra. Si no, relanzar (servicio → Cron Runs → Run now) |
| El monitor «no corrió» | No llegó ningún aviso a su hora | Comprobar que el servicio tiene Cron Schedule y un despliegue vivo, y que la corrida anterior no sigue en marcha (Railway omite la nueva) |
| `Respaldo: quedan N archivos sin copiar` | Hay archivos que no bajaron | En B2, `archivos/<clase>/pendientes/`: cada nombre empieza por el id del objeto. En Supabase prod: `select bucket_id, name from storage.objects where id = '<id>';` y revisar que el objeto abra en Storage. Se reintenta cada noche; no pegar rutas en tickets ni conversaciones |
| `Storage: N % de la cuota` | Storage pasó del 60 % | Pasar a plan de pago antes de que se llene (sección 8). Con la cuota excedida, las descargas fallan y la copia de archivos también |

## 8. Pasar a plan de pago

- **Quién:** jaras97.
- **Cómo:** al pasar Supabase prod a plan de pago, poner `COPIAR_BASE=0`; `COPIAR_ARCHIVOS` **se queda en 1**, porque las
  copias de Supabase no incluyen los archivos. Ajustar `CUOTA_STORAGE_MB` a la cuota del plan nuevo.
- **Resultado:** la siguiente corrida solo copia archivos y termina en 0.

## 9. Apagar cada parte

| Para apagar | Cómo |
|-------------|------|
| Solo la base | `COPIAR_BASE=0` |
| Solo los archivos | `COPIAR_ARCHIVOS=0`. Los dos en 0 es configuración inválida |
| Las corridas | Borrar el Cron Schedule del servicio y **no redesplegar**: sin horario, cada despliegue corre una vez. Silenciar o borrar el monitor en Sentry |
| El despliegue | Borrar la variable `RESPALDO_ACTIVO` del entorno de GitHub |
| El acceso | Borrar la clave `respaldo` en Supabase, la llave en B2 y `alter role lucg_respaldo password null;` |

## 10. Prueba trimestral

- **Quién:** cada custodio de una llave, por separado (N03).
- **Cómo:** bajar de B2, con su propia cuenta y no con la llave del servicio, el último volcado y un paquete de archivos.
  Abrirlos con su llave y borrar todo al terminar.

  ```bash
  age -d -i <llave privada> -o base.dump <fecha>.dump.age && pg_restore -l base.dump > /dev/null
  age -d -i <llave privada> -o paquete.tar <paquete>.tar.age && tar -tf paquete.tar > /dev/null
  ```

  `pg_restore` debe ser de la versión 17 o posterior. Una vez por trimestre, además, ensayar una restauración completa con
  [`restauracion.md`](restauracion.md).
- **Resultado:** los dos comandos terminan sin error. Anotar fecha y quién, sin contenido.

## 11. Si se pierde una llave, o las dos

- **Una:** generar otra (paso 3), cambiar `AGE_DESTINATARIOS` y lanzar una corrida. Las copias viejas siguen abriendo con la
  llave que queda.
- **Las dos:** las copias anteriores son irrecuperables. Generar dos llaves nuevas, cambiar `AGE_DESTINATARIOS` y lanzar ese
  mismo día una copia completa. Para que vuelva a bajar todos los archivos, cambiar `DESTINO` a un bucket nuevo (con sus
  reglas y su llave).
- **Sospecha de que alguien tiene una privada:** igual que perderla, y además revisar quién puede leer el bucket.

## 12. Supresión pedida por un titular

- **Quién:** gerencia de LUCG decide; jaras97 ejecuta.
- **Cómo:** aplicar la supresión en la plataforma. En las copias, los datos van dentro de volcados y paquetes cifrados que no
  se editan registro por registro: salen solos al cumplirse la retención del paso 1. Anotar la solicitud y, **si se
  restaura una copia anterior a ella, repetir la supresión** antes de abrir la plataforma.
- Si el abogado exige sacar el dato antes, un custodio descifra los objetos afectados, los rehace sin el dato, los sube y
  borra las versiones anteriores desde B2 cuando venza el bloqueo. **Este criterio está por validar con abogado.**

## Dev

El servicio de dev usa `DESTINO` en una carpeta del contenedor (se pierde al terminar), `AMBIENTE=dev`, `COPIAR_BASE=1` y
`COPIAR_ARCHIVOS=0`, para no gastar la salida del plan gratuito. La contraseña del rol, las llaves de prueba, el horario y
`RESPALDO_ACTIVO` se ponen cuando se enciende el servicio (plan 04.4-28). Lo que hay hoy está en la verificación de la fase
4.4, «Servicio de copias en dev».
