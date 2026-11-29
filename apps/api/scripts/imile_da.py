"""Cabeceras de los Excel IMILE y propuesta de cruce DA ↔ repartidores (D-21, D-22).

Uso (desde apps/api):
    uv run python scripts/imile_da.py --cabeceras <archivo.xlsx>...
    uv run python scripts/imile_da.py --repartidores <privado>/repartidores.csv \\
        --salida <privado>/propuesta-cruce.csv <entregas.xlsx>...

Garantías:
- Herramienta local: nunca corre en CI con datos reales.
- Solo imprime cabeceras, conteos por etiqueta (Signer Relationship, Data source) y conteos
  agregados; nunca nombres de DA, de personas ni guías. La propuesta (con nombres) va solo
  a un archivo fuera del repo.
- Códigos de salida: 0 ok, 1 fallo cerrado, 2 uso incorrecto.
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

from imile_comun import CABECERAS_ENTREGAS, CABECERAS_LLEGADA, dentro_del_repo, normalizar
from openpyxl import load_workbook

CABECERA_CSV = "da_normalizado,variantes,filas,repartidor,distancia,confirmado"
MAX_DISTANCIA = 2
ETIQUETAS = ("Signer Relationship", "Data source")


class Fallo(Exception):
    """Fallo cerrado: el mensaje nunca incluye valores de celdas."""


def aviso(mensaje: str) -> None:
    print(f"imile: {mensaje}", file=sys.stderr)


def distancia(a: str, b: str) -> int:
    """Distancia de Levenshtein."""
    previa = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        actual = [i]
        for j, cb in enumerate(b, start=1):
            actual.append(min(previa[j] + 1, actual[j - 1] + 1, previa[j - 1] + (ca != cb)))
        previa = actual
    return previa[-1]


def tipo_de_archivo(cabeceras: set[str]) -> str:
    if CABECERAS_LLEGADA <= cabeceras:
        return "llegada"
    if CABECERAS_ENTREGAS <= cabeceras:
        return "entregas"
    return "no reconocido"


def _cabeceras(archivos: list[str]) -> int:
    for ruta in archivos:
        wb = load_workbook(ruta, read_only=True, data_only=True)
        for ws in wb.worksheets:
            filas = ws.iter_rows(values_only=True)
            cab = [str(v) if v is not None else "" for v in next(filas, ())]
            cuerpo = list(filas)
            print(
                f"imile: {Path(ruta).name} hoja {ws.title!r}: {len(cab)} columnas, "
                f"{tipo_de_archivo(set(cab))}"
            )
            print(f"imile:   cabeceras: {' | '.join(cab)}")
            for etiqueta in ETIQUETAS:
                if etiqueta in cab:
                    k = cab.index(etiqueta)
                    cuenta = Counter(str(f[k]) for f in cuerpo if len(f) > k and f[k] is not None)
                    detalle = ", ".join(f"{v}: {n}" for v, n in sorted(cuenta.items()))
                    print(f"imile:   {etiqueta}: {detalle}")
        wb.close()
    return 0


def _das(archivos: list[str]) -> dict[str, tuple[set[str], int]]:
    """DA normalizado -> (variantes crudas, filas)."""
    das: dict[str, tuple[set[str], int]] = {}
    for ruta in archivos:
        wb = load_workbook(ruta, read_only=True, data_only=True)
        for ws in wb.worksheets:
            filas = ws.iter_rows(values_only=True)
            cab = [str(v) if v is not None else "" for v in next(filas, ())]
            if "DA" not in cab:
                continue
            k = cab.index("DA")
            for f in filas:
                if len(f) <= k or f[k] is None or not normalizar(str(f[k])):
                    continue
                crudo = str(f[k])
                variantes, n = das.get(normalizar(crudo), (set(), 0))
                variantes.add(crudo)
                das[normalizar(crudo)] = (variantes, n + 1)
        wb.close()
    return das


def _cruce(args: argparse.Namespace) -> int:
    lista_p, salida_p = Path(args.repartidores), Path(args.salida)
    for ruta in (lista_p, salida_p):
        if dentro_del_repo(ruta):
            raise Fallo("la lista de repartidores y la salida deben estar fuera del repo")
    with lista_p.open(encoding="utf-8", newline="") as f:
        nombres = [r["nombre"] for r in csv.DictReader(f) if r.get("nombre")]
    candidatos = [(n, normalizar(n)) for n in nombres]
    das = _das(args.archivos)
    con_candidato = 0
    salida_p.parent.mkdir(parents=True, exist_ok=True)
    with salida_p.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(CABECERA_CSV.split(","))
        for norm, (variantes, filas) in sorted(das.items()):
            mejor, d = "", ""
            if candidatos:
                nombre, dist = min(((n, distancia(norm, c)) for n, c in candidatos), key=lambda t: t[1])
                if dist <= MAX_DISTANCIA:
                    mejor, d = nombre, str(dist)
                    con_candidato += 1
            w.writerow([norm, len(variantes), filas, mejor, d, ""])
    print(f"imile: DA distintos: {len(das)}")
    print(f"imile: con candidato a distancia <= {MAX_DISTANCIA}: {con_candidato}")
    print(f"imile: sin candidato: {len(das) - con_candidato}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="imile_da", description=__doc__)
    p.add_argument("--cabeceras", action="store_true")
    p.add_argument("--repartidores", metavar="CSV")
    p.add_argument("--salida", metavar="CSV")
    p.add_argument("archivos", nargs="*")
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.cabeceras and args.archivos and not args.repartidores:
            return _cabeceras(args.archivos)
        if args.repartidores and args.salida and args.archivos and not args.cabeceras:
            return _cruce(args)
        aviso("uso: ver el docstring del módulo")
        return 2
    except Fallo as e:
        aviso(f"fallo cerrado: {e}")
        return 1
    except (OSError, KeyError, ValueError) as e:
        aviso(f"fallo cerrado: {type(e).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
