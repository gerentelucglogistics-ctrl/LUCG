# API Coverage — Fase 4.4

Servicios externos que toca la fase. INTEGRATE: un plan lo construye. OPT-OUT: se decidió no usarlo, con su motivo.

| capability | decision | reason |
|------------|----------|--------|
| Backblaze B2: subir objetos (`writeFiles`) | INTEGRATE | Planes 05 y 09; copias cifradas (D-17) |
| Backblaze B2: listar objetos y buckets | INTEGRATE | Plan 05; saber qué archivos faltan (D-16) |
| Backblaze B2: bloqueo de objetos | INTEGRATE | Plan 09, paso humano del runbook; una llave robada no borra copias |
| Backblaze B2: reglas de vida útil | INTEGRATE | Plan 09, paso humano del runbook; retención por prefijo |
| Backblaze B2: leer objetos con la llave del servicio | OPT-OUT | El servicio solo escribe; restaurar usa una llave temporal de una persona. Sin probar con rclone: `copias.md`, paso 6, dice qué hacer si la llave mínima no alcanza |
| Backblaze B2: borrar objetos | OPT-OUT | Borrar lo hacen las reglas de vida útil, no una credencial en línea |
| Backblaze B2: cifrado del lado del servidor | OPT-OUT | Las copias ya salen cifradas con age y el proveedor no tiene la llave |
| Backblaze B2: notificaciones de eventos | OPT-OUT | El aviso lo da Sentry Crons |
| Sentry Crons: check-in de inicio, éxito y error | INTEGRATE | Plan 05; avisa si falla o si no corre |
| Sentry Crons: crear el monitor con `monitor_config` | INTEGRATE | Plan 05; evita un paso en el panel |
| Sentry: evento de cuota al 60 % | INTEGRATE | Plan 05 (D-18) |
| Sentry Crons: administrar monitores por API | OPT-OUT | El check-in ya crea y actualiza el monitor |
| Supabase Storage: bajar un objeto con la clave de servicio | INTEGRATE | Planes 04 (original del cruce, con la clave de la API) y 05 (copias, con clave propia) |
| Supabase: clave secreta aparte para el servicio de copias | INTEGRATE | Planes 03, 05 y 09; se borra sola. Puede escribir y borrar: riesgo escrito en ADR-039 |
| Railway: fijar y leer horario y reinicio del servicio | INTEGRATE | Planes 03, 09 y 28, por la API; `railway.json` no se aplica en este proyecto |
| Railway: lanzar y listar corridas del cron | INTEGRATE | Planes 28 y 29 |
| Supabase Storage: subir un objeto | INTEGRATE | Plan 12; restaurar a la misma ruta |
| Supabase Storage: crear buckets | INTEGRATE | Plan 12, solo en la base aparte del ensayo |
| Supabase Storage: protocolo S3 | OPT-OUT | Exige otra llave de acceso total creada en el panel; queda como salida si HTTP falla en dev |
| Supabase Storage: borrar objetos | OPT-OUT | Ninguna parte de la fase borra evidencias |
| Supabase: copias del plan de pago | OPT-OUT | Decisión de jaras97 en prod (D-18); no incluyen archivos |
