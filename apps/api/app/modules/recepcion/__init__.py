"""Módulo recepcion (fase 2.3): relación de llegada, recepción por escaneo, actas y notificaciones.

Sirve a las cuentas sin conector (DIRECTO, OCASIONAL). Nunca escribe eventos: solo llama a
`envios.registrar_evento` (regla 3) y el estado del envío se deriva de ellos.
"""
