"""Bandeja de conflictos de sincronización (ADR-034): los rechazos de negocio de la cola del repartidor.

Un ítem que el servidor rechaza por un hecho real de la calle (D-01) queda aquí para que el coordinador lo
aplique o lo descarte; los rechazos técnicos van a Sentry. `clasificacion` decide cuál es cuál.
"""
