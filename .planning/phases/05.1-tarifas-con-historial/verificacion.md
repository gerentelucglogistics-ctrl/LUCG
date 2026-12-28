# Verificación de la fase 5.1 — Tarifas con historial

## Mediciones

### Importación sin el cálculo del precio (medida base, plan 26)

Tomada el 2026-12-28 a las 18:57 (Bogotá), antes de conectar el precio en `envios/servicio.py`, en el commit `c9c5d319`.

- Importación base 600 filas: 3.24 s (mediana de 3; rango 3.13-3.26 s)
- Importación base 2000 filas: 10.67 s (mediana de 3; rango 10.66-10.71 s)

**Condiciones:** Apple M3 Pro, 12 núcleos, base local de Supabase con la migración 0034; sin otro ejecutor activo. Un vigilante
miró cada 2 s si entraba otra suite de pruebas o compilación y no vio ninguna. Carga de la máquina: 3,8 al empezar y 3,5 al terminar.
Base con 4.211 eventos y ninguna tarifa general. Antes y después: 0 guías `VOL…`.

**Cómo se repite** (desde `apps/api`):

```
lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion --filas 600 --repetir 3
```

**Qué compara:** cada fila es un savepoint sobre una transacción que se revierte. Sirve para comparar antes y después, no como
tiempo real de producción. No incluye leer el Excel ni Storage.

**Tanda descartada:** a las 18:42 la de 2.000 filas dio 15.55 s (rango 11.90-18.07 s) con la carga subiendo de 5,1 a 6,9 y otro
proceso activo al terminar. Se descartó por esa dispersión y se repitieron los dos tamaños. La de 600 había dado 3.17 s.
