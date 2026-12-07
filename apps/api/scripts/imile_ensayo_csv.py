"""CSV sintético de equivalencias para el ensayo local de la compuerta H1 (plan 1.5-13, D-12).

Uso (desde apps/api):
    uv run python scripts/imile_ensayo_csv.py --salida <fuera-del-repo>/eq.csv [--omitir N] <entregas.xlsx>...

Lee los DA distintos (normalizados con la regla 5) de los Excel de entregas y escribe un CSV con la
cabecera del CSV privado de equivalencias (`nombre,tipo_documento,numero_documento,da,no_liquidable_motivo`):
- el primer DA en orden alfabético lleva `no_liquidable_motivo` y ningún repartidor;
- cada DA siguiente tiene un repartidor ficticio «Repartidor Ensayo N» (CC, documento ficticio); los dos
  últimos comparten repartidor para ejercitar la búsqueda por documento;
- `--omitir N` deja fuera las N últimas filas con repartidor (el DA queda sin fila: fallo controlado).

Garantías:
- Herramienta local con las fixtures anonimizadas; una salida dentro del repo se rechaza (falla cerrado).
- stdout solo lleva conteos: `filas=… omitidas=…`; nunca nombres de DA.
- Códigos de salida: 0 ok, 1 fallo cerrado, 2 uso incorrecto.
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from imile_comun import CABECERAS_ENTREGAS, Fallo, dentro_del_repo, ejecutar, hojas, normalizar

CABECERA = ["nombre", "tipo_documento", "numero_documento", "da", "no_liquidable_motivo"]
MOTIVO = "ensayo local no liquidable"


def _das(archivos: list[str]) -> list[str]:
    """DA distintos normalizados, en orden alfabético."""
    vistos: set[str] = set()
    for ruta in archivos:
        with hojas(ruta) as libro:
            for _titulo, cab, filas in libro:
                if not CABECERAS_ENTREGAS <= set(cab) or "DA" not in cab:
                    continue
                k = cab.index("DA")
                for f in filas:
                    da = normalizar(str(f[k])) if len(f) > k and f[k] is not None else ""
                    if da:
                        vistos.add(da)
    return sorted(vistos)


def _filas(das: list[str], omitir: int) -> tuple[list[list[str]], int]:
    if not das:
        raise Fallo("los archivos no traen ningún DA")
    liquidables = das[1:]
    if omitir > len(liquidables):
        raise Fallo("--omitir supera los DA con repartidor")
    filas = [["", "", "", das[0], MOTIVO]]
    for n, da in enumerate(liquidables, start=1):
        # Los dos últimos comparten repartidor: un solo documento para dos nombres de IMILE.
        numero = n - 1 if n == len(liquidables) and len(liquidables) > 1 else n
        filas.append([f"Repartidor Ensayo {numero}", "CC", f"9{numero:09d}", da, ""])
    return (filas[: len(filas) - omitir] if omitir else filas), omitir


def _escribir(args: argparse.Namespace) -> int:
    salida = Path(args.salida)
    if dentro_del_repo(salida):
        raise Fallo("la salida debe estar fuera del repo")
    if args.omitir < 0:
        raise Fallo("--omitir no puede ser negativo")
    filas, omitidas = _filas(_das(args.entregas), args.omitir)
    salida.parent.mkdir(parents=True, exist_ok=True)
    with salida.open("w", encoding="utf-8", newline="") as f:
        escritor = csv.writer(f)
        escritor.writerow(CABECERA)
        escritor.writerows(filas)
    print(f"filas={len(filas)} omitidas={omitidas}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="imile_ensayo_csv", description=__doc__)
    p.add_argument("entregas", nargs="+", metavar="XLSX")
    p.add_argument("--salida", required=True, metavar="CSV")
    p.add_argument("--omitir", type=int, default=0, metavar="N")
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 2
    return ejecutar(lambda: _escribir(args))


if __name__ == "__main__":
    raise SystemExit(main())
