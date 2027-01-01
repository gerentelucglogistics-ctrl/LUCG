set shell := ["bash", "-euo", "pipefail", "-c"]

default:
	@just --list

# Arranca Supabase local, API, worker y apps
dev:
	supabase start
	(cd apps/api && uv run uvicorn app.main:app --reload --port 8000) &
	(cd apps/api && PYTHONPATH=. uv run procrastinate --app app.jobs.worker.app worker) &
	pnpm -r --parallel dev

db-start:
	supabase start

db-stop:
	supabase stop

# Aplica migraciones y seed en local desde cero
db-reset:
	supabase db reset

# Crea una migración nueva: just migration nombre
migration nombre:
	supabase migration new {{nombre}}

# Aplica migraciones pendientes solo a la base local. Las bases alojadas solo las migra migrate.yml (D-16)
migrate:
	supabase migration up

# Crea el usuario de e2e en la base local (requiere SUPABASE_SECRET_KEY, E2E_USER_ADMIN, E2E_PASS_ADMIN)
sembrar-local:
	./scripts/sembrar-usuario-e2e.sh local

# Crea el usuario repartidor de prueba en la base local (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR, E2E_PASS_REPARTIDOR)
sembrar-local-repartidor:
	./scripts/sembrar-usuario-repartidor.sh local

# Crea el segundo repartidor de prueba en la base local (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_2, E2E_PASS_REPARTIDOR_2)
sembrar-local-repartidor-2:
	./scripts/sembrar-usuario-repartidor.sh local 2

# Repartidor de la compuerta 3.2 en Chromium (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_3, E2E_PASS_REPARTIDOR_3)
sembrar-local-repartidor-3:
	./scripts/sembrar-usuario-repartidor.sh local 3

# Repartidor de la compuerta 3.2 en WebKit (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_4, E2E_PASS_REPARTIDOR_4)
sembrar-local-repartidor-4:
	./scripts/sembrar-usuario-repartidor.sh local 4

# Repartidor de la compuerta de entrega 3.3 en Chromium (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_5, E2E_PASS_REPARTIDOR_5)
sembrar-local-repartidor-5:
	./scripts/sembrar-usuario-repartidor.sh local 5

# Repartidor de la compuerta de entrega 3.3 en WebKit (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_6, E2E_PASS_REPARTIDOR_6)
sembrar-local-repartidor-6:
	./scripts/sembrar-usuario-repartidor.sh local 6

# Repartidor de la compuerta de novedad 3.4 en Chromium (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_7, E2E_PASS_REPARTIDOR_7)
sembrar-local-repartidor-7:
	./scripts/sembrar-usuario-repartidor.sh local 7

# Repartidor de la compuerta de novedad 3.4 en WebKit (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_8, E2E_PASS_REPARTIDOR_8)
sembrar-local-repartidor-8:
	./scripts/sembrar-usuario-repartidor.sh local 8

# Repartidor del grupo del cierre de ruta 3.4 (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_9, E2E_PASS_REPARTIDOR_9)
sembrar-local-repartidor-9:
	./scripts/sembrar-usuario-repartidor.sh local 9

# Repartidor del grupo del cierre de ruta 3.4 (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_10, E2E_PASS_REPARTIDOR_10)
sembrar-local-repartidor-10:
	./scripts/sembrar-usuario-repartidor.sh local 10

# Repartidor del grupo del cierre de ruta 3.4 (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_11, E2E_PASS_REPARTIDOR_11)
sembrar-local-repartidor-11:
	./scripts/sembrar-usuario-repartidor.sh local 11

# Repartidor del grupo del conflicto 3.5 (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_12, E2E_PASS_REPARTIDOR_12)
sembrar-local-repartidor-12:
	./scripts/sembrar-usuario-repartidor.sh local 12

# Repartidor del grupo del conflicto 3.5 (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_13, E2E_PASS_REPARTIDOR_13)
sembrar-local-repartidor-13:
	./scripts/sembrar-usuario-repartidor.sh local 13

# Repartidor del grupo del conflicto 3.5 (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_14, E2E_PASS_REPARTIDOR_14)
sembrar-local-repartidor-14:
	./scripts/sembrar-usuario-repartidor.sh local 14

# Repartidor del grupo del cierre de ruta (ampliado en 3.5) (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_15, E2E_PASS_REPARTIDOR_15)
sembrar-local-repartidor-15:
	./scripts/sembrar-usuario-repartidor.sh local 15

