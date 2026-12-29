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

### Importación con el precio (plan 11)

Tomada el 2026-12-29 entre las 16:10 y las 16:44 (Bogotá), en la misma máquina, mediana de 3 repeticiones. La tarifa tiene el precio de
todos los destinos y una excepción por cada uno de los 9 municipios activos, y cobra kilo adicional. «Antes» es el commit `ecdfa74e`;
«después», el mismo con el cambio de `precios.py` de esta tarea.

- Importación con precio 600 filas: 3.97 s (+22.5 %)
- Importación con precio 2000 filas: 13.39 s (+25.5 %)

| Filas | Caso | Base | Antes (rango) | Sobre la base | Después (rango) | Sobre la base |
|---|---|---|---|---|---|---|
| 600 | Con tarifa | 3.24 s | 4.48 s (4.28-4.74) | +38.3 % | 3.97 s (3.94-4.15) | +22.5 % |
| 600 | Sin tarifa | 3.24 s | 4.13 s (4.13-4.46) | +27.5 % | 3.85 s (3.83-4.07) | +18.8 % |
| 2.000 | Con tarifa | 10.67 s | 13.76 s (13.72-13.88) | +29.0 % | 13.39 s (13.34-13.40) | +25.5 % |
| 2.000 | Sin tarifa | 10.67 s | 13.55 s (13.29-13.58) | +27.0 % | 13.01 s (12.87-13.15) | +21.9 % |

**Sigue por encima del 15 %**, que es una guía del investigador y no un requisito: son 2,7 s más por cada 2.000 filas con tarifa y 2,3 s
sin ella, entre 1,2 y 1,4 ms por envío. N01 pide 2.000 llegadas al día y la importación corre en el worker, sin nadie esperando.

**Qué se optimizó:** el destino del envío y la tarifa se leen ahora en una sola sentencia al registrar un evento. El candado compartido
sigue en la suya, anterior (ADR-040 §8, regla a). El plan no permite unir nada más.

**Condiciones:** sin otro ejecutor activo en las ocho tandas de la tabla: un vigilante miró cada segundo si entraba una suite o
compilación de cualquier proyecto y no vio ninguna. Carga de 2,4 a 4,2 al empezar y de 2,4 a 4,0 al terminar. Antes y después: 0 guías
`VOL…`.

**¿Sirve todavía la base?** Es de un día antes y la base local pasó de 4.211 a 14.216 eventos. Con el gancho del precio apagado
(`--precio sin-precio`), 600 filas dieron 3.30 s (rango 3.18-3.48 s; carga 3,0; sin intrusos), un 1,9 % sobre la base: es comparable. El
mismo control con 2.000 filas no se consiguió en una ventana quieta.

**Diferencia con la base:** con tarifa, las llegadas son de hoy y no de ayer, porque como `lucg_api` una tarifa no puede ser retroactiva.

**Cómo se repite** (desde `apps/api`; `--precio` admite `con-tarifa`, `sin-tarifa` y `sin-precio`):

```
lockf -k -t 3000 /tmp/lucg-pytest.lock uv run python -m tests.tarifas.medir_volumen importacion --filas 2000 --repetir 3 --precio con-tarifa
```

**Tandas descartadas**, todas porque entró una suite u otra tarea pesada de otro proyecto:

- De 15:44 a 15:48, antes: 600 sin tarifa 5.65 s y con tarifa 6.68 s; 2.000 con el gancho apagado 17.58 s, sin tarifa 24.14 s y con
  tarifa 26.70 s.
- 16:12, el control de 2.000, cortado. 16:25, 2.000 sin tarifa, antes: 13.55 s.
- 16:36, 16:37 y 16:39, 2.000 con tarifa, después: 13.40, 14.10 y 13.40 s. 16:44, el control de 2.000: 12.07 s (rango 10.79-13.16 s).
