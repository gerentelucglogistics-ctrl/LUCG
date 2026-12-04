"""Arma el markdown del acta de pantallas desde indice.json. Uso: acta-pantallas-md.py <indice.json> <commit> <firma.md>

Solo stdlib. Una sección por pantalla; dentro, capturas en orden de estado y de proyecto. Imprime a stdout.
"""

import json
import sys

indice, commit, firma = sys.argv[1:4]
entradas = json.load(open(indice, encoding="utf-8"))
ESTADOS = ["normal", "cargando", "vacio", "error", "sin-conexion"]
PROYECTOS = ["acta-consola", "acta-consola-movil", "acta-pwa-android", "acta-pwa-iphone"]
APPS = [("consola", "Consola"), ("pwa", "Aplicación del repartidor")]


def llave(e):
    est = ESTADOS.index(e["estado"]) if e["estado"] in ESTADOS else len(ESTADOS)
    proy = PROYECTOS.index(e["proyecto"]) if e["proyecto"] in PROYECTOS else len(PROYECTOS)
    return (e["orden"], est, e["estado"], proy, e["proyecto"])


def por_pantalla(app):
    pantallas = {}
    for e in sorted((e for e in entradas if e["app"] == app), key=llave):
        pantallas.setdefault(e["pantalla"], []).append(e)
    return pantallas


print("# Acta de pantallas · fase 0.3\n")
print(f"Versión del repositorio: `{commit}`\n")
print("Ambiente de las capturas: dev.\n")
print("- Consola: https://app-dev.lucglogistics.com")
print("- Aplicación del repartidor: https://repartidor-dev.lucglogistics.com\n")
print("## Índice\n")
for app, titulo in APPS:
    pantallas = por_pantalla(app)
    if not pantallas:
        continue
    print(f"**{titulo}**\n")
    for i, lista in enumerate(pantallas.values(), 1):
        print(f"{i}. {lista[0]['nombre']}")
    print()
for app, titulo in APPS:
    for lista in por_pantalla(app).values():
        nombre = lista[0]["nombre"]
        print(f"## {titulo} · {nombre}\n")
        for e in lista:
            print(f"**Estado: {e['estado']} · {e['proyecto']}**\n")
            print(f"![{nombre} · {e['estado']} · {e['proyecto']}]({e['archivo']})\n")
print(open(firma, encoding="utf-8").read())
