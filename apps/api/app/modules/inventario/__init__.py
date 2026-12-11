"""Inventario físico vs lógico (fase 2.5, R32; D-07, D-08, D-12; ADR-028 §5).

Sesión de conteo por escaneo de una bodega (total o filtrado por cuenta o por zona): abrir, leer, anular,
listar y ver el detalle. El conteo es un documento: este módulo nunca llama registrar_evento ni escribe en
app.eventos, app.envios ni app.bultos (D-08). El cierre, el reporte y el PDF van en `cierre` (plan 10).
"""
