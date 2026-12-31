# Runbook: despliegue
- Dev: automático al fusionar en `dev` (`deploy-dev.yml`), seguido de `e2e-dev.yml`.
- Prod: al cerrar la fase, el bot promueve `dev → main` con `just promover-prod "<título>"` (ADR-013) y jaras97 aprueba el
  entorno `prod`; `deploy-prod.yml` migra, despliega API y worker (y `respaldo`, si está activado) y corre el humo. El agente
  no aprueba ni toca prod (hook `guardia-prod.sh`).
- Reversión: redesplegar la imagen anterior (Railway/Fly: redeploy del release previo; Vercel: "promote" del despliegue previo). Migraciones son compatibles hacia atrás un ciclo; si no, ejecutar la migración de reversión documentada en el PR.
- Verificación post-despliegue: `just smoke <dev|prod>`, Sentry sin errores nuevos 30 min.

## Servicio de copias `respaldo` (fase 4.4, ADR-039)

Un tercer servicio en Railway, aparte de `api` y `worker`. Paso a paso, variables y avisos: [`copias.md`](copias.md).

- `deploy-dev.yml` y `deploy-prod.yml` lo despliegan **solo** si la variable `RESPALDO_ACTIVO` del entorno de GitHub vale
  `1`. Se crea cuando el servicio ya existe y tiene credenciales.
- **El horario vive en el servicio de Railway** (Settings › Cron Schedule, `0 6 * * *` en UTC), no en un archivo del
  repositorio. Lo mismo el reinicio (**Never**) y la región: no hay `railway.json`. Sin horario, cada despliegue corre una vez.
- En prod lo configura jaras97.

## Contrato de API en dev (fase 3.5.2)

El paso «Contrato de API (Schemathesis)» de `e2e-dev.yml` manda peticiones generadas desde el OpenAPI de dev, con sesión
del superadministrador e2e (`scripts/contrato-api.sh dev`). Corre si «Humo» pasó, aunque Playwright falle. No corre contra
prod. El resultado está en el resumen del run: operaciones, casos, 5xx, informativos, escrituras con 2xx y **semilla**.

**Qué prueba y qué no**
- 204 operaciones: todas menos las 17 excluidas en `scripts/contrato-api/schemathesis.toml`. Un endpoint nuevo entra solo.
- Los datos son generados, sin ids reales: casi todo lo que pide un id responde 404 y no llega a la lógica de dentro.
- Las rutas del teléfono (`/hojas-ruta/mia*`, `/sync/eventos`, `/evidencias/{id}`) solo prueban su 403.
- Los códigos sin declarar y las diferencias de esquema se cuentan como «informativos» y no hacen fallar el paso.
- Un verde no garantiza que no quede ningún 500: los casos cambian en cada run.
- «Escrituras con 2xx» solo debe listar `POST /diagnostico/ping`, `/bodega/clasificacion/lecturas`,
  `/hojas-ruta/{hoja_id}/lecturas`, `/devoluciones/consulta` (no escribe) y `/devoluciones/marcas` (con ids
  inexistentes solo guarda su clave de idempotencia). Cualquier otra no pone el paso en rojo, pero significa que escribió
  en dev: hay que averiguar de dónde salió el id y corregir la configuración o excluir la operación.

**Qué lo pone en rojo**
- Cualquier respuesta 5xx.
- La sesión: no se pudo iniciar, `/yo` no responde como superadministrador antes o después, o más del 1 % de 401.
- No poder afirmar que se probó: corrida incompleta, operación sin probar, petición sin respuesta o reporte ilegible.
- Casi todo rechazado: más del 1 % de 429, o menos de la mitad de las lecturas sin id en la ruta con alguna respuesta 2xx.
- «Cortado por tiempo»: la corrida no terminó en 360 s (tope de 7 minutos del paso). Primero, mirar en el log si dev
  respondía lento y relanzar el run. El límite se sube solo si el número de operaciones creció y se midió, como en 4.3
  (de 240 a 360 s y de 5 a 7 minutos, con 165 operaciones en 192 s antes de la fase), y siempre por debajo de los 600 s
  de vida de la sesión. Si se repite sin que haya crecido, bajar `max-examples` en `schemathesis.toml`. Si al cortar
  había una petición colgada, puede faltar parte del resumen.

**Repetir un fallo en local** (API de la rama en `http://localhost:8000` y las variables `E2E_*` locales en el entorno):

```bash
BASE_URL_API=http://localhost:8000 CONTRATO_SEMILLA=<semilla> CONTRATO_OPERACION='<MÉTODO /ruta>' \
  bash scripts/contrato-api.sh local
```

