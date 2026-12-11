"""Bodega (fase 2.5, R32; ADR-028): clasificación por zona y retención de bultos dentro de la bodega.

Clasificar (D-01..D-05): la lectura propone la zona sin escribir nada; clasificar registra un CLASIFICADO por
bulto con `Idempotency-Key`. Todo evento pasa por `registrar_evento` (regla 3): este módulo nunca escribe en
app.eventos, app.envios ni app.bultos.
"""
