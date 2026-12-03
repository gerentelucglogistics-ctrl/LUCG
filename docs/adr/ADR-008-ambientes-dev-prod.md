# ADR-008: Dos ambientes en la nube (dev y prod) con ramas `dev` y `main`
**Estado:** Aceptada · Enmendada por ADR-009 (2026-11-28) · **Fecha:** 2026-11-26 · **Deciden:** desarrollador principal
## Decisión
- `dev` → ambiente **dev** (Supabase dev, API dev, dominios dev en Vercel). Las ramas `fase/...` se fusionan aquí por PR con CI verde;
  el despliegue y las pruebas contra dev son automáticos. Aquí trabaja el agente en modo YOLO.
- `main` → ambiente **prod**. Solo cambia cuando el desarrollador principal fusiona a mano el PR `dev → main`, con una sola aprobación de jaras97 (ADR-009). Vercel publica `main`
  en los dominios de producción; `deploy-prod.yml` migra la base y despliega la API con la aprobación del entorno `prod` de GitHub.
- Local (Supabase CLI) no cuenta como ambiente compartido.
## Por qué no `main` = dev
Vercel publica la rama de producción (`main`) en el dominio real con cada merge; el sitio público ya está en producción en ese repo.
## Consecuencias
+ Encaja con Vercel sin configuración especial; el peor caso de un error del agente es un dev roto.
− Migraciones deben ser compatibles hacia atrás un ciclo (el front de prod puede publicarse antes de que termine la migración).
− Hay que mantener `dev` adelante de `main` (nunca commits directos en `main`; hotfix = rama desde `main`, PR a `main` y luego a `dev`).
## Dominios sugeridos
prod: `lucglogistics.com` (site), `app.` (consola, portal, seguimiento), `repartidor.` (PWA), `api.`.
dev: `dev.`, `app-dev.`, `repartidor-dev.`, `api-dev.` (o los dominios `*.vercel.app` de la rama `dev`).

## Enmienda 2026-12-03 (fase 0.3): protección abierta para repartidor-dev
**Contexto.** La PWA instalada en un iPhone no comparte cookies con Safari y el navegador pide `manifest.webmanifest` sin
credenciales; con Vercel Authentication activa en `lucg-driver`, `repartidor-dev.lucglogistics.com` responde 302 hacia
`vercel.com/sso-api` y la PWA no se instala ni sincroniza en el teléfono de la prueba de campo.
**Decisión.** Dejar público solo lo del proyecto `lucg-driver` (prototipo con datos falsos; la API exige JWT y los `VITE_*` son
públicos por diseño). Vía: se intentó la excepción de protección para el dominio, pero la API REST de Vercel no expone la
creación de excepciones (el listado `deployment-protection-exceptions` responde, pero POST/PUT/PATCH devuelven 404); se usa por
tanto el **respaldo A9**: Vercel Authentication desactivada en `lucg-driver` (`ssoProtection: null`). Alcance: todas las URL de
Preview de ese proyecto quedan públicas; `lucg-web` y `app-dev` (consola) siguen protegidos y Production de `lucg-driver` ya era
pública por su dominio propio. La aplica el desarrollador desde el panel (Project lucg-driver → Settings → Deployment Protection →
Vercel Authentication → Disabled) o por la API de proyectos, y se verifica con `curl` al manifest (200).
**Alternativas descartadas.** Secreto de bypass en la URL (se filtra en el historial y no sobrevive a la instalación como PWA) y
Shareable Links (caducan y exigen cuenta para generarlos).
**Retiro.** Se revisa en 3.5 al retirar el prototipo: volver a activar Vercel Authentication en `lucg-driver` (Preview).
