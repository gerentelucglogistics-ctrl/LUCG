# Fixtures IMILE anonimizadas

Archivos: `llegada.xlsx`, `entregas_mes.xlsx`, `entregas_dia.xlsx`. Los valida `tests/test_fixtures_imile.py`
contra la skill `imile-conector`. Ninguno contiene datos reales de personas.

## Origen

Excel reales de IMILE entregados por LUCG en la fase 0.2. Los originales viven en la carpeta privada de LUCG
(`<privado>`), nunca en el repo.

## Técnica (`apps/api/scripts/imile_anonimizar.py`, marca `lucg-anonimizar-imile`)

- Identificadores (guías, pedidos, dispositivos, UUID): HMAC-SHA256 con una clave privada, con el mismo formato
  y largo que el original; inyectivo (una colisión detiene la corrida).
- Personas (repartidores, operadores, receptores, firmantes): alias secuenciales (`Repartidor 01`, `Persona 0001`)
  desde una tabla privada. Las variantes de un mismo repartidor confirmado comparten alias canónico.
- Coordenadas: desplazamiento con clave por coordenada.
- Columnas con teléfonos, documentos, direcciones o texto libre: vaciadas. Libro nuevo sin metadatos; el
  `creator` es la marca del anonimizador y `description` lleva el hash del contenido.
- La clave HMAC, el mapa de alias, las equivalencias y `nombres.txt` viven en `<privado>`; no son variable de
  entorno ni secreto de GitHub.

## Muestra

| Archivo | Filas | Notas |
|---------|-------|-------|
| `llegada.xlsx` | 219 | Un día completo de llegada |
| `llegada_e2e_cuenta_b.xlsx` | 1 | Sintética (plan 2.1-17): una fila de `llegada.xlsx` con guía `E2E-GUIA-B-0001`; `scripts/sembrar-cuentas-e2e.sh` la sube a la cuenta «E2E Cuenta B» en dev |
| `entregas_dia.xlsx` | 13 | Un día completo; todas las guías cruzan con la llegada |
| `entregas_mes.xlsx` | 503 | 500 filas de 2 días del mes (`--dias` y `--max-filas 500`) más 3 sintéticas; ninguna guía cruza con la llegada (casos `sin_llegada_registrada`) |

El mes completo anonimizado (1586 filas) queda en `<privado>` para la compuerta de H1.

## Filas sintéticas derivadas

Cada una copia una fila ya anonimizada y cambia solo los campos del control (`--derivar`, función
`derivar_caso`), con guía y pedido seudónimos nuevos salvo donde se indica.

| Archivo | Control | Filas |
|---------|---------|-------|
| `entregas_mes.xlsx` | OFFLINE_TARDIO (`Offline Delivered time` 7 h antes de la entrega) | 1 |
| `entregas_mes.xlsx` | RECEPTOR_OTROS_SIN_NOMBRE (`otros` sin `Signer Name`) | 1 |
| `entregas_mes.xlsx` | Variante de DA (mismo alias en mayúsculas y con espacio final; regla 5) | 1 |
| `entregas_dia.xlsx` | MUNICIPIO_DISTINTO (`Recipient City` cambiada en una fila existente, conserva su guía para cruzar con la llegada) | 1 (alterada, no agregada) |

Los demás controles (SIN_COORDENADAS, WEB_SIN_APP, FUERA_HORARIO, RAFAGA, MISMO_PUNTO, fuera de cobertura) tienen
casos reales. Las variantes de DA no existen en los Excel reales de esta muestra: la variante es una deformación
sintética de la misma clase que las reales (mayúsculas, espacios).

## Regenerar

Desde `apps/api`, con la carpeta privada:

```
uv run python scripts/imile_anonimizar.py --clave <privado>/clave.bin --alias <privado>/alias.csv \
    --equivalencias <privado>/equivalencias.csv [--dias AAAA-MM-DD,...] [--max-filas N] \
    [--derivar CONTROL,...] <original.xlsx> <salida.xlsx>
uv run python scripts/imile_anonimizar.py --verificar <privado>/nombres.txt tests/fixtures/imile/*.xlsx
```

Antes de versionar: `--verificar` debe dar 0 coincidencias.
