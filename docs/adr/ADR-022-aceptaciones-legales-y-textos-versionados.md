# ADR-022: Aceptaciones legales y textos versionados
**Estado:** Aceptado · **Fecha:** 2026-12-09 · **Deciden:** desarrollador principal (en nombre de LUCG)

## Contexto
- Fase 2.1 (D-21): LUCG debe poder demostrar que un usuario aceptó una versión concreta de un texto legal (aviso de
  privacidad, autorización del repartidor, política de tratamiento). La PWA lo usa en 3.2 y el portal en 5.2.
- Los textos los redacta y publica un abogado; hasta entonces el sistema no puede inventar ni contener textos.
- Los usuarios internos de LUCG (coordinador, bodega, repartidor) no pertenecen a ninguna cuenta, y la regla 1 pide
  `cuenta_id` en toda tabla de negocio.

## Decisión
1. **`app.textos_legales(codigo, version, hash_texto, publicado_en)`** es un catálogo vacío hasta que un abogado
   publique (migración nueva por texto, ADR-010). Guarda el SHA-256 del texto, no el texto.
2. **El hash sale del catálogo, nunca del cliente.** `POST /api/v1/aceptaciones-legales` rechaza `(codigo, version)` no
   publicados con 422 `TEXTO_LEGAL_NO_PUBLICADO`; el cuerpo no admite `hash_texto` (`extra="forbid"`); un trigger
   compara además el hash guardado con el del catálogo.
3. **`app.aceptaciones_legales` es inmutable y única** por `(usuario_id, texto_codigo, version)`: `lucg_api` solo tiene
   `select` e `insert`. Guarda `aceptado_en` (servidor, UTC) y `aceptado_en_dispositivo` aparte (regla 7).
4. **`cuenta_id` nulable solo para usuarios internos**, sin inventar una «cuenta LUCG»: un trigger de coherencia exige
   que `cuenta_id` sea el de la fila de `app.usuarios` (nulo si el usuario es de LUCG). Es una excepción acotada a la
   letra de la regla 1, del mismo tipo que ADR-012. La RLS (`interno_todo`, `cuenta_lee`, `cuenta_registra`) impide que
   una cuenta registre a nombre de otro usuario o lea las de otra cuenta; la lista propia (`GET`) filtra por usuario.
5. **El registro es idempotente** (regla 4), con ámbito de la organización; cualquier usuario activo registra la suya
   (permiso `aceptaciones.registrar`).
6. La prueba de RLS completa declara `textos_legales` como catálogo justificado y `aceptaciones_legales` en las
   escrituras externas permitidas.

## Consecuencias
- Mientras no haya textos publicados, el endpoint responde 422 a todo; las pantallas de aceptación (3.2, 5.2) esperan
  a la publicación.
- Cambiar un texto es publicar una versión nueva; las aceptaciones anteriores conservan el hash que aceptaron.
- Las consultas de aceptaciones de usuarios internos no tienen `cuenta_id`: las ve solo el personal de LUCG.
