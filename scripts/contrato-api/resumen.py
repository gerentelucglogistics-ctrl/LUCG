#!/usr/bin/env python3
"""Decide el resultado del paso de contrato con los reportes de Schemathesis y escribe el resumen.

    python3 -I scripts/contrato-api/resumen.py <dir-reportes> <código-herramienta> <sesión-final> <semilla>

El código de la herramienta no sirve para decidir: sale 1 con lo informativo y 0 con un token malo. Falla (sale 1) ante
cualquier 5xx (D-04), sesión final distinta de `ok` o más del 1 % de respuestas 401 (D-05), y ante todo lo que impida
afirmar que se probó: reporte ausente o ilegible, corrida incompleta, operación sin probar, petición sin respuesta, más
del 1 % de respuestas 429 o menos de la mitad de las lecturas sin id con alguna respuesta 2xx.
El resumen va a $GITHUB_STEP_SUMMARY si existe y si no a la salida estándar. Solo biblioteca estándar.
"""

import base64
import json
import os
import pathlib
import re
import sys
from collections import Counter

CORTADA_POR_TIEMPO = 124
ESCRITURAS = ("POST", "PUT", "PATCH", "DELETE")
LARGO_CUERPO = 500
LARGO_RUTA = 300
FILTRADA = bool(os.environ.get("CONTRATO_OPERACION"))


def leer_reporte(directorio: pathlib.Path, patron: str) -> str:
    rutas = list(directorio.glob(patron))
    if len(rutas) != 1:
        raise ValueError(f"se esperaba un reporte {patron} y hay {len(rutas)}")
    return rutas[0].read_text(encoding="utf-8")


def leer_eventos(texto: str, cortada: bool) -> list[dict]:
    eventos = []
    for linea in texto.splitlines():
        try:
            eventos.append(json.loads(linea))
        except ValueError:
            if not cortada:  # al cortar por tiempo la última línea puede quedar a medias
                raise
    return eventos


def escapar(texto: str, largo: int) -> str:
    """Una sola línea ASCII: los datos generados no pueden abrir líneas ni comandos de workflow en el log."""
    return json.dumps(texto)[1:-1][:largo]


def linea_5xx(peticion: dict, estado: int) -> str:
    """Método, ruta, estado y cuerpo de la petición generada. Nunca cabeceras ni cuerpo de la respuesta."""
    ruta = re.sub(r"^[a-z]+://[^/]*", "", peticion["uri"])
    cuerpo = base64.b64decode((peticion.get("body") or {}).get("$base64", "")).decode("utf-8", "replace")
    return (
        f"5xx {escapar(peticion['method'], 10)} {escapar(ruta, LARGO_RUTA)} -> {estado}"
        f" cuerpo={escapar(cuerpo, LARGO_CUERPO)}"
    )