# Repartidor del grupo del cierre de ruta (ampliado en 3.5) (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_16, E2E_PASS_REPARTIDOR_16)
sembrar-local-repartidor-16:
	./scripts/sembrar-usuario-repartidor.sh local 16

# Repartidor del grupo del cierre de ruta (ampliado en 3.5) (requiere SUPABASE_SECRET_KEY, E2E_USER_REPARTIDOR_17, E2E_PASS_REPARTIDOR_17)
sembrar-local-repartidor-17:
	./scripts/sembrar-usuario-repartidor.sh local 17

# Pruebas unitarias e integración (API) y unitarias (apps)
test:
	cd apps/api && uv run pytest -q --cov=app --cov-report=term-missing --cov-fail-under=70
	cd apps/api && uv run coverage report --include="app/modules/envios/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/conectores/imile/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/liquidacion/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/recepcion/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/etiquetas/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/bodega/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/inventario/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/vehiculos/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/hojas_ruta/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/dispositivos/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/sync/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/entregas/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/novedades/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/conflictos/*" --fail-under=100
	cd apps/api && uv run coverage report --include="app/modules/devoluciones/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/reportes/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/pqr/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/operacion/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/cruce/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/modules/tarifas/*" --fail-under=90
	cd apps/api && uv run coverage report --include="app/core/auth.py,app/core/permisos.py" --fail-under=90
	pnpm test

lint:
	cd apps/api && uv run ruff check && uv run ruff format --check && uv run mypy app
	pnpm lint && pnpm typecheck

# Playwright local
e2e:
	pnpm e2e

# Genera el cliente TypeScript desde la API local
gen-client:
	curl -sf http://localhost:8000/openapi.json > packages/api-client/openapi.json
	pnpm gen-client

# Importa un archivo IMILE con el mismo servicio que el endpoint (D-02): just importar-imile <archivo.xlsx> <cuenta>
# Ruta absoluta o relativa a apps/api; usa la base y el Storage de las variables del entorno (local por defecto)
importar-imile archivo cuenta:
	cd apps/api && uv run python -m app.modules.conectores.imile.cli "{{archivo}}" --cuenta "{{cuenta}}"

# Recalcula en el acto los hallazgos de calidad IMILE de una cuenta (D-11): just recalcular-calidad <cuenta> [--desde AAAA-MM-DD --hasta AAAA-MM-DD]
# Mismo servicio que el worker; imprime solo conteos por día
recalcular-calidad cuenta *args:
	cd apps/api && uv run python -m app.modules.conectores.imile.cli_calidad --cuenta "{{cuenta}}" {{args}}

# Carga repartidores, DA y tarifas desde un CSV privado (D-07): just cargar-repartidores <csv fuera del repo> <cuenta> <actor>
# Mismo servicio que la API, idempotente, nunca reasigna; imprime solo conteos
cargar-repartidores csv cuenta actor:
	cd apps/api && uv run python -m app.modules.liquidacion.cli_carga "{{csv}}" --cuenta "{{cuenta}}" --actor "{{actor}}"

# Genera en el acto los cargos que faltan de una cuenta (D-03): just liquidar-cargos <cuenta>
liquidar-cargos cuenta:
	cd apps/api && uv run python -m app.modules.liquidacion.cli_liquidacion generar --cuenta "{{cuenta}}"

# Cierra un periodo de liquidación con totales y huella (D-16): just cerrar-periodo <AAAA-MM> <actor>
cerrar-periodo periodo actor:
	cd apps/api && uv run python -m app.modules.liquidacion.cli_liquidacion cerrar --periodo "{{periodo}}" --actor "{{actor}}"

# Sube un archivo IMILE al API de dev por el endpoint y espera el reporte; nunca apunta a prod (lee .env.dev)
importar-imile-dev archivo cuenta:
	./scripts/importar-dev.sh "{{archivo}}" "{{cuenta}}"

# Corre el CLI en local con las variables del servicio api de Railway dev (token de dev del llavero);
# railway-dev.sh y el CLI rechazan «prod» (regla 9). Escribe solo por registrar_evento; comparar es de solo lectura.
#   just custodia-dev sembrar --cuenta <uuid> --actor-interno <usuario> --actor-repartidor <usuario>
#   just custodia-dev comparar [--cuenta <uuid>] [--limite 20]
# Verificación de la custodia por bulto en dev, solo dev (D-20 de 2.2): sembrar | comparar
custodia-dev *args:
	./scripts/railway-dev.sh run --service api -- sh -c 'cd apps/api && uv run python -m app.modules.envios.cli_custodia "$@"' custodia {{args}}