La semilla y la operación salen del resumen del run. Genera las mismas peticiones mientras el OpenAPI y la versión de
Schemathesis no cambien; si el fallo depende de los datos de dev, puede no salir en local. Sin `CONTRATO_OPERACION` corre
todo; `CONTRATO_FASES=coverage,fuzzing` (solo local) agrega miles de casos.

**Qué hacer con un 500:** corregir la causa en la API, con su prueba (D-06). Excluir la operación no es la corrección; solo
se admite si arreglarlo exige un cambio grande, que pasa a una fase nueva del ROADMAP.

**Agregar una exclusión:** un bloque `[[operations]]` con el nombre exacto (`include-name = "POST /api/v1/..."`),
`enabled = false` y `# Motivo: ...` en la línea de arriba, y el mismo nombre en el conjunto `ESPERADAS` de
`scripts/tests/contrato-api.test.sh`. Renombrar o quitar una ruta excluida rompe esa prueba (job `guardia`).

**Subir de versión Schemathesis:** pedir antes la aprobación del desarrollador (D-09). Luego cambiar la versión en el grupo
`contrato` de `apps/api/pyproject.toml`, correr `uv lock` en `apps/api`, actualizar la versión esperada en
`contrato-api.test.sh` y repetir las corridas locales: `resumen.py` depende del formato de sus reportes.

## Correo transaccional (fase 2.3, ADR-025)

Solo el servicio **worker** envía correo (actas de recepción). La API no necesita estas variables. CI nunca tiene
`RESEND_API_KEY`: allí `CORREO_PROVEEDOR=memoria`.

**Dev** (lo administra el agente): `./scripts/correo-dev.sh dominio | variables | estado`. El dominio de envío
`notificaciones.lucglogistics.com` está verificado en Resend (SPF, DKIM y MX de retorno en Vercel DNS, solo bajo el
subdominio `notificaciones`; el apex y `www` no se tocan).

**Prod** (las carga jaras97; el agente no toca secretos ni variables de prod, regla 9). Antes de la primera recepción real
(`docs/runbooks/primera-recepcion.md`), en Railway › entorno `prod` › servicio `worker` › Variables:

| Variable | Valor |
|---|---|
| `CORREO_PROVEEDOR` | `resend` |
| `RESEND_API_KEY` | clave **nueva de prod** creada en Resend › API Keys con permiso **Sending access** y limitada al dominio `notificaciones.lucglogistics.com` (nunca la clave de dev, que es Full access) |
| `CORREO_REMITENTE` | `LUCG Actas <actas@notificaciones.lucglogistics.com>` |
| `CORREO_RESPONDER_A` | buzón de operaciones de LUCG que recibe las objeciones (respuestas al correo del acta) |

- El dominio ya está verificado en la cuenta de Resend de LUCG (lo dejó el agente en dev); prod usa la misma cuenta y el
  mismo dominio, con su propia clave. No hace falta tocar DNS.
- Guardar la variable dispara el redespliegue del worker. Comprobar: el worker de prod arranca sin errores y Sentry de
  prod no muestra `CORREO_NO_CONFIGURADO` ni `CORREO_RECHAZADO` en la primera acta.
- Sin estas variables, las actas se emiten igual, pero la notificación queda PENDIENTE (no se cuentan intentos) y el
  plazo de aceptación tácita no arranca.
- Rotación: crear la clave nueva en Resend, reemplazar `RESEND_API_KEY` en Railway prod y luego revocar la anterior.

## Reporte diario a cuentas (fase 4.2, ADR-036)

El worker lo emite desde las 07:00 de Bogotá, solo para las cuentas que lo tengan encendido en su contrato.
Desplegar no envía nada: nace apagado.

- `TELEFONO_COORDINACION` va en los **dos** servicios, `api` y `worker`. Queda vacía hasta que LUCG dé el número; sin
  ella el reporte no muestra ninguno. En prod la carga jaras97.
- El nombre visible de `CORREO_REMITENTE` (hoy «LUCG Actas») sale también en el correo del reporte. Cambiarlo es
  opcional y lo decide jaras97; la dirección y el dominio no cambian.
- En dev **no se enciende ninguna cuenta real**: solo cuentas «E2E Reporte …» con `delivered@resend.dev` como único
  destinatario. `just reportes-dev encendidas` lo comprueba (código 4 si hay otra).
- Ensayo sin esperar a las 7:00: `just reportes-dev emitir --cuenta <uuid> --dia AAAA-MM-DD` (`--ahora` cambia la hora)
  y `just reportes-dev estado --dia AAAA-MM-DD`. El CLI se niega en prod.
