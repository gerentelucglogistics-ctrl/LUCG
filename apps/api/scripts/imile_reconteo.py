"""Reconteo independiente de IMILE desde los Excel originales (D-11, compuerta H1 de la fase 1.5).

Uso (desde apps/api):
    uv run python scripts/imile_reconteo.py contar --entregas <e.xlsx>... [--llegada <l.xlsx>...] \\
        --equivalencias <privado>/equivalencias.csv --periodo 2026-11 --salida <privado>/reconteo.json
    uv run python scripts/imile_reconteo.py comparar --reconteo <privado>/reconteo.json \\
        --reporte-api <privado>/reporte.json --liquidacion-api <privado>/liquidacion.json

Independencia: las reglas están reimplementadas desde `docs/dominio/reglas-imile.md`; el script no importa
nada de `app`, no abre conexión a la base y no lee tarifas ni cargos. Solo biblioteca estándar, openpyxl
(vía imile_comun) y los Excel.

Reglas (plazo y hora de corte son parámetros, no se leen de la base):
- Hora de IMILE = America/Bogota. Plazo: fecha de Bogotá del primer escaneo «Llegar» + plazo_dias,
  a la hora_corte.
- Corte del periodo (D-08): último instante del mes en Bogotá (primer instante del mes siguiente menos 1 µs).
- Entregas del mes: guías con entrega cuya fecha de Bogotá cae en el periodo. Una guía con varias horas de
  entrega distintas cuenta una vez con la primera (la más temprana) y suma `guias_con_horas_distintas`.
- Pendiente al corte: llegada <= corte y (sin entrega o entrega > corte). Vencido al corte: pendiente con
  límite < corte. Tarde del mes: entrega en el mes y entrega > límite. Sin llegada no hay plazo (D-07).
- Supuesto A1: los Excel no traen SINIESTRADO ni ANULADO; el script no los distingue.
- Clases por DA (CSV de equivalencias): LIQUIDABLE (DA con repartidor), NO_LIQUIDABLE (DA con motivo) y
  PENDIENTE (DA sin fila, incluida la entrega sin DA).

Garantías:
- Herramienta local: nunca corre en CI con datos reales.
- stdout solo lleva totales; el detalle con nombres va solo a --salida, fuera del repo. Rutas de salida,
  equivalencias o JSON dentro del repo terminan en código 1 sin escribir nada.
- Códigos de salida: 0 ok, 1 fallo cerrado (o diferencias en `comparar`), 2 uso incorrecto.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from imile_comun import (
    CABECERAS_ENTREGAS,
    CABECERAS_LLEGADA,
    Fallo,
    dentro_del_repo,
    ejecutar,
    hojas,
    normalizar,
)

BOGOTA = ZoneInfo("America/Bogota")
ESCANEO_LLEGADA = "llegar"
EPOCA_EXCEL = datetime(1899, 12, 30)


def _hora(valor: object) -> datetime | None:
    """Celda de hora (datetime, texto o serial de Excel) -> datetime aware en Bogotá; ilegible -> None."""
    if isinstance(valor, datetime):
        return valor if valor.tzinfo else valor.replace(tzinfo=BOGOTA)
    if isinstance(valor, bool):
        return None
    if isinstance(valor, int | float):
        local = EPOCA_EXCEL + timedelta(days=float(valor))
        return (local + timedelta(microseconds=500_000)).replace(microsecond=0, tzinfo=BOGOTA)
    if isinstance(valor, str):
        try:
            return datetime.strptime(valor.strip(), "%Y-%m-%d %H:%M:%S").replace(tzinfo=BOGOTA)
        except ValueError:
            return None
    return None


def _guia(valor: object) -> str | None:
    if isinstance(valor, str):
        texto = valor.strip().upper()
    elif isinstance(valor, int | float) and not isinstance(valor, bool) and float(valor).is_integer():
        texto = str(int(valor))
    else:
        return None
    return texto or None


def _celda(fila: tuple[Any, ...], k: int | None) -> Any:
    return fila[k] if k is not None and len(fila) > k else None


def _indice(cab: list[str], nombre: str) -> int | None:
    return cab.index(nombre) if nombre in cab else None


def _periodo(texto: str) -> tuple[date, datetime]:
    """AAAA-MM -> (primer día, corte)."""
    m = re.fullmatch(r"(\d{4})-(\d{2})", texto)
    if not m or not 1 <= int(m[2]) <= 12:
        raise Fallo("periodo inválido: se espera AAAA-MM")
    inicio = date(int(m[1]), int(m[2]), 1)
    siguiente = date(inicio.year + (inicio.month == 12), inicio.month % 12 + 1, 1)
    corte = datetime.combine(siguiente, time(0), tzinfo=BOGOTA) - timedelta(microseconds=1)
    return inicio, corte


def _hora_corte(texto: str) -> time:
    m = re.fullmatch(r"([01]\d|2[0-3]):([0-5]\d)", texto)
    if not m:
        raise Fallo("hora de corte inválida: se espera HH:MM")
    return time(int(m[1]), int(m[2]), tzinfo=BOGOTA)


def _leer_llegadas(archivos: Iterable[str]) -> dict[str, datetime]:
    """Guía -> primer escaneo de llegada (Bogotá)."""
    primera: dict[str, datetime] = {}
    for ruta in archivos:
        with hojas(ruta) as libro:
            for _titulo, cab, filas in libro:
                if not CABECERAS_LLEGADA <= set(cab):
                    continue
                kg, kh, kt = (
                    _indice(cab, "Waybill Number"),
                    _indice(cab, "Scan Time"),
                    _indice(cab, "Scan Type"),
                )
                for f in filas:
                    tipo = _celda(f, kt)
                    guia, hora = _guia(_celda(f, kg)), _hora(_celda(f, kh))
                    if guia is None or hora is None or normalizar(str(tipo or "")) != ESCANEO_LLEGADA:
                        continue
                    if guia not in primera or hora < primera[guia]:
                        primera[guia] = hora
    return primera


class _Entrega:
    __slots__ = ("da", "hora", "municipio")

    def __init__(self, hora: datetime, da: str, municipio: str) -> None:
        self.hora, self.da, self.municipio = hora, da, municipio


def _leer_entregas(archivos: Iterable[str]) -> tuple[dict[str, _Entrega], int, bool]:
    """Guía -> entrega (la más temprana); guías con horas distintas; si hay columna de municipio."""
    horas: dict[str, set[datetime]] = {}
    mejor: dict[str, _Entrega] = {}
    hay_municipio = False
    for ruta in archivos:
        with hojas(ruta) as libro:
            for _titulo, cab, filas in libro:
                if not CABECERAS_ENTREGAS <= set(cab):
                    continue
                kg, kh = _indice(cab, "Waybill No."), _indice(cab, "Delivered time")
                kd, km = _indice(cab, "DA"), _indice(cab, "Recipient City")
                hay_municipio = hay_municipio or km is not None
                for f in filas:
                    guia, hora = _guia(_celda(f, kg)), _hora(_celda(f, kh))
                    if guia is None or hora is None:
                        continue
                    horas.setdefault(guia, set()).add(hora)
                    if guia not in mejor or hora < mejor[guia].hora:
                        mejor[guia] = _Entrega(
                            hora, normalizar(str(_celda(f, kd) or "")), normalizar(str(_celda(f, km) or ""))
                        )
    distintas = sum(1 for v in horas.values() if len(v) > 1)
    return mejor, distintas, hay_municipio


def _leer_equivalencias(ruta: Path) -> dict[str, tuple[str, str]]:
    """DA normalizado -> ("LIQUIDABLE", repartidor) o ("NO_LIQUIDABLE", motivo)."""
    equivalencias: dict[str, tuple[str, str]] = {}
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        lector = csv.DictReader(f)
        if not {"nombre", "da", "no_liquidable_motivo"} <= set(lector.fieldnames or ()):
            raise Fallo("el CSV de equivalencias no trae las columnas nombre, da y no_liquidable_motivo")
        for fila in lector:
            da = normalizar(fila.get("da") or "")
            nombre = (fila.get("nombre") or "").strip()
            motivo = (fila.get("no_liquidable_motivo") or "").strip()
            if not da:
                continue
            if nombre:
                equivalencias[da] = ("LIQUIDABLE", nombre)
            elif motivo:
                equivalencias[da] = ("NO_LIQUIDABLE", motivo)
    return equivalencias


def _fuera_del_repo(*rutas: str | None) -> None:
    for ruta in rutas:
        if ruta and dentro_del_repo(Path(ruta)):
            raise Fallo("las rutas de equivalencias, salida y comparación deben estar fuera del repo")


def _contar(args: argparse.Namespace) -> int:
    _fuera_del_repo(args.equivalencias, args.salida)
    inicio, corte = _periodo(args.periodo)
    hora_corte = _hora_corte(args.hora_corte)
    llegadas = _leer_llegadas(args.llegada)
    entregas, distintas, hay_municipio = _leer_entregas(args.entregas)
    equivalencias = _leer_equivalencias(Path(args.equivalencias)) if args.equivalencias else {}

    def limite(llegada: datetime) -> datetime:
        return datetime.combine(
            llegada.astimezone(BOGOTA).date() + timedelta(days=args.plazo_dias), hora_corte
        )

    del_mes = {
        g: e
        for g, e in entregas.items()
        if (e.hora.date().year, e.hora.date().month) == (inicio.year, inicio.month)
    }
    pendientes = vencidos = 0
    for guia, llegada in llegadas.items():
        entrega = entregas.get(guia)
        if llegada <= corte and (entrega is None or entrega.hora > corte):
            pendientes += 1
            vencidos += limite(llegada) < corte
    tarde = sum(1 for g, e in del_mes.items() if g in llegadas and e.hora > limite(llegadas[g]))

    por_da: Counter[str] = Counter(e.da for e in del_mes.values())
    por_municipio: Counter[str] = (
        Counter(e.municipio for e in del_mes.values()) if hay_municipio else Counter()
    )
    por_repartidor: dict[str, dict[str, Any]] = {}
    no_liq, sin_eq = Counter[str](), Counter[str]()
    for da, n in por_da.items():
        clase, valor = equivalencias.get(da, ("PENDIENTE", ""))
        if clase == "LIQUIDABLE":
            r = por_repartidor.setdefault(normalizar(valor), {"nombre": valor, "liquidables": 0})
            r["liquidables"] += n
        elif clase == "NO_LIQUIDABLE":
            no_liq[da] = n
        else:
            sin_eq[da] = n

    resultado = {
        "periodo": args.periodo,
        "plazo_dias": args.plazo_dias,
        "hora_corte": args.hora_corte,
        "entregas": len(del_mes),
        "pendientes_al_corte": pendientes,
        "vencidos": vencidos,
        "tarde": tarde,
        "guias_con_horas_distintas": distintas,
        "municipio_disponible": hay_municipio,
        "por_municipio": dict(por_municipio),
        "por_da": dict(por_da),
        "por_repartidor": por_repartidor,
        "no_liquidables": {"das": len(no_liq), "entregas": sum(no_liq.values())},
        "pendientes": {"das": len(sin_eq), "entregas": sum(sin_eq.values())},
        "das_sin_equivalencia": len(sin_eq),
        "generado_en": datetime.now(UTC).isoformat(),
    }
    if args.salida:
        salida = Path(args.salida)
        salida.parent.mkdir(parents=True, exist_ok=True)
        salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"reconteo: entregas={resultado['entregas']} pendientes={pendientes} vencidos={vencidos} "
        f"tarde={tarde} repartidores={len(por_repartidor)} das_sin_equivalencia={len(sin_eq)}"
    )
    return 0


def _cargar(ruta: str) -> dict[str, Any]:
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if not isinstance(datos, dict):
        raise Fallo("el JSON de comparación debe ser un objeto")
    return datos


def _conteo(d: dict[str, Any], clave: str, campo: str) -> int:
    valor = (d.get(clave) or {}).get(campo)
    return int(valor) if valor is not None else 0


def _conteos_reporte(datos: dict[str, Any]) -> dict[str, int]:
    """Conteos del reporte de cierre de la API: `ReporteCierreImileOut` (GET /cierres/imile/{periodo}) o
    su `reporte` interno (`ReporteImile`, el JSON congelado).

    Forma real (plan 05): `reporte.entregas.total`, `reporte.pendientes_al_corte` y las listas
    `reporte.vencidos` y `reporte.tarde`. Falla cerrado si falta alguna: comparar solo una parte (o nada)
    no puede dar diferencias=0.

    `vencidos` suma también `reporte.vencidos_en_devolucion` (4.1): el reconteo sale de los archivos de IMILE,
    que no saben de devoluciones. Ausente o null (mes congelado antes de 4.1) cuenta como vacío.
    """
    reporte = datos.get("reporte", datos)
    if not isinstance(reporte, dict):
        raise Fallo("el JSON del reporte no tiene la forma de ReporteCierreImileOut")
    conteos: dict[str, int] = {}
    entregas = reporte.get("entregas")
    if isinstance(entregas, dict) and "total" in entregas:
        conteos["entregas"] = int(entregas["total"])
    for campo in ("vencidos", "tarde"):
        if isinstance(reporte.get(campo), list):
            conteos[campo] = len(reporte[campo])
    en_devolucion = reporte.get("vencidos_en_devolucion")
    if en_devolucion is not None and not isinstance(en_devolucion, list):
        raise Fallo("vencidos_en_devolucion del reporte no es una lista")
    if "vencidos" in conteos:
        conteos["vencidos"] += len(en_devolucion or [])
    if "pendientes_al_corte" in reporte:
        conteos["pendientes_al_corte"] = int(reporte["pendientes_al_corte"])
    faltan = [c for c in ("entregas", "vencidos", "tarde", "pendientes_al_corte") if c not in conteos]
    if faltan:
        raise Fallo(
            f"el JSON del reporte no trae {', '.join(faltan)}:"
            " se espera la respuesta de GET /api/v1/cierres/imile/{periodo}"
        )
    return conteos


def _comparar(args: argparse.Namespace) -> int:
    """Compara el reconteo con los JSON de la API; imprime solo conteos de diferencias.

    Claves leídas:
    - reporte-api (`ReporteCierreImileOut`, ver `_conteos_reporte`): entregas del mes, vencidos y tarde
      (largo de las listas) y pendientes al corte. Si el reporte es de otro periodo que el reconteo, falla.
    - liquidacion-api (`ResumenLiquidacionOut`): `por_repartidor[]` con `nombre`, `entregas_liquidadas`,
      `entregas_sin_tarifa`, `entregas_por_generar` y `de_periodo_anterior`; y en global
      `no_liquidables.{das,entregas}` y `pendientes.{das,entregas}`. `no_entregados` no se compara.
      Sin `por_repartidor` ni esos grupos, falla (no compara nada en silencio).
    Contrato de clases (D-13): el reconteo no conoce tarifas ni cargos, así que sus liquidables por repartidor
    deben igualar entregas_liquidadas + entregas_sin_tarifa + entregas_por_generar (las tres clases de la API
    para una entrega con repartidor confirmado). Un repartidor con de_periodo_anterior > 0 es diferencia: con
    todos los periodos abiertos no debe haber arrastre. Un repartidor presente en un solo lado también es
    diferencia, aunque su conteo sea 0.
    """
    if not (args.reporte_api or args.liquidacion_api):
        raise Fallo("falta --reporte-api o --liquidacion-api")
    _fuera_del_repo(args.reconteo, args.reporte_api, args.liquidacion_api)
    reconteo = _cargar(args.reconteo)
    diferencias: list[tuple[str, int]] = []

    def comparar(campo: str, esperado: int, api: int) -> None:
        if esperado != api:
            diferencias.append((campo, abs(esperado - api)))

    if args.reporte_api:
        datos = _cargar(args.reporte_api)
        periodo = datos.get("periodo", (datos.get("reporte") or {}).get("periodo"))
        if periodo is not None and reconteo.get("periodo") not in (None, periodo):
            raise Fallo("el reporte de la API y el reconteo son de periodos distintos")
        for campo, n in _conteos_reporte(datos).items():
            comparar(campo, int(reconteo.get(campo, 0)), n)
    if args.liquidacion_api:
        api = _cargar(args.liquidacion_api)
        if not ({"por_repartidor", "no_liquidables", "pendientes"} & set(api)):
            raise Fallo("el JSON de liquidación no tiene la forma de ResumenLiquidacionOut")
        mios = {k: v["liquidables"] for k, v in (reconteo.get("por_repartidor") or {}).items()}
        suyos: Counter[str] = Counter()
        for r in api.get("por_repartidor") or []:
            suyos[normalizar(str(r["nombre"]))] += (
                int(r["entregas_liquidadas"]) + int(r["entregas_sin_tarifa"]) + int(r["entregas_por_generar"])
            )
            if int(r.get("de_periodo_anterior") or 0) > 0:
                diferencias.append(("de_periodo_anterior", int(r["de_periodo_anterior"])))
        # Un repartidor de un solo lado es diferencia aunque su conteo sea 0 (decisión de jaras97).
        for clave in sorted(set(mios) ^ set(suyos)):
            diferencias.append(("repartidor.solo_un_lado", int(mios.get(clave, suyos.get(clave, 0)))))
        for clave in sorted(set(mios) & set(suyos)):
            comparar("repartidor.liquidables", int(mios[clave]), suyos[clave])
        for grupo in ("no_liquidables", "pendientes"):
            for campo in ("das", "entregas"):
                comparar(f"{grupo}.{campo}", _conteo(reconteo, grupo, campo), _conteo(api, grupo, campo))
    print(f"diferencias={len(diferencias)}")
    for campo, n in diferencias:
        print(f"diferencia: campo={campo} conteo={n}")
    return 1 if diferencias else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="imile_reconteo", description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    c = sub.add_parser("contar", help="reconteo desde los Excel originales")
    c.add_argument("--llegada", nargs="*", default=[], metavar="XLSX")
    c.add_argument("--entregas", nargs="+", required=True, metavar="XLSX")
    c.add_argument("--equivalencias", metavar="CSV")
    c.add_argument("--periodo", required=True, metavar="AAAA-MM")
    c.add_argument("--plazo-dias", type=int, default=2)
    c.add_argument("--hora-corte", default="23:59", metavar="HH:MM")
    c.add_argument("--salida", metavar="JSON")
    k = sub.add_parser("comparar", help="compara el reconteo con los JSON de la API")
    k.add_argument("--reconteo", required=True, metavar="JSON")
    k.add_argument("--reporte-api", metavar="JSON")
    k.add_argument("--liquidacion-api", metavar="JSON")
    try:
        args = p.parse_args(argv)
    except SystemExit:
        return 2
    return ejecutar(lambda: _contar(args) if args.orden == "contar" else _comparar(args))


if __name__ == "__main__":
    raise SystemExit(main())
