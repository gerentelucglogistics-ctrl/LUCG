"""Anonimizador local de los Excel de IMILE (D-06, D-22).

Uso (desde apps/api):
    uv run python scripts/imile_anonimizar.py --generar-clave <privado>/clave.bin
    uv run python scripts/imile_anonimizar.py --clave <privado>/clave.bin --alias <privado>/alias.csv \\
        [--equivalencias <privado>/equivalencias.csv] [--dias AAAA-MM-DD,...] [--max-filas N] \\
        <original.xlsx> <salida.xlsx>
    uv run python scripts/imile_anonimizar.py --verificar <privado>/nombres.txt <fixture.xlsx>...

Garantías:
- Herramienta local: nunca corre en CI con datos reales.
- Falla cerrado: una columna sin clasificar, una colisión de seudónimos o una ruta privada
  dentro del repo detienen la corrida (código 1) sin escribir la salida.
- Nunca imprime valores de celdas: solo rutas, conteos, títulos de hoja y cabeceras.
- Códigos de salida: 0 ok, 1 fallo cerrado, 2 uso incorrecto.
"""

from __future__ import annotations

import argparse
import csv
import secrets
import sys
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path
from typing import Any

from imile_comun import (
    CREADOR,
    dentro_del_repo,
    desplazar,
    hash_contenido,
    normalizar,
    seudonimo_digitos,
    seudonimo_uuid,
)
from openpyxl import Workbook, load_workbook

# Lista blanca de columnas; una columna fuera de todas detiene la corrida (el plan 08
# completa las que aparezcan en los Excel reales).
# Personas: columna -> (espacio de alias, prefijo, ancho del número).
COLUMNAS_PERSONAS: dict[str, tuple[str, str, int]] = {
    "DA": ("da", "Repartidor", 2),
    "Operator": ("operador", "Operador", 2),
    "Consignee": ("persona", "Persona", 4),
    "Signer Name": ("persona", "Persona", 4),
}
# Identificadores: columna -> espacio de seudonimización. Los teléfonos nunca van aquí.
COLUMNAS_IDENTIFICADORES: dict[str, str] = {
    "Waybill Number": "guia",
    "Waybill No.": "guia",
    "Order No.": "pedido",
    "Operate Device": "dispositivo",
}
COLUMNAS_UUID: set[str] = {"UUID"}
COLUMNAS_COORDENADAS: set[str] = {"Feedback coordinates", "POD Shoot Coordinate"}
# Teléfonos, documentos, direcciones, correos, URLs de fotos o firmas y texto libre.
COLUMNAS_VACIAR: set[str] = set()
COLUMNAS_INTACTAS: set[str] = {
    "Scan Time",
    "Scan Type",
    "Client Code",
    "Client Name",
    "Destination City",
    "Consignee ZipCode",
    "Delivered time",
    "Recipient City",
    "Signer Relationship",
    "Data source",
    "Offline Delivered time",
    "POD Source",
}
COLUMNAS_FECHA = ("Delivered time", "Scan Time")
MIN_NOMBRE = 4
RAIZ_API = Path(__file__).resolve().parents[1]
DIR_FIXTURES = RAIZ_API / "tests" / "fixtures" / "imile"


class Fallo(Exception):
    """Fallo cerrado: el mensaje nunca incluye valores de celdas."""


def aviso(mensaje: str) -> None:
    print(f"imile: {mensaje}", file=sys.stderr)


def salida_permitida(ruta: Path) -> bool:
    """La salida va fuera del repo o dentro de apps/api/tests/fixtures/imile/."""
    if not dentro_del_repo(ruta):
        return True
    return ruta.resolve().is_relative_to(DIR_FIXTURES.resolve())


