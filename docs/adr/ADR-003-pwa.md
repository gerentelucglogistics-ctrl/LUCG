# ADR-003: App del repartidor como PWA (Android e iPhone)
**Estado:** Propuesta, sujeta a prueba de campo en fase 0.3 · **Fecha:** 2026-11-05
## Contexto
Escaneo, cámara, firma, ubicación y trabajo sin señal en teléfonos variados; despliegue sin tiendas; LUCG exige Android e iPhone.
## Decisión
PWA React con cola local (Dexie), lector de códigos en navegador y sincronización idempotente. Capacitor como plan B.
## Opciones
Nativa (Flutter/RN): mejor background sync y almacenamiento garantizado; más costo y tiendas. PWA + Capacitor: intermedio.
## Consecuencias
+ Una base de código, instalación inmediata. − iPhone sin Background Sync; datos locales pueden borrarse tras días sin uso → sincronizar al abrir, pedir almacenamiento persistente, instalar en pantalla de inicio.
## Criterio de confirmación
Prueba 0.3: ruta de 10 entregas en modo avión y sincronización sin pérdida en un Android de gama baja y un iPhone.
## Resultado de la prueba de campo (fase 0.3)
2026-12-03, prueba parcial: el desarrollador decidió cerrar la fase sin completarla. ADR-003 sigue en «Propuesta».
- Probado (un teléfono, Safari 27.2, app `6626d1d`): 10 envíos recibidos con la cámara (zxing) en modo avión, guardados en la cola y sincronizados en un solo lote, sin duplicados. El navegador no concedió almacenamiento persistente (`persistente: false`).
- Sin probar: las 10 entregas con firma, foto y GPS; el cierre forzado y el reinicio con pendientes; las 24 h sin abrir la app; el reenvío idempotente desde el teléfono; el Android de gama baja.
- Antes de usar la PWA en una ruta real hay que repetir la prueba completa en los dos teléfonos. Con ese resultado se acepta este ADR o se rechaza en parte, y en ese caso se abre la fase de Capacitor para iPhone.
