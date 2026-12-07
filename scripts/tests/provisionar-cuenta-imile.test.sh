#!/usr/bin/env bash
# Regresión de scripts/provisionar-cuenta-imile.sh (ADR-019, T-01.5-39). Sin red ni Supabase: un `supabase` falso antepuesto
# al PATH guarda el SQL recibido por -f y los argumentos, y responde con los conteos del guion (FALSO_CUENTA, FALSO_CONTRATO).
# Comprueba validación de entradas, idempotencia del SQL (where not exists), reglas G-02 y que la salida no muestra el operador.
set -uo pipefail
cd "$(dirname "$0")/../.."
S=scripts/provisionar-cuenta-imile.sh
RAZON_PRUEBA="Operador Postal de Prueba S.A.S."
NIT_PRUEBA="900123456-7"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/bin"

cat > "$tmp/bin/supabase" <<'FALSO'
#!/usr/bin/env bash
# supabase falso: registra los argumentos y copia el archivo de -f; responde como `--agent no --output-format json`.
echo "$*" > "$FALSO_LOG.args"
while [ $# -gt 0 ]; do
  case "$1" in
    -f) cp "$2" "$FALSO_LOG.sql"; shift 2 ;;
    *) shift ;;
  esac
done
printf '[{"contrato_creado": %s, "cuenta_creada": %s}]\n' "${FALSO_CONTRATO:-0}" "${FALSO_CUENTA:-0}"
FALSO
chmod +x "$tmp/bin/supabase"

fallos=0
total=0

# correr VAR=valor... bash script args: corre el script con el PATH falso; deja salida+errores en $tmp/out y el SQL en $tmp/log.sql
correr() {
  rm -f "$tmp/log.sql" "$tmp/log.args"
  env -u OPERADOR_RAZON_SOCIAL -u OPERADOR_NIT -u SUPABASE_ACCESS_TOKEN -u REF \
    PATH="$tmp/bin:$PATH" FALSO_LOG="$tmp/log" "$@" > "$tmp/out" 2>&1
}

caso() { # nombre rc_esperado rc_obtenido
  total=$((total + 1))
  if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FALLA $1 (esperado $2, obtenido $3)"; fallos=$((fallos + 1)); fi
}

afirmar() { # nombre condicion(0/1)
  total=$((total + 1))
  if [ "$2" = 0 ]; then echo "ok   $1"; else echo "FALLA $1"; fallos=$((fallos + 1)); fi
}

VALIDO=(OPERADOR_RAZON_SOCIAL="$RAZON_PRUEBA" OPERADOR_NIT="$NIT_PRUEBA")

correr "${VALIDO[@]}" bash "$S" staging; caso "entorno fuera de dev|prod|local" 1 $?
correr "${VALIDO[@]}" bash "$S"; caso "sin entorno" 1 $?
correr OPERADOR_RAZON_SOCIAL="$RAZON_PRUEBA" OPERADOR_NIT="900123456" bash "$S" local; caso "NIT sin dígito de verificación" 1 $?
correr OPERADOR_RAZON_SOCIAL="$RAZON_PRUEBA" OPERADOR_NIT="90012-3" bash "$S" local; caso "NIT corto" 1 $?
correr OPERADOR_RAZON_SOCIAL="$RAZON_PRUEBA" OPERADOR_NIT="900123456-7; drop" bash "$S" local; caso "NIT con punto y coma" 1 $?
correr OPERADOR_RAZON_SOCIAL="Operador O'Brien" OPERADOR_NIT="$NIT_PRUEBA" bash "$S" local; caso "razón social con comilla" 1 $?
correr OPERADOR_RAZON_SOCIAL="Operador; drop table app.cuentas" OPERADOR_NIT="$NIT_PRUEBA" bash "$S" local; caso "razón social con punto y coma" 1 $?
correr OPERADOR_RAZON_SOCIAL="ab" OPERADOR_NIT="$NIT_PRUEBA" bash "$S" local; caso "razón social corta" 1 $?
correr OPERADOR_NIT="$NIT_PRUEBA" bash "$S" local; caso "sin razón social" 1 $?
afirmar "sin SQL cuando la entrada no es válida" "$([ ! -f "$tmp/log.sql" ]; echo $?)"
correr "${VALIDO[@]}" bash "$S" prod; caso "prod sin SUPABASE_ACCESS_TOKEN" 1 $?
correr "${VALIDO[@]}" SUPABASE_ACCESS_TOKEN=x bash "$S" dev; caso "dev sin REF" 1 $?

# Entradas válidas, local: SQL idempotente con las reglas del seed y el operador escapado.
correr "${VALIDO[@]}" FALSO_CUENTA=1 FALSO_CONTRATO=1 bash "$S" local; caso "local con entradas válidas" 0 $?
afirmar "salida: creada y creado" "$(grep -qx 'cuenta IMILE: creada; contrato: creado' "$tmp/out"; echo $?)"
afirmar "SQL con where not exists para la cuenta" "$(grep -q "select 'ALIADO', 'IMILE' where not exists" "$tmp/log.sql"; echo $?)"
afirmar "SQL con where not exists para el contrato" "$(grep -A3 'from cuenta, hoy' "$tmp/log.sql" | grep -q 'where not exists'; echo $?)"
afirmar "SQL con SUBCONTRATISTA" "$(grep -q "'SUBCONTRATISTA'" "$tmp/log.sql"; echo $?)"
afirmar "SQL con plazo_dias 2 y corte fin_de_dia" "$(grep -q '"plazo_dias":2,' "$tmp/log.sql" && grep -q '"plazo_corte":"fin_de_dia"' "$tmp/log.sql"; echo $?)"
afirmar "SQL con multa y flete en null" "$(grep -q '"multa":{"tipo":null,"valor":null}' "$tmp/log.sql" && grep -q '"flete_por_envio":null' "$tmp/log.sql"; echo $?)"
afirmar "SQL con el operador como JSON" "$(grep -qF "'{\"razon_social\":\"$RAZON_PRUEBA\",\"nit\":\"$NIT_PRUEBA\"}'::jsonb" "$tmp/log.sql"; echo $?)"
afirmar "SQL sin el operador ficticio del seed" "$([ -f "$tmp/log.sql" ] && ! grep -q 'ficticio' "$tmp/log.sql"; echo $?)"
afirmar "local sin --remote" "$([ -f "$tmp/log.args" ] && ! grep -q -- '--remote' "$tmp/log.args"; echo $?)"
afirmar "salida sin razón social ni NIT" "$([ -s "$tmp/out" ] && ! grep -qF -e "$RAZON_PRUEBA" -e "$NIT_PRUEBA" "$tmp/out"; echo $?)"

# Segunda corrida (ya existe todo) y remoto.
correr "${VALIDO[@]}" SUPABASE_ACCESS_TOKEN=x REF=abcdefghijklmnop bash "$S" dev; caso "dev con entradas válidas" 0 $?
afirmar "salida: ya existía y ya vigente" "$(grep -qx 'cuenta IMILE: ya existía; contrato: ya vigente' "$tmp/out"; echo $?)"
afirmar "dev con --remote=REF y --yes" "$(grep -q -- '--remote=abcdefghijklmnop --yes' "$tmp/log.args"; echo $?)"
afirmar "salida remota sin razón social, NIT ni REF" "$([ -s "$tmp/out" ] && ! grep -qF -e "$RAZON_PRUEBA" -e "$NIT_PRUEBA" -e abcdefghijklmnop "$tmp/out"; echo $?)"

echo "${total} casos, ${fallos} fallos"
[ "$fallos" = 0 ]