def _clasificar(cabecera: str) -> str:
    if cabecera in COLUMNAS_VACIAR:
        return "vaciar"
    if cabecera in COLUMNAS_PERSONAS:
        return "persona"
    if cabecera in COLUMNAS_IDENTIFICADORES:
        return "identificador"
    if cabecera in COLUMNAS_UUID:
        return "uuid"
    if cabecera in COLUMNAS_COORDENADAS:
        return "coordenada"
    if cabecera in COLUMNAS_INTACTAS:
        return "intacta"
    raise Fallo(f"columna sin clasificar: {cabecera!r}")


def _leer_alias(ruta: Path) -> dict[tuple[str, str], str]:
    if not ruta.exists():
        return {}
    with ruta.open(encoding="utf-8", newline="") as f:
        return {(r["espacio"], r["valor_normalizado"]): r["alias"] for r in csv.DictReader(f)}


def _escribir_alias(ruta: Path, alias: dict[tuple[str, str], str]) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["espacio", "valor_normalizado", "alias"])
        for (espacio, valor), a in alias.items():
            w.writerow([espacio, valor, a])


def _leer_equivalencias(ruta: Path | None) -> dict[str, str]:
    """da normalizado -> repartidor canónico normalizado (solo filas confirmadas)."""
    if ruta is None:
        return {}
    equiv: dict[str, str] = {}
    with ruta.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            if normalizar(r.get("confirmado") or "") in {"", "no", "0", "false"}:
                continue
            equiv[normalizar(r["da_normalizado"])] = normalizar(r["repartidor"])
    return equiv


