# Verificación en dev — fase 1.1 Modelo

**Fecha:** 2026-12-04 · **Rama:** `fase/01.1-modelo` · **Veredicto gsd-verifier:** passed (6/6 criterios; `01.1-VERIFICATION.md`)

## Ciclo 1: código

| Evidencia | Valor |
|---|---|
| PR | https://github.com/gerentelucglogistics-ctrl/LUCG/pull/31 (CI verde) |
| Fusionado por | `lucglogisticsbot` con `scripts/fusionar-dev.sh` |
| Commit de fusión (release Sentry) | `b5a6022f29835791946dca7dee3bedffa893d42c` |
| Despliegue a dev con pruebas en dev | https://github.com/gerentelucglogistics-ctrl/LUCG/actions/runs/47299143773 |
| e2e-dev | 100 pruebas pasan, 1 se salta (preexistente). Las 4 de `envios-api.spec.ts` corrieron y pasaron: resolver inexistente 404 `REFERENCIA_NO_ENCONTRADA`, envío inexistente 404 `ENVIO_NO_ENCONTRADO`, referencia de 101 caracteres 422, sin token 401 |
| Sentry release y Schemathesis | En verde en el mismo run |

Nada contra prod ni `main`: sin `supabase db push`, sin `gh pr merge` a mano, sin PR a `main`.

## Base de dev (MCP de Supabase, solo lectura)

```
municipios 9 · zonas 9 · causas_novedad 9 (0 sin categoria) · tipos_receptor 10 · conceptos_cargo 7 · motivos_bloqueo 5
parametros.lucg_habilitacion_postal = null
últimas migraciones: 20261204000100 (0005_catalogos), 20261204000000 (0004_modelo)
```

## Pruebas locales y cobertura

- `uv run pytest -q`: 667 pruebas pasan. Cobertura global 98 %.
- `app/modules/envios`: 99 % (todos los archivos al 100 % salvo `esquemas.py` 98 % y `servicio.py` 99 %). CI exige 90 % desde esta fase.
- ruff check, ruff format --check, mypy strict, `pnpm typecheck`, `pnpm lint`, `pnpm test`, `dominio_check.py` en verde.
- Cada ola pasó por `/simplify` y `/code-review`; las correcciones están en la sección «Correcciones del code-review» de cada SUMMARY.

## Supuestos por confirmar con LUCG

- Plazo IMILE: 2 días calendario con corte 23:59 (G-02); `calcular_fecha_limite` solo se fija con IMILE_LLEGADA desde el estado inicial (plan 05).
- `motivos_bloqueo` iniciales con «por confirmar: bodega» (A3) y alias de catálogos (A2) (plan 04).
- `tarifas_repartidor` sin `cuenta_id` (L-03, ADR-012).
- `derivar_estado` usa el `evento_facturable` del contrato vigente; si el contrato cambia, la derivación histórica no se recalcula (plan 05, límite documentado).
- Un código de bulto o referencia de otro envío de la cuenta responde 409 `CODIGO_DE_OTRO_ENVIO`; la reconciliación de `envio_nuevo` sobre un envío existente queda para 1.2 (plan 06).
- La CORRECCION la registran solo coordinador y superadministrador, con motivo y auditoría (D-10, plan 08).
- Las cuentas cliente ven el detalle del envío sin actor, dispositivo, ubicación ni custodia del repartidor (adición al threat model, ola 6).

## Preguntas abiertas para el discuss de 1.2

- IMILE_LLEGADA sobre un envío en GUIA_CREADA (creado por RELACION_IMPORTADA) no tiene fila en la matriz: hoy queda sin cambio con `CONFLICTO_CONECTOR`.
- IMILE_LLEGADA después de IMILE_ENTREGA (entrega reportada antes que la llegada): hoy también conflicto.
- El nivel `referencia` del resolvedor busca por valor sin mirar el tipo.
