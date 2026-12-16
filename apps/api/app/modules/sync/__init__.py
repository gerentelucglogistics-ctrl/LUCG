"""Sincronización de la cola del teléfono del repartidor (fase 3.2, R43; D-02, D-12..D-15; ADR-030 §3, §4).

`POST /api/v1/sync/eventos` recibe lotes idempotentes de ítems armados sin red y responde por ítem
(aceptado | duplicado | rechazado con un código estable). Los tipos de ítem se registran en
`tipos.MANEJADORES`: CUSTODIA_REPARTIDOR es el primero; 3.3 y 3.4 agregan los suyos. Ningún manejador escribe
eventos directamente: todo pasa por `envios.registrar_evento` (regla 3).
"""