def _deformar(base: str, indice: int, superficie: bool) -> str:
    """Variante sintética de un alias, de la misma clase que la variante real (Pitfall 5)."""
    if superficie:
        tipo = (indice - 1) % 3
        extra = " " * ((indice - 1) // 3)
        if tipo == 0:
            return base.upper() + extra
        if tipo == 1:
            return base.replace(" ", "  ", 1) + extra
        return base + " " + extra
    letras = [i for i, c in enumerate(base) if c.isalpha()]
    pos = letras[indice % len(letras)]
    c = base[pos]
    inicio = ord("A") if c.isupper() else ord("a")
    nuevo = chr(inicio + (ord(c) - inicio + 1) % 26)
    return base[:pos] + nuevo + base[pos + 1 :]


class Contexto:
    """Estado de una corrida: tablas de alias, variantes y comprobación de inyectividad."""

    def __init__(self, clave: bytes, alias: dict[tuple[str, str], str], equiv: dict[str, str]) -> None:
        self.clave = clave
        self.alias = alias
        self.equiv = equiv
        self.variantes: dict[str, list[str]] = {}
        self.inversos: dict[tuple[str, str], Any] = {}
        self.nombres: set[str] = set()

    def _registrar(self, espacio: str, reemplazo: str, origen: Any) -> None:
        previo = self.inversos.setdefault((espacio, normalizar(reemplazo)), origen)
        if previo != origen:
            raise Fallo(f"colisión de seudónimos en el espacio {espacio!r}")

    def _alias_secuencial(self, espacio: str, prefijo: str, ancho: int, norm: str) -> str:
        clave = (espacio, norm)
        if clave not in self.alias:
            n = sum(1 for e, _ in self.alias if e == espacio) + 1
            self.alias[clave] = f"{prefijo} {n:0{ancho}d}"
        return self.alias[clave]

    def persona(self, columna: str, valor: object) -> object:
        espacio, prefijo, ancho = COLUMNAS_PERSONAS[columna]
        raw = str(valor)
        norm = normalizar(raw)
        if not norm:
            return valor
        self.nombres.add(raw.strip())
        canon = self.equiv.get(norm) if espacio == "da" else None
        if canon is None:
            res = self._alias_secuencial(espacio, prefijo, ancho, norm)
            self._registrar(espacio, res, ("simple", norm))
            return res
        self.nombres.add(canon)
        base = self._alias_secuencial(espacio, prefijo, ancho, canon)
        lista = self.variantes.setdefault(canon, [])
        if raw not in lista:
            lista.append(raw)
        i = lista.index(raw)
        res = base if i == 0 else _deformar(base, i, superficie=norm == canon)
        self._registrar(espacio, res, ("canon", canon, norm))
        return res

    def identificador(self, columna: str, valor: object) -> object:
        if isinstance(valor, bool) or not isinstance(valor, (int, str)):
            raise Fallo(f"tipo no soportado en el identificador {columna!r}")
        texto = str(valor)
        if not texto.strip():
            return valor
        espacio = COLUMNAS_IDENTIFICADORES[columna]
        if len(texto) >= MIN_NOMBRE:
            self.nombres.add(texto.strip())
        res = seudonimo_digitos(self.clave, espacio, texto)
        self._registrar(espacio, res, texto)
        if isinstance(valor, int):
            if res.startswith("0"):  # un entero no conserva el cero inicial
                res = str(1 + int(res[-1]) % 9) + res[1:]
                self._registrar(espacio, res, texto)
            return int(res)
        return res

    def uuid(self, valor: object) -> object:
        if not isinstance(valor, str):
            raise Fallo("tipo no soportado en UUID")
        if not valor.strip():
            return valor
        res = seudonimo_uuid(self.clave, valor)
        self._registrar("uuid", res, valor)
        return res

    def coordenada(self, valor: object) -> object:
        if valor is not None and not isinstance(valor, str):
            raise Fallo("tipo no soportado en coordenadas")
        try:
            return desplazar(self.clave, valor)
        except ValueError as e:
            raise Fallo("coordenada con formato inesperado") from e


def _dia(valor: object) -> str | None:
    if isinstance(valor, (datetime, date)):
        return valor.strftime("%Y-%m-%d")
    if isinstance(valor, str) and len(valor) >= 10:
        return valor[:10]
    return None


def _anonimizar(args: argparse.Namespace) -> int:
    original, salida = Path(args.archivos[0]), Path(args.archivos[1])
    clave_p, alias_p = Path(args.clave), Path(args.alias)
    equiv_p = Path(args.equivalencias) if args.equivalencias else None
    for etiqueta, ruta in (
        ("original", original),
        ("clave", clave_p),
        ("alias", alias_p),
        ("equivalencias", equiv_p),
    ):
        if ruta is not None and dentro_del_repo(ruta):
            raise Fallo(f"{etiqueta} dentro del repo")
    if not salida_permitida(salida):
        raise Fallo("la salida debe estar fuera del repo o en apps/api/tests/fixtures/imile/")
    clave = clave_p.read_bytes()
    if len(clave) != 32:
        raise Fallo("la clave debe tener 32 bytes")

    wb = load_workbook(original, data_only=True)
    if len(wb.worksheets) != 1:
        raise Fallo("el libro debe tener una sola hoja")
    ws = wb.worksheets[0]
    filas = list(ws.iter_rows())
    if not filas:
        raise Fallo("hoja vacía")
    cabeceras = [c.value if isinstance(c.value, str) else "" for c in filas[0]]
    tipos = [_clasificar(c) for c in cabeceras]
    cuerpo = filas[1:]

    if args.dias:
        dias = set(args.dias.split(","))
        col = next((i for i, c in enumerate(cabeceras) if c in COLUMNAS_FECHA), None)
        if col is None:
            raise Fallo("--dias exige una columna de fecha")
        cuerpo = [f for f in cuerpo if _dia(f[col].value) in dias]
    if args.max_filas is not None:
        cuerpo = cuerpo[: args.max_filas]

    ctx = Contexto(clave, _leer_alias(alias_p), _leer_equivalencias(equiv_p))
    acciones: dict[str, Callable[[str, object], object]] = {
        "persona": ctx.persona,
        "identificador": ctx.identificador,
        "uuid": lambda _c, v: ctx.uuid(v),
        "coordenada": lambda _c, v: ctx.coordenada(v),
        "vaciar": lambda _c, _v: None,
        "intacta": lambda _c, v: v,
    }
    nuevo = Workbook()
    ws_nuevo = nuevo.active
    assert ws_nuevo is not None
    ws_nuevo.title = ws.title
    ws_nuevo.append(cabeceras)
    for fila in cuerpo:
        valores = [
            acciones[t](cab, c.value) if c.value is not None else None
            for t, cab, c in zip(tipos, cabeceras, fila, strict=True)
        ]
        ws_nuevo.append(valores)
        for j, c in enumerate(fila, start=1):
            ws_nuevo.cell(row=ws_nuevo.max_row, column=j).number_format = c.number_format
    for j, c in enumerate(filas[0], start=1):
        ws_nuevo.cell(row=1, column=j).number_format = c.number_format

    nuevo.properties.creator = CREADOR
    nuevo.properties.lastModifiedBy = ""
    salida.parent.mkdir(parents=True, exist_ok=True)
    nuevo.save(salida)
    nuevo.properties.description = f"contenido:{hash_contenido(salida)}"
    nuevo.save(salida)

    _escribir_alias(alias_p, ctx.alias)
    nombres_p = alias_p.parent / "nombres.txt"
    previos = set(nombres_p.read_text(encoding="utf-8").splitlines()) if nombres_p.exists() else set()
    nuevos = sorted(n for n in ctx.nombres if len(n) >= MIN_NOMBRE and n not in previos)
    with nombres_p.open("a", encoding="utf-8") as f:
        f.writelines(n + "\n" for n in nuevos)
    print(f"imile: hoja {ws.title!r}: {len(cuerpo)} filas, {len(cabeceras)} columnas -> {salida.name}")
    return 0


def _verificar(args: argparse.Namespace) -> int:
    if not args.archivos:
        return 2
    nombres_p = Path(args.verificar)
    if dentro_del_repo(nombres_p):
        raise Fallo("nombres.txt dentro del repo")
    nombres = {
        normalizar(n)
        for n in nombres_p.read_text(encoding="utf-8").splitlines()
        if len(n.strip()) >= MIN_NOMBRE
    }
    total = 0
    for ruta in args.archivos:
        wb = load_workbook(ruta, read_only=True, data_only=True)
        cache: dict[str, bool] = {}
        coincidencias = 0
        for ws in wb.worksheets:
            for fila in ws.iter_rows(values_only=True):
                for v in fila:
                    if v is None:
                        continue
                    texto = normalizar(str(v))
                    if texto not in cache:
                        cache[texto] = any(n in texto for n in nombres)
                    coincidencias += cache[texto]
        wb.close()
        print(f"imile: {Path(ruta).name}: {coincidencias} celdas con valores de nombres.txt")
        total += coincidencias
    return 1 if total else 0


def _generar_clave(ruta_s: str) -> int:
    ruta = Path(ruta_s)
    if ruta.exists():
        raise Fallo("la clave ya existe")
    if dentro_del_repo(ruta):
        raise Fallo("la clave no puede estar dentro del repo")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_bytes(secrets.token_bytes(32))
    ruta.chmod(0o600)
    print("imile: clave generada (32 bytes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="imile_anonimizar", description=__doc__)
    p.add_argument("--generar-clave", metavar="RUTA")
    p.add_argument("--verificar", metavar="NOMBRES_TXT")
    p.add_argument("--clave")
    p.add_argument("--alias")
    p.add_argument("--equivalencias")
    p.add_argument("--dias")
    p.add_argument("--max-filas", type=int)
    p.add_argument("archivos", nargs="*")
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 2
    try:
        if args.generar_clave:
            return _generar_clave(args.generar_clave) if not args.archivos else 2
        if args.verificar:
            return _verificar(args)
        if len(args.archivos) != 2 or not args.clave or not args.alias:
            aviso("uso: ver el docstring del módulo")
            return 2
        return _anonimizar(args)
    except Fallo as e:
        aviso(f"fallo cerrado: {e}")
        return 1
    except (OSError, KeyError, ValueError) as e:
        aviso(f"fallo cerrado: {type(e).__name__}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
