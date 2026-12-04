# Verificación · Fase 0.3 Identidad y prototipos

Fecha (UTC): 2026-12-03 · Rama: `fase/00.3-identidad` → `dev`

> Evidencia = URLs de runs, PR y hashes; sin nombres, guías reales ni secretos.

| Criterio | Evidencia |
|----------|-----------|
| Dev (PR 1) | PR https://github.com/gerentelucglogistics-ctrl/LUCG/pull/26 fusionado por el bot (`gh pr view 26 --json mergedBy,state` = `["lucglogisticsbot","MERGED"]`); run de Despliegue a dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47161338029 en `success` (migraciones, apps, api, sembrar-e2e, sentry, e2e/verificar); MERGE_SHA `6626d1df48a7370398ce227761f62ca8ddd8472e` |
| e2e en dev | 96 pasaron, 1 omitida; incluye `prototipo-consola.spec.ts` y `prototipo-pwa.spec.ts`; compuerta de secretos y contrato de API (Schemathesis) en el mismo job |
| visual-sitio | Check del PR 26 en `pass`: https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47158092810 (D-20: el sitio no cambia con los tokens compartidos) |
| Prototipos fuera de prod | `scripts/tests/sin-prototipo.test.sh` corre en CI (`ci.yml`) y pasó en el PR 26; en dev `app-dev /prototipo/consola/imile` = 200 con la cabecera de bypass de Vercel |
| Migración 0003 en dev | El log del job `migraciones / migrar` muestra «Applying migration 20261203000000_0003_prueba_campo.sql» y «Finished supabase db push»; el bucket `prueba-campo` se crea con `public = false` y la ruta pública de objetos responde 400. La consulta por MCP no se pudo hacer porque el MCP de Supabase no tenía sesión |
| API en dev | `GET /api/v1/prueba-campo/ruta` sin token = 401 |
| PWA en dev | `https://repartidor-dev.lucglogistics.com/` = 200 sin protección de Vercel; `sw.js` precachea `zxing_reader` (1 coincidencia); el bundle `assets/index-*.js` contiene la versión `6626d1d` (MERGE_SHA) |
| Revisión de la fase | `/simplify` y `/code-review` sobre las olas 1-5 (ver `00.3-REVIEW.md`); 8 hallazgos corregidos en 92fc55c |

El congelamiento de `apps/driver`, vigente desde el PR 1, terminó con el plan 17.

## Prueba de campo (plan 17): parcial, cerrada por decisión del desarrollador

Ventana desde 2026-12-03T17:31:27Z. Los conteos salen de consultas de solo lectura en dev (MCP de Supabase, `read_only`) sobre `app.prueba_campo_eventos` y `app.prueba_campo_fotos`.

| Criterio | Evidencia |
|----------|-----------|
| Prueba de campo iPhone | Dispositivo `6a922741-fdef-47e5-984e-64cdfe3a5da8`; Safari 27.2 (modelo y sistema no informados); app `6626d1d`. Pasos marcados: 1 de 8 (`modo_avion`). Envíos escaneados sin red con zxing: 10 de 10 esperados (`leido_por = escaner`, hora del teléfono 18:03:05–18:03:54 UTC, llegada en un lote a las 18:04:07). Duplicados lógicos: 10 = 10. Entregas: 0 de 10. Fotos: 0. GPS: no aplica. Horas entre `reinicio` y `espera_24h`: no probado. Reenvío: no probado. Persistente: `false` |
| Prueba de campo Android | Sin eventos en la ventana: no probado |
| Criterio D-14 | escaneo zxing sin red: CUMPLE (un teléfono) · 10 entregas sin red: NO PROBADO · cierre forzado y reinicio sin pérdida: NO PROBADO · 24 h sin abrir (iPhone): NO PROBADO, omitido por decisión del desarrollador · reenvío sin duplicar: NO PROBADO · Android de gama baja: NO PROBADO |
| ADR-003 | Sigue en «Propuesta», con la sección «Resultado de la prueba de campo (fase 0.3)». La prueba completa en los dos teléfonos queda pendiente antes de usar la PWA en ruta real |

## Cierre de la fase (planes 18 y 19)

| Criterio | Evidencia |
|----------|-----------|
| Acta de pantallas aprobada | SHA-256 `aebd5a1fd4fd9a82d7c8dde4e8e1f320cc3c9d5427601cd39a2c86266b68d9b6` (plan 18). La aprobó el desarrollador en nombre de LUCG (D-05 de 0.2 enmendada). Generada desde el commit `685a2c4` con 192 capturas de dev. PDF fuera del repo |
| ADR-003 | Sigue en «Propuesta» el 2026-12-03 (plan 17): prueba de campo parcial por decisión del desarrollador. La prueba completa queda pendiente antes de usar la PWA en ruta real |
| Compuerta H0 | Estados, transiciones, catálogos y reglas (0.2) y pantallas (0.3) aprobados. La confirmación de ADR-003 queda abierta |
| Revisión de la fase | Desde el PR 1 (`6626d1d`) solo cambió documentación (planificación, ADR-003, evidencia), sin código: no hubo nada que pasar por `/simplify` ni `/code-review` |
| Dev (cierre) | PR https://github.com/gerentelucglogistics-ctrl/LUCG/pull/27 fusionado por el bot (`["lucglogisticsbot","MERGED"]`); visual-sitio en `pass`; run de Despliegue a dev https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47174937305 en `success`; MERGE_SHA `d7b11a42c6faf5b4d240a078995f27081b3b4a1c`; `repartidor-dev` = 200 |
