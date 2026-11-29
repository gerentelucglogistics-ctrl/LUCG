#!/usr/bin/env bash
# Hook PreToolUse (Bash): envoltorio de la guardia del agente (ADR-009). La lógica está en guardia_prod.py (Python >= 3.9, solo biblioteca estándar).
# Regresión: scripts/tests/guardia.test.sh. Falla cerrado: en PreToolUse solo la salida 2 bloquea, así que cualquier salida del
# intérprete distinta de 0 (error de sintaxis, de importación, versión sin soporte) se convierte en 2; no hay exec. No es frontera de seguridad (R1).
command -v python3 >/dev/null 2>&1 || { echo "Bloqueado: falta python3; la guardia falla cerrado." >&2; exit 2; }
python3 -I "$(dirname "$0")/guardia_prod.py"
rc=$?
[ "$rc" -eq 0 ] && exit 0
[ "$rc" -eq 2 ] || echo "Bloqueado: la guardia falló (rc=$rc); falla cerrado." >&2
exit 2
