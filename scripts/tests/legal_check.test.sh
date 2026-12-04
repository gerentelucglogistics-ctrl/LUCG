#!/usr/bin/env bash
# Pruebas de legal_check.py con copias rotas de la fixture (fase 0.4). Sin red; cada caso muta una copia nueva.
set -euo pipefail
cd "$(dirname "$0")/../.."
FIX="scripts/tests/fixtures/legal"
FUERA="$(mktemp -d)"
trap 'rm -rf "$FUERA"' EXIT

falla=0
# espera <codigo> <descripcion> <palabra en la salida o ""> -- comando...
espera() {
  local codigo="$1" desc="$2" palabra="$3" salida real
  shift 4
  set +e
  salida="$("$@" 2>&1)"
  real=$?
  set -e
  if [ "$real" != "$codigo" ]; then
    echo "FALLA: $desc (esperaba $codigo, salió $real)" >&2
    falla=1
  elif [ -n "$palabra" ] && ! printf '%s' "$salida" | grep -qF -- "$palabra"; then
    echo "FALLA: $desc (la salida no contiene «$palabra»)" >&2
    falla=1
  fi
}

# Copia nueva de la fixture; deja la ruta en $D.
copia() {
  D="$FUERA/$1"
  mkdir -p "$D"
  cp -R "$FIX/." "$D/"
}

# Mutaciones sobre un archivo de la copia: mut <modo> <ruta relativa> [args].
MUT='
import re
import sys
modo, ruta = sys.argv[1], sys.argv[2]
t = open(ruta, encoding="utf-8").read()
if modo in ("cambiar", "cambiar_todo"):
    assert sys.argv[3] in t, "no está: " + sys.argv[3]
    t = t.replace(sys.argv[3], sys.argv[4], 1 if modo == "cambiar" else -1)
elif modo == "borrar":
    ls = t.split("\n")
    i = [k for k, l in enumerate(ls) if sys.argv[3] in l]
    assert i, "no está: " + sys.argv[3]
    del ls[i[0]]
    t = "\n".join(ls)
elif modo == "agregar":
    t = t.rstrip("\n") + "\n" + sys.argv[3] + "\n"
elif modo == "sin_hash":
    t = re.sub(r"[0-9a-f]{64}", "pendiente", t)
open(ruta, "w", encoding="utf-8").write(t)
'
mut() { local modo="$1" ruta="$2"; shift 2; python3 -I -c "$MUT" "$modo" "$D/$ruta" "$@"; }
corre() { LEGAL_RAIZ="$D" python3 -I scripts/tests/legal_check.py "$@"; }

L=docs/legal

# Copia intacta
copia intacta
espera 0 "copia intacta" "legal: OK (4 temas" -- corre
espera 0 "copia intacta con --cierre" "legal: OK" -- corre --cierre
espera 0 "copia intacta con --parcial" "legal (parcial): OK" -- corre --parcial
espera 0 "URL https en Fuentes (sin correo)" "" -- corre
copia ok-correo; mut agregar $L/riesgos.md "Escribir a [otro@ejemplo.co] es un marcador."
espera 0 "correo de ejemplo dentro de […]" "" -- corre

# C5 README
copia c5a; mut borrar $L/README.md "](pago-repartidores.md)"
espera 1 "README sin enlace a pago-repartidores.md" "README" -- corre
copia c5b; mut borrar $L/README.md "| D-14 "
espera 1 "trazabilidad sin D-14" "D-14" -- corre

# C2 Fuentes
copia c2a; mut cambiar $L/habilitacion-postal.md "[F1]" "[F1][F9]"
espera 1 "cita [F9] sin entrada" "F9" -- corre
copia c2b; mut cambiar $L/habilitacion-postal.md "consultado el " ""
espera 1 "fuente sin «consultado el»" "Fuentes" -- corre

# C1 Obligaciones y retención
copia c1a; mut cambiar $L/habilitacion-postal.md "| validar con abogado |" "| aprobado |"
espera 1 "estado «aprobado»" "estado" -- corre
copia c1b; mut cambiar $L/habilitacion-postal.md "Ejemplo de obligación uno" "Regla de IMILE"
espera 1 "IMILE en obligaciones" "IMILE" -- corre
copia c1c; mut borrar $L/datos-personales.md "| ARCHIVOS_ALIADOS "
espera 1 "retención sin ARCHIVOS_ALIADOS" "ARCHIVOS_ALIADOS" -- corre

# C3 Riesgos
copia c3a; mut cambiar $L/riesgos.md "| abogado |" "| ventas |"
espera 1 "a quién = ventas" "a quién" -- corre
copia c3b; mut borrar $L/riesgos.md "HP-01"
espera 1 "HP-01 sin fila en riesgos" "HP-01" -- corre
copia c3c; mut borrar $L/riesgos.md "| GL-01 |"
espera 1 "GL-01 fuera de las respuestas adoptadas" "GL-01" -- corre