class Corrida:
    def __init__(self) -> None:
        self.motivos: list[str] = []
        self.casos = 0
        self.estados: Counter[int] = Counter()
        self.sin_respuesta: Counter[str] = Counter()
        self.escrituras: Counter[str] = Counter()
        self.lecturas: dict[str, bool] = {}  # GET sin id en la ruta: si alguna respuesta fue 2xx
        self.con_5xx: dict[str, None] = {}  # operaciones, en orden de aparición
        self.lineas_5xx: list[str] = []
        self.informativos: Counter[str] = Counter()
        self.probadas = self.seleccionadas = self.excluidas = self.duracion = None

    def leer_interacciones(self, eventos: list[dict]) -> None:
        for evento in eventos:
            if "ScenarioFinished" not in evento:
                continue
            grabado = evento["ScenarioFinished"]["recorder"]
            operacion = grabado["label"]
            for interaccion in grabado["interactions"].values():
                self.casos += 1
                respuesta = interaccion.get("response")
                if respuesta is None:
                    self.sin_respuesta[operacion] += 1
                    continue
                estado = int(respuesta["status_code"])
                self.estados[estado] += 1
                peticion = interaccion["request"]
                if operacion.startswith("GET ") and "{" not in operacion:
                    self.lecturas[operacion] = self.lecturas.get(operacion, False) or 200 <= estado < 300
                if estado >= 500:
                    self.con_5xx[operacion] = None
                    self.lineas_5xx.append(linea_5xx(peticion, estado))
                elif 200 <= estado < 300 and peticion["method"] in ESCRITURAS:
                    self.escrituras[operacion] += 1

    def leer_resumen(self, reporte: dict) -> None:
        operaciones = reporte["operations"]
        self.probadas = operaciones["tested"]
        self.seleccionadas = operaciones["selected"]
        self.excluidas = operaciones["total"] - self.seleccionadas
        self.casos = reporte["test_cases"]["generated"]
        self.duracion = reporte["running_time"]
        for fallo in reporte["failures"]:
            # Hay subclases con otro nombre (ContentTypeServerError, AcceptServerError).
            if fallo["type"].endswith("ServerError"):
                self.con_5xx.update(dict.fromkeys(fallo["operations"]))
            else:
                self.informativos[fallo["title"]] += fallo["count"]

        if reporte["complete"] is not True or reporte["stop_reason"] != "completed":
            self.motivos.append(f"la corrida quedó incompleta ({reporte['stop_reason']})")
        for error in reporte["errors"]:
            self.motivos.append(f"error de la herramienta: {error['title']} ({error['count']})")
        if not self.probadas or self.probadas < self.seleccionadas:
            self.motivos.append(f"operaciones sin probar: {self.probadas} de {self.seleccionadas} seleccionadas")

    def juzgar(self, codigo: int, sesion: str) -> None:
        if codigo == CORTADA_POR_TIEMPO:
            self.motivos.insert(0, "cortado por tiempo: la corrida no terminó dentro del límite")
        elif codigo not in (0, 1):
            self.motivos.insert(0, f"la herramienta salió con código {codigo}")
        if sesion != "ok":
            self.motivos.append(f"la sesión final no sirve: {sesion}")
        if self.con_5xx:
            self.motivos.append(f"hay respuestas 5xx en {len(self.con_5xx)} operaciones")
        if self.sin_respuesta:
            detalle = ", ".join(f"{o} ({n})" for o, n in self.sin_respuesta.items())
            self.motivos.append(f"peticiones sin respuesta: {detalle}")
        total = sum(self.estados.values())
        if not total:
            self.motivos.append("no hay ninguna respuesta registrada")
        if self.estados[401] * 100 > total:
            self.motivos.append(f"más del 1 % de respuestas 401 ({self.estados[401]} de {total}): la sesión no sirvió")
        if self.estados[429] * 100 > total:
            self.motivos.append(f"más del 1 % de respuestas 429 ({self.estados[429]} de {total}): la API limitó la corrida")
        # Todo 403 o 404 tampoco prueba nada. Filtrada a una operación, eso puede ser lo normal.
        if not FILTRADA and sum(self.lecturas.values()) * 2 < max(len(self.lecturas), 1):
            self.motivos.append(f"pocas lecturas respondieron 2xx: {self.lecturas_2xx()}")

    def lecturas_2xx(self) -> str:
        return f"{sum(self.lecturas.values())} de {len(self.lecturas)} sin id en la ruta"

    def resumen(self, semilla: str) -> str:
        def dato(valor: object) -> object:
            return "sin dato" if valor is None else valor

        filtrada = " (corrida filtrada con CONTRATO_OPERACION)" if FILTRADA else ""
        lineas = [
            "## Contrato de API (Schemathesis)",
            "",
            f"**Resultado: {'ROJO' if self.motivos else 'VERDE'}**",
            *(f"- Motivo: {m}" for m in self.motivos),
            "",
            f"- Operaciones probadas: {dato(self.probadas)}; seleccionadas: {dato(self.seleccionadas)};"
            f" excluidas: {dato(self.excluidas)}{filtrada}",
            f"- Casos: {self.casos}",
            f"- Respuestas 5xx: {sum(n for e, n in self.estados.items() if e >= 500)}",
            f"- Respuestas 401: {self.estados[401]}",
            f"- Respuestas por estado: {', '.join(f'{e} ({n})' for e, n in sorted(self.estados.items()))}",
            f"- Lecturas con 2xx: {self.lecturas_2xx()}",
            f"- Duración: {'sin dato' if self.duracion is None else f'{self.duracion:.0f} s'}",
            f"- Semilla: {semilla}",
            "- Las rutas del teléfono (`/hojas-ruta/mia*`, `/sync/eventos`, `/evidencias/{id}`) solo prueban su 403.",
            "",
            f"### Escrituras con 2xx: {sum(self.escrituras.values())} (revisar que no tocaron datos existentes)",
            *(f"- {o}: {n}" for o, n in sorted(self.escrituras.items())),
            "",
            f"### Incumplimientos informativos: {sum(self.informativos.values())} (no hacen fallar el paso)",
            *(f"- {t}: {n}" for t, n in self.informativos.most_common()),
        ]
        if self.con_5xx:
            lineas += ["", "### Operaciones con 5xx", "Para repetir cada fallo, con las mismas variables:", "```bash"]
            fases = os.environ.get("CONTRATO_FASES")
            antes = f"CONTRATO_FASES={fases} " if fases else ""
            entorno = os.environ.get("CONTRATO_ENTORNO", "dev")
            lineas += [
                f"{antes}CONTRATO_SEMILLA={semilla} CONTRATO_OPERACION='{o}' bash scripts/contrato-api.sh {entorno}"
                for o in self.con_5xx
            ]
            lineas.append("```")
        return "\n".join(lineas) + "\n"


def main() -> int:
    directorio, codigo, sesion, semilla = pathlib.Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3], sys.argv[4]
    cortada = codigo == CORTADA_POR_TIEMPO
    corrida = Corrida()
    # Cada reporte por separado: si uno falta o no se entiende, se cuenta lo que diga el otro y el paso falla.
    for nombre, leer in (
        ("NDJSON", lambda: corrida.leer_interacciones(leer_eventos(leer_reporte(directorio, "ndjson-*.ndjson"), cortada))),
        ("JSON", lambda: corrida.leer_resumen(json.loads(leer_reporte(directorio, "json-*.json")))),
    ):
        try:
            leer()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            corrida.motivos.append(f"reporte {nombre} ausente o ilegible ({escapar(str(error), 200)})")
    corrida.juzgar(codigo, sesion)

    for linea in corrida.lineas_5xx:
        print(linea)
    texto = corrida.resumen(semilla)
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if destino:
        with open(destino, "a", encoding="utf-8") as f:
            f.write(texto)
        # El motivo también queda en el log del paso.
        print(f"contrato: {'ROJO' if corrida.motivos else 'VERDE'} (semilla {semilla})")
        for motivo in corrida.motivos:
            print(f"- {motivo}")
    else:
        print(texto, end="")
    return 1 if corrida.motivos else 0


if __name__ == "__main__":
    sys.exit(main())
