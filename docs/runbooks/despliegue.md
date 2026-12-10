# Runbook: despliegue
- Dev: automático al fusionar en `dev` (`deploy-dev.yml`), seguido de `e2e-dev.yml`.
- Prod: el desarrollador principal abre y fusiona a mano el PR `dev → main`. Antes: `/deploy-checklist`, `/security-review`, dump de la base
  de prod (`supabase db dump -f respaldo-$(date +%F).sql --linked`). Al fusionar: Vercel publica `main`; `deploy-prod.yml` espera la aprobación
  del entorno `prod`, migra, despliega API y worker y corre el humo. El agente no participa (hook `guardia-prod.sh`).
- Reversión: redesplegar la imagen anterior (Railway/Fly: redeploy del release previo; Vercel: "promote" del despliegue previo). Migraciones son compatibles hacia atrás un ciclo; si no, ejecutar la migración de reversión documentada en el PR.
- Verificación post-despliegue: `just smoke <dev|prod>`, Sentry sin errores nuevos 30 min.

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
