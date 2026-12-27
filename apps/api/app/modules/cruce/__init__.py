"""Cruce diario contra los archivos originales de IMILE (fase 4.4, ADR-038).

Este módulo relee los originales por su cuenta: no importa el lector ni el importador del conector, ni lee lo
que la importación anotó fila por fila. Si los usara, solo probaría que la importación funcionó (§1).
`tests/cruce/test_independencia.py` lo hace cumplir.
"""
