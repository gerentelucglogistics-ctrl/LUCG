"""Anonimizador local de los Excel de IMILE (D-06, D-22).

Uso (desde apps/api):
    uv run python scripts/imile_anonimizar.py --generar-clave <privado>/clave.bin
    uv run python scripts/imile_anonimizar.py --clave <privado>/clave.bin --alias <privado>/alias.csv \\
        [--equivalencias <privado>/equivalencias.csv] [--dias AAAA-MM-DD,...] [--max-filas N] \\
        [--derivar CONTROL,...] <original.xlsx> <salida.xlsx>
    uv run python scripts/imile_anonimizar.py --verificar <privado>/nombres.txt <fixture.xlsx>...

nombres.txt guarda los valores originales de personas e identificadores (≥ 4 caracteres). --verificar
busca los nombres (sin dígitos) dentro de cada celda y los identificadores (con dígitos) solo como celda
completa, para que un número corto no coincida dentro de una coordenada.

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
import hashlib
import re
import secrets
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from imile_comun import (
    CABECERAS_ENTREGAS,
    CENTINELAS,
    CREADOR,
    SIN_COORDENADAS,
    Fallo,
    aviso,
    dentro_del_repo,
    desplazar,
    ejecutar,
    entero_derivado,
    hash_contenido,
    hojas,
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
    "Device Code": "dispositivo",
    "Bag Number": "bolsa",
    "Bag No.": "bolsa",
    "Pallet No.": "pallet",
}
COLUMNAS_UUID: set[str] = {"UUID"}
COLUMNAS_COORDENADAS: set[str] = {"Feedback coordinates", "POD Shoot Coordinate"}
# Teléfonos, documentos, direcciones, correos, URLs de fotos o firmas y texto libre.
COLUMNAS_VACIAR: set[str] = {
    "Warning Reason",
    "Operation Instruction",
    "Label Code",
    "Reason For Positional Deviation",
    "Delivered Remark",
    "Certificate Id",
}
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
    # Llegada real (sheet1, 31 columnas): catálogos y datos de estación de IMILE, sin personas.
    "International Or Local",
    "Weight(kg)",
    "Next Step",
    "Scan Region Name",
    "Scan State Name",
    "City",
    "Scan Station",
    "Scan Station Code",
    "Order Type",
    "Consignee Province",
    "Delivery Station",
    "Consignee Country",
    "Route Code",
    "Data Source",
    "Update Method",
    "Arrival Type",
    "Operator Type",
    # Entregas real (sheet1, 32 columnas).
    "Scan time",
    "DA Type",
    "Scan Station Province/State",
    "Scan Station City",
    "Certificate Type",
    "Operate Device Is Main Device",
}
COLUMNAS_FECHA = ("Delivered time", "Scan Time")
MIN_NOMBRE = 4
# Primer dígito de reemplazo cuando un entero empezaría por 0: sin 0 (se perdería) ni 3 (celular).
PRIMEROS_DIGITOS = "12456789"
RAIZ_API = Path(__file__).resolve().parents[1]
DIR_FIXTURES = RAIZ_API / "tests" / "fixtures" / "imile"


def salida_permitida(ruta: Path) -> bool:
    """La salida va fuera del repo o dentro de apps/api/tests/fixtures/imile/."""
    if not dentro_del_repo(ruta):
        return True
    return ruta.resolve().is_relative_to(DIR_FIXTURES.resolve())


def _clasificar(cabecera: str, posicion: int) -> str:
    if not cabecera.strip():
        raise Fallo(f"columna {posicion} sin cabecera de texto")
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


def _superficie(base: str, raw: str) -> str:
    """Copia al alias el ruido de superficie de la variante real: mayúsculas, espacio doble o final.

    Depende solo del valor real, así la misma variante recibe el mismo alias en cualquier archivo;
    normalizar() del resultado siempre da el alias limpio (Pitfall 5).
    """
    res = base
    letras = [c for c in raw if c.isalpha()]
    if letras and all(c.isupper() for c in letras):
        res = res.upper()
    elif letras and all(c.islower() for c in letras):
        res = res.lower()
    if re.search(r"\S\s{2,}\S", raw):
        res = res.replace(" ", "  ", 1)
    if raw != raw.rstrip():
        res += " "
    return res


def _letra(base: str, n: int) -> str:
    """Variante con una letra cambiada (posición y letra derivadas de n): normalizar() no la iguala."""
    letras = [i for i, c in enumerate(base) if c.isalpha()]
    pos = letras[n % len(letras)]
    c = base[pos]
    inicio = ord("A") if c.isupper() else ord("a")
    nuevo = chr(inicio + (ord(c) - inicio + 1 + (n // len(letras)) % 25) % 26)
    return base[:pos] + nuevo + base[pos + 1 :]


class Contexto:
    """Estado de una corrida: tablas de alias y comprobación de inyectividad."""

    def __init__(self, clave: bytes, alias: dict[tuple[str, str], str], equiv: dict[str, str]) -> None:
        self.clave = clave
        self.alias = alias
        self.equiv = equiv
        self.inversos: dict[tuple[str, str], Any] = {}
        self.nombres: set[str] = set()
        self.ultimo: dict[str, int] = {}
        for (espacio, valor), a in alias.items():
            self._registrar(espacio, a, valor)
            m = re.search(r"(\d+)$", a)
            if m:
                self.ultimo[espacio] = max(self.ultimo.get(espacio, 0), int(m.group(1)))

    def _registrar(self, espacio: str, reemplazo: str, origen: Any) -> None:
        previo = self.inversos.setdefault((espacio, normalizar(reemplazo)), origen)
        if previo != origen:
            raise Fallo(f"colisión de seudónimos en el espacio {espacio!r}")

    def _alias_secuencial(self, espacio: str, prefijo: str, ancho: int, norm: str) -> str:
        clave = (espacio, norm)
        if clave not in self.alias:
            self.ultimo[espacio] = self.ultimo.get(espacio, 0) + 1
            self.alias[clave] = f"{prefijo} {self.ultimo[espacio]:0{ancho}d}"
        return self.alias[clave]

    def persona(self, columna: str, valor: object) -> object:
        """Alias secuencial por persona; con equivalencias, cada variante de DA según su valor real.

        Todas las variantes de un repartidor confirmado se registran con el mismo origen (su canónico):
        las de superficie se normalizan, a propósito, al mismo alias limpio.
        """
        espacio, prefijo, ancho = COLUMNAS_PERSONAS[columna]
        raw = str(valor)
        norm = normalizar(raw)
        if not norm:
            return valor
        self.nombres.add(raw.strip())
        canon = self.equiv.get(norm) if espacio == "da" else None
        persona = canon or norm
        base = self._alias_secuencial(espacio, prefijo, ancho, persona)
        if canon is None:
            res = base
        else:
            self.nombres.add(canon)
            if norm == canon:
                res = _superficie(base, raw)
            else:
                res = _letra(base, entero_derivado(self.clave, f"variante:{canon}:{norm}"))
        self._registrar(espacio, res, persona)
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
        if isinstance(valor, int) and res.startswith("0"):  # un entero no conserva el cero inicial
            res = PRIMEROS_DIGITOS[int(res[-1]) % len(PRIMEROS_DIGITOS)] + res[1:]
        self._registrar(espacio, res, texto)
        return int(res) if isinstance(valor, int) else res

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


FORMATO_HORA = "%Y-%m-%d %H:%M:%S"
# Controles que alteran una fila existente (conserva su guía, que ya cruza con la llegada).
CONTROLES_EN_SITIO = {"MUNICIPIO_DISTINTO"}
FILAS_POR_CONTROL = {"MISMO_PUNTO": 6}
OTRO_MUNICIPIO = {"TURBO": "APARTADO"}


def _guia_derivada(control: str, valor: object, n: int) -> object:
    """Guía sintética con la forma de la original: cada dígito sale de un hash del control.

    Sin 0 ni 3 (nunca parece un celular, regla de PRIMEROS_DIGITOS); vacío sigue vacío y un
    entero sigue entero.
    """
    if _vacia(valor):
        return valor
    texto = str(valor)
    h = hashlib.sha256(f"derivada|{control}|{n}|{texto}".encode()).hexdigest()
    digitos = iter(str(int(h, 16)))
    res = "".join(
        PRIMEROS_DIGITOS[int(next(digitos)) % len(PRIMEROS_DIGITOS)] if c.isdigit() else c for c in texto
    )
    return int(res) if isinstance(valor, int) else res


def _otro_municipio(ciudad: object) -> str:
    return "APARTADO" if normalizar(str(ciudad or "")) == "turbo" else "TURBO"


# Control -> campos que cambia, a partir de (fila plantilla, hora de entrega, n). Las horas salen
# como datetime y derivar_caso las deja del mismo tipo que la plantilla.
CAMBIOS: dict[str, Callable[[dict[str, Any], datetime, int], dict[str, Any]]] = {
    "SIN_COORDENADAS": lambda _f, _h, _n: {"POD Shoot Coordinate": SIN_COORDENADAS},
    "WEB_SIN_APP": lambda _f, _h, _n: {"Data source": "Web"},
    "FUERA_HORARIO": lambda _f, h, _n: {"Delivered time": h.replace(hour=5, minute=30, second=0)},
    "OFFLINE_TARDIO": lambda _f, h, _n: {"Offline Delivered time": h - timedelta(hours=7)},
    "RAFAGA": lambda _f, h, _n: {"Delivered time": h + timedelta(seconds=30)},
    # Mediodía del mismo día: las 6 filas nunca pasan a la fecha siguiente.
    "MISMO_PUNTO": lambda _f, h, n: {"Delivered time": h.replace(hour=12, minute=n, second=0)},
    "RECEPTOR_OTROS_SIN_NOMBRE": lambda _f, _h, _n: {"Signer Relationship": "otros", "Signer Name": None},
    "MUNICIPIO_DISTINTO": lambda f, _h, _n: {"Recipient City": _otro_municipio(f["Recipient City"])},
    "VARIANTE_DA": lambda f, _h, _n: {"DA": f"{str(f['DA']).upper()} "},
}
CONTROLES = tuple(CAMBIOS)


def derivar_caso(control: str, fila: dict[str, Any], n: int = 0) -> dict[str, Any]:
    """Copia una fila ya anonimizada y cambia solo los campos del control (fila sintética).

    n numera las filas de un mismo control (MISMO_PUNTO produce varias).
    """
    if control not in CAMBIOS:
        raise Fallo(f"control desconocido: {control}")
    nueva = dict(fila)
    entrega = fila["Delivered time"]
    es_fecha = isinstance(entrega, datetime)
    hora = entrega if es_fecha else datetime.strptime(str(entrega), FORMATO_HORA)
    if control not in CONTROLES_EN_SITIO:
        for col in ("Waybill No.", "Order No."):
            nueva[col] = _guia_derivada(control, fila[col], n)
    for col, valor in CAMBIOS[control](fila, hora, n).items():
        nueva[col] = valor.strftime(FORMATO_HORA) if isinstance(valor, datetime) and not es_fecha else valor
    return nueva


def _plantilla(filas: list[dict[str, Any]]) -> dict[str, Any]:
    for f in filas:
        coordenada = f.get("POD Shoot Coordinate")
        if f.get("DA") and f.get("Delivered time") and (coordenada or "").strip() not in CENTINELAS:
            return f
    raise Fallo("ninguna fila sirve de plantilla para --derivar")


def _aplicar_derivados(
    cabeceras: list[str], cuerpo: list[list[Any]], controles: list[str]
) -> tuple[list[list[Any]], list[str]]:
    """Agrega o altera filas según --derivar.

    Devuelve las filas y las descripciones (control: filas) para el README.
    """
    if not CABECERAS_ENTREGAS <= set(cabeceras):
        raise Fallo("--derivar solo aplica a entregas")
    filas = [dict(zip(cabeceras, v, strict=True)) for v in cuerpo]
    plantilla = _plantilla(filas)
    guias = {f["Waybill No."] for f in filas}
    informe: list[str] = []
    for control in dict.fromkeys(controles):
        cantidad = FILAS_POR_CONTROL.get(control, 1)
        derivadas = [derivar_caso(control, plantilla, n) for n in range(cantidad)]
        if control not in CONTROLES_EN_SITIO:
            nuevas = [d["Waybill No."] for d in derivadas]
            if guias & set(nuevas) or len(set(nuevas)) < len(nuevas):
                raise Fallo(f"--derivar {control}: guía derivada repetida")
            guias.update(nuevas)
        if control in CONTROLES_EN_SITIO:
            filas[filas.index(plantilla)] = derivadas[0]
        else:
            filas.extend(derivadas)
        informe.append(f"{control}: {cantidad}")
    return [[f[c] for c in cabeceras] for f in filas], informe


def _vacia(valor: object) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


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
    ancho = len(filas[0])
    while ancho and all(_vacia(f[ancho - 1].value) for f in filas):  # columnas finales sin nada
        ancho -= 1
    filas = [f[:ancho] for f in filas]
    cabeceras = [c.value if isinstance(c.value, str) else "" for c in filas[0]]
    tipos = [_clasificar(c, j) for j, c in enumerate(cabeceras, start=1)]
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
    anonimas: list[list[Any]] = []
    formatos: list[list[str]] = []
    for fila in cuerpo:
        anonimas.append(
            [
                acciones[t](cab, c.value) if c.value is not None else None
                for t, cab, c in zip(tipos, cabeceras, fila, strict=True)
            ]
        )
        formatos.append([c.number_format for c in fila])
    derivados: list[str] = []
    if args.derivar:
        anonimas, derivados = _aplicar_derivados(cabeceras, anonimas, args.derivar.split(","))
    for i, valores in enumerate(anonimas):
        ws_nuevo.append(valores)
        # Las filas derivadas (agregadas al final) copian el formato de la última fila real.
        for j, formato in enumerate(formatos[min(i, len(formatos) - 1)], start=1):
            ws_nuevo.cell(row=ws_nuevo.max_row, column=j).number_format = formato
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
    if derivados:
        print(f"imile: filas sintéticas derivadas -> {'; '.join(derivados)}")
    print(f"imile: hoja {ws.title!r}: {len(anonimas)} filas, {len(cabeceras)} columnas -> {salida.name}")
    return 0


def _verificar(args: argparse.Namespace) -> int:
    if not args.archivos:
        return 2
    nombres_p = Path(args.verificar)
    if dentro_del_repo(nombres_p):
        raise Fallo("nombres.txt dentro del repo")
    entradas = {
        normalizar(n)
        for n in nombres_p.read_text(encoding="utf-8").splitlines()
        if len(n.strip()) >= MIN_NOMBRE
    }
    identificadores = {n for n in entradas if any(c.isdigit() for c in n)}
    nombres = entradas - identificadores
    total = 0
    for ruta in args.archivos:
        cache: dict[str, bool] = {}
        coincidencias = 0
        with hojas(ruta) as libro:
            for _titulo, cab, filas in libro:
                for fila in (cab, *filas):
                    for v in fila:
                        if v is None:
                            continue
                        texto = normalizar(str(v))
                        if texto not in cache:
                            cache[texto] = texto in identificadores or any(n in texto for n in nombres)
                        coincidencias += cache[texto]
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
    p.add_argument("--derivar", help="controles sin caso real, separados por coma (filas sintéticas)")
    p.add_argument("archivos", nargs="*")
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 2

    def accion() -> int:
        if args.generar_clave:
            return _generar_clave(args.generar_clave) if not args.archivos else 2
        if args.verificar:
            return _verificar(args)
        if len(args.archivos) != 2 or not args.clave or not args.alias:
            aviso("uso: ver el docstring del módulo")
            return 2
        return _anonimizar(args)

    return ejecutar(accion)


if __name__ == "__main__":
    raise SystemExit(main())