# Uso:
#   just recepcion-dev aceptar --ahora <ISO-8601 con zona>   (sin --ahora, la hora real)
# Aceptación tácita de actas con reloj inyectado, solo dev (D-12, D-15 de 2.3); el CLI se niega en prod
recepcion-dev *args:
	./scripts/railway-dev.sh run --service worker -- sh -c 'cd apps/api && uv run python -m app.modules.recepcion.cli "$@"' recepcion {{args}}

# Uso:
#   just reportes-dev emitir --cuenta <uuid> --dia AAAA-MM-DD [--ahora <ISO-8601 con zona>]
#   just reportes-dev estado [--cuenta <uuid>] --dia AAAA-MM-DD
#   just reportes-dev encendidas   (código 4 si hay encendida una cuenta que no es de prueba)
# Reporte diario a mano, solo dev (D-05, D-06 de 4.2); el CLI se niega en prod
reportes-dev *args:
	./scripts/railway-dev.sh run --service worker -- sh -c 'cd apps/api && uv run python -m app.modules.reportes.cli "$@"' reportes {{args}}

# Lee .env.dev; con --usuarios, además SUPABASE_SECRET_KEY y PRACTICA_USER_* / PRACTICA_PASS_*. Nunca prod
# Jornada de práctica en dev con datos ficticios (D-12 de 4.4): just sembrar-practica-dev <carpeta fuera del repo>
sembrar-practica-dev carpeta *args:
	./scripts/sembrar-practica.sh dev "{{carpeta}}" {{args}}

# La misma jornada en local, con la API y el worker arriba (variables: encabezado del script)
sembrar-practica-local carpeta *args:
	./scripts/sembrar-practica.sh local "{{carpeta}}" {{args}}

# Humo contra un entorno: just smoke dev | prod
smoke entorno:
	./scripts/smoke.sh {{entorno}}

# Cierre de fase: push, PR a dev, fusión con fusionar-dev.sh, despliegue a dev y pruebas contra dev
cierre-fase:
	./scripts/cierre-fase.sh

# Al cerrar la fase (tras el ciclo de docs): PR dev -> main del bot, fusión y enlace para aprobar prod (ADR-013)
promover-prod titulo:
	./scripts/promover-prod.sh "{{titulo}}"

# Fusiona en dev un PR del bot con los checks de D-14: just fusionar-dev 12
fusionar-dev pr:
	./scripts/fusionar-dev.sh {{pr}}

# Pruebas de scripts (guardia, compuerta, fusionar-dev, clasificar-cambios, registro, artefactos, provisión y siembra de usuarios, workflow de usuarios, dominio, legal, glosario, importar-dev, contrato de API, copias, restauración, siembra de práctica)
test-scripts:
	bash scripts/tests/guardia.test.sh
	bash scripts/tests/compuerta.test.sh
	node --test scripts/tests/compuerta-csv.test.ts
	bash scripts/tests/compuerta-3-1.test.sh
	bash scripts/tests/fusionar-dev.test.sh
	bash scripts/tests/clasificar-cambios.test.sh
	bash scripts/tests/registro-cerrado.test.sh
	bash scripts/tests/artefactos.test.sh
	bash scripts/tests/provisionar-usuario.test.sh
	bash scripts/tests/sembrar-usuario-e2e.test.sh
	bash scripts/tests/sembrar-cuentas-e2e.test.sh
	bash scripts/tests/provisionar-cuenta-imile.test.sh
	cd apps/api && uv run --frozen python -I ../../scripts/tests/usuarios_workflow_check.py
	bash scripts/tests/acta-pantallas.test.sh
	python3 -I scripts/tests/dominio_check.py
	python3 -I scripts/tests/legal_check.py
	python3 -I scripts/glosario.py --check
	bash scripts/tests/legal_check.test.sh
	bash scripts/tests/acta-legal.test.sh
	bash scripts/tests/importar-dev.test.sh
	bash scripts/tests/contrato-api.test.sh
	bash scripts/tests/respaldo.test.sh
	bash scripts/tests/sembrar-practica.test.sh
	bash scripts/tests/restaurar-ensayo.test.sh
	bash scripts/tests/compuerta-4-4.test.sh
	bash scripts/guias-pdf.sh --comprobar

# Guías en PDF por rol (D-11): sin rol genera las tres; just guias-pdf bodega
guias-pdf rol="":
	./scripts/guias-pdf.sh {{rol}}

# Auditoría de solo lectura de GitHub (entornos, bot, dev, main)
auditar-github:
	./scripts/auditar-github.sh
