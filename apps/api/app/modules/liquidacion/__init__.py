"""Liquidación por paquete (fase 1.4; ADR-016).

Dueño de `app.cargos`, `app.periodos_liquidacion` y de los servicios de repartidores, equivalencias y tarifas.
Lee envíos y eventos solo por `envios.consulta` y escribe eventos solo por `envios.cargos` (ADR-006, regla 3).
"""
