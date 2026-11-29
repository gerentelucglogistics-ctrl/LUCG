#!/usr/bin/env python3
"""Regenera docs/glosario.md desde la skill lucg-dominio (fuente única; fase 0.2, plan 07, D-01b).

Sin argumentos escribe docs/glosario.md. Con --check compara en memoria y sale 1 si difiere (CI, job guardia).
Solo biblioteca estándar, Python 3.9+.
"""
import os
import re
import sys

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL = os.path.join(RAIZ, ".claude", "skills", "lucg-dominio", "SKILL.md")
SALIDA = os.path.join(RAIZ, "docs", "glosario.md")
ENCABEZADO = (
    "# Glosario\n"
    "Ver `.claude/skills/lucg-dominio/SKILL.md` (fuente única). Este archivo existe para lectores sin Claude Code y se\n"
    "regenera desde la skill en cada fase que cambie un término.\n"
    "\n"
    "Generado por `scripts/glosario.py`; no editar a mano.\n"
    "\n"
)


def generar():
    with open(SKILL, encoding="utf-8") as f:
        texto = f.read()
    cuerpo = re.sub(r"\A---\n.*?\n---\n", "", texto, count=1, flags=re.DOTALL).lstrip("\n")
    return ENCABEZADO + cuerpo


def main():
    esperado = generar()
    if "--check" in sys.argv[1:]:
        try:
            with open(SALIDA, encoding="utf-8") as f:
                actual = f.read()
        except OSError:
            actual = None
        if actual != esperado:
            print("glosario: desactualizado; corre python3 -I scripts/glosario.py")
            return 1
        print("glosario: OK")
        return 0
    with open(SALIDA, "w", encoding="utf-8") as f:
        f.write(esperado)
    print("glosario: escrito")
    return 0


if __name__ == "__main__":
    sys.exit(main())