# C4 Impacto
copia c4a; mut borrar $L/impacto-por-fase.md "| 6.4 |"
espera 1 "impacto sin la fase 6.4" "6.4" -- corre
copia c4b; mut cambiar $L/impacto-por-fase.md "campo de ejemplo" "campo de IMILE"
espera 1 "IMILE en impacto" "IMILE" -- corre

# C6 Preguntas
copia c6a; mut borrar $L/preguntas/gerencia.md "**Propuesta por defecto:**"
espera 1 "pregunta sin propuesta por defecto" "Propuesta" -- corre
copia c6b; mut cambiar_todo $L/preguntas/gerencia.md "Habilitación" "Permiso"; mut cambiar_todo $L/preguntas/gerencia.md "habilitación" "permiso"
espera 1 "GL-01 sin habilitación" "GL-01" -- corre

# C7 Textos
copia c7a; mut cambiar_todo $L/textos/autorizacion-repartidor.md "facultativ" "opcional"
espera 1 "autorización sin «facultativ»" "autorizacion-repartidor" -- corre
copia c7b; mut borrar $L/textos/politica-tratamiento.md "## 6. Vigencia"
espera 1 "política sin vigencia" "politica-tratamiento" -- corre

# C8 Datos
copia c8a; mut agregar $L/habilitacion-postal.md "Cuesta \$ 5.000 al mes."
espera 1 "monto en docs/legal" "monto" -- corre
copia c8b; mut agregar $L/habilitacion-postal.md "Escribir a persona@dominio.co para consultas."
espera 1 "correo fuera de marcadores" "correo" -- corre
copia c8c; printf 'x' > "$D/$L/acta/acta.pdf"
espera 1 "PDF bajo docs/legal" "PDF" -- corre

# C9 Dominio
copia c9a; mut cambiar_todo docs/dominio/especificacion-migracion-1.1.md "modalidad_legal" "otra_clave"
espera 1 "especificación sin modalidad_legal" "modalidad_legal" -- corre
copia c9b; mut cambiar_todo docs/dominio/riesgos-abiertos.md "docs/legal/riesgos.md" "otro archivo"
espera 1 "riesgos-abiertos sin enlace a docs/legal/riesgos.md" "riesgos-abiertos" -- corre

# C10 Acta
copia c10a; mut sin_hash .planning/phases/00.4-legal-y-contable/verificacion.md
espera 1 "Acta firmada sin hash" "Acta firmada" -- corre --cierre
espera 1 "Acta firmada sin hash también en modo normal" "Acta firmada" -- corre
copia c10b; mut borrar .planning/phases/00.4-legal-y-contable/verificacion.md "Acta firmada"
espera 1 "sin línea Acta firmada con --cierre" "Acta firmada" -- corre --cierre
espera 0 "sin línea Acta firmada sin --cierre" "" -- corre
copia c10c; mut sin_hash .planning/phases/00.4-legal-y-contable/verificacion.md
espera 0 "--parcial no evalúa la línea Acta firmada" "" -- corre --parcial

# Modo --parcial
copia p1; rm "$D/$L/pago-repartidores.md"
espera 0 "--parcial con pago-repartidores.md borrado" "legal (parcial): OK" -- corre --parcial
espera 1 "sin --parcial falta pago-repartidores.md" "pago-repartidores.md" -- corre
copia p2; mut cambiar_todo docs/dominio/especificacion-migracion-1.1.md "modalidad_legal" "otra_clave"
espera 0 "--parcial no evalúa la especificación 1.1" "" -- corre --parcial
espera 1 "sin --parcial falla modalidad_legal" "modalidad_legal" -- corre
copia p3; mut cambiar_todo docs/dominio/riesgos-abiertos.md "docs/legal/riesgos.md" "otro archivo"
espera 0 "--parcial no evalúa el enlace de riesgos-abiertos" "" -- corre --parcial
copia p4; rm -r "$D/$L/preguntas" "$D/$L/textos" "$D/$L/acta" "$D/$L/riesgos.md" "$D/$L/impacto-por-fase.md"
espera 0 "--parcial con solo temas y README" "" -- corre --parcial
mut cambiar $L/habilitacion-postal.md "| validar con abogado |" "| aprobado |"
espera 1 "--parcial sigue exigiendo el contrato de lo presente" "estado" -- corre --parcial

# Argumentos
copia a1
espera 2 "bandera desconocida" "uso" -- corre --cierr
espera 2 "--parcial y --cierre juntos" "uso" -- corre --parcial --cierre
copia a2; mut cambiar docs/dominio/especificacion-migracion-1.1.md "modalidad_legal" "modalidad_legal"
: > "$D/docs/dominio/especificacion-migracion-1.1.md"
espera 1 "especificación 1.1 vacía" "modalidad_legal" -- corre

[ "$falla" = 0 ] || exit 1
echo "legal_check: ok"
