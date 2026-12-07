#!/usr/bin/env bash
# Paso 0 del arranque (ADR-019, runbook arranque-prod): cuenta ALIADO «IMILE» y su contrato SUBCONTRATISTA, idempotente.
# Uso: OPERADOR_RAZON_SOCIAL=... OPERADOR_NIT=... [SUPABASE_ACCESS_TOKEN=... REF=...] \
#        ./scripts/provisionar-cuenta-imile.sh dev|prod|local
# - local: `supabase db query` contra la base local. dev|prod: `--remote=$REF` por la Management API (SUPABASE_ACCESS_TOKEN).
# - Reglas del contrato = las del seed (G-02): plazo 2 días, corte fin_de_dia; multa y flete en null (D-09, ningún monto
#   inventado). El operador responsable (razón social y NIT del operador habilitado) es entrada validada, nunca del seed.
# - Correrlo dos veces no crea otra cuenta ni otro contrato vigente (`where not exists`).
# - Nunca imprime la razón social, el NIT ni ids: solo «cuenta IMILE: creada|ya existía; contrato: creado|ya vigente».
set -euo pipefail
ENTORNO="${1:-}"
case "$ENTORNO" in
  dev|prod|local) ;;
  *) echo "Entorno no permitido: '${ENTORNO}'. Solo dev, prod o local." >&2; exit 1 ;;
esac
RAZON="${OPERADOR_RAZON_SOCIAL:-}"
NIT="${OPERADOR_NIT:-}"
# Listas blancas estrictas: sin comillas, punto y coma ni barras (T-01.5-39). Los mensajes nombran la variable, no su valor.
RE_RAZON='^[A-Za-zÁÉÍÓÚÑÜáéíóúñü0-9 .,&()-]{3,120}$'
RE_NIT='^[0-9]{6,12}-[0-9]$'
[[ "$RAZON" =~ $RE_RAZON ]] \
  || { echo "OPERADOR_RAZON_SOCIAL no válida (3 a 120 letras, números, espacio y . , & ( ) -)" >&2; exit 1; }
[[ "$NIT" =~ $RE_NIT ]] || { echo "OPERADOR_NIT no válido (formato 900123456-7)" >&2; exit 1; }
if [ "$ENTORNO" != "local" ]; then
  [ -n "${SUPABASE_ACCESS_TOKEN:-}" ] || { echo "SUPABASE_ACCESS_TOKEN requerido" >&2; exit 1; }
  [ -n "${REF:-}" ] || { echo "REF (SUPABASE_PROJECT_REF) requerido en el entorno ${ENTORNO}" >&2; exit 1; }
fi

# Literal SQL con comillas simples duplicadas (defensa además de la lista blanca). Con sed y no con ${1//...}: en bash 3.2
# (macOS) ese reemplazo conserva las barras invertidas.
literal() { printf "'%s'" "$(printf '%s' "$1" | sed "s/'/''/g")"; }
OPERADOR=$(jq -cn --arg r "$RAZON" --arg n "$NIT" '{razon_social:$r,nit:$n}')
# Copia literal de las reglas de supabase/seed.sql (G-02); si cambian allá, cambian aquí.
REGLAS='{"intentos_max":3,"intentos_ventana_dias":3,"plazo_dias":2,"plazo_habiles":false,"plazo_corte":"fin_de_dia","multa":{"tipo":null,"valor":null},"riesgo_perdido_dias":null,"semaforo_amarillo_horas":24,"pqr_plazo_habiles":15,"pqr_recurso_plazo_habiles":15,"evidencias_requeridas":["foto"],"receptores_permitidos":["DESTINATARIO","FAMILIAR","HIJO","PADRE","AMIGO","AUTORIZADO","PORTERIA","VECINO","OTRO"],"firma_delegada_permitida":false,"recaudo_permitido":false,"evento_facturable":"ENTREGADO","flete_por_envio":null,"controles_calidad":{"WEB_SIN_APP":{"activo":true},"SIN_COORDENADAS":{"activo":true},"MISMO_PUNTO":{"activo":true,"max_por_dia":5,"radio_m":20},"RAFAGA":{"activo":true,"min_segundos":60},"RECEPTOR_OTROS_SIN_NOMBRE":{"activo":true},"FUERA_HORARIO":{"activo":true,"desde":"06:00","hasta":"21:00"},"OFFLINE_TARDIO":{"activo":true,"max_horas":6},"MUNICIPIO_DISTINTO":{"activo":true}}}'

sql=$(mktemp)
trap 'rm -f "$sql"' EXIT
# Una sola sentencia: los CTE de escritura ven la misma instantánea y el select final dice qué se creó.
cat > "$sql" <<SQL
with existente as (
  select id from app.cuentas where tipo = 'ALIADO' and nombre = 'IMILE' order by creado_en limit 1
), cuenta_nueva as (
  insert into app.cuentas (tipo, nombre)
  select 'ALIADO', 'IMILE' where not exists (select 1 from existente)
  returning id
), cuenta as (
  select id from existente union all select id from cuenta_nueva
), hoy as (
  select (now() at time zone 'America/Bogota')::date as d
), contrato_nuevo as (
  insert into app.contratos (cuenta_id, vigente_desde, modalidad_legal, operador_responsable, reglas)
  select cuenta.id, hoy.d, 'SUBCONTRATISTA', $(literal "$OPERADOR")::jsonb, $(literal "$REGLAS")::jsonb
  from cuenta, hoy
  where not exists (
    select 1 from app.contratos c
    where c.cuenta_id = cuenta.id and (c.vigente_hasta is null or c.vigente_hasta >= hoy.d)
  )
  returning id
)
select (select count(*) from cuenta_nueva) as cuenta_creada, (select count(*) from contrato_nuevo) as contrato_creado;
SQL

destino=()
[ "$ENTORNO" = "local" ] || destino=(--remote="$REF" --yes)
res=$(supabase db query ${destino[@]+"${destino[@]}"} --agent no --output-format json -f "$sql")
fila=$(jq -c '(if type == "array" then . else .rows end)[0]' <<<"$res")
cuenta=$(jq -r 'if .cuenta_creada == 1 then "creada" else "ya existía" end' <<<"$fila")
contrato=$(jq -r 'if .contrato_creado == 1 then "creado" else "ya vigente" end' <<<"$fila")
echo "cuenta IMILE: ${cuenta}; contrato: ${contrato}"
