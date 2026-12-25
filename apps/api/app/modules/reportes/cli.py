"""El reporte diario a mano, para ensayarlo fuera de prod (D-05, D-06 de 4.2, ADR-036).

Uso:
    APP_ENV=local uv run python -m app.modules.reportes.cli emitir --cuenta <uuid> --dia AAAA-MM-DD \\
        [--ahora 2026-12-27T07:00:00-05:00]
    APP_ENV=local uv run python -m app.modules.reportes.cli estado [--cuenta <uuid>] --dia AAAA-MM-DD
    APP_ENV=local uv run python -m app.modules.reportes.cli encendidas
    just reportes-dev emitir ...   (solo dev, con el token de Railway dev)

`emitir` hace en este proceso, sin cola, lo que hacen los jobs del worker con los mismos servicios: emite en
una sola foto (con la hora de `--ahora`, ISO-8601 con zona, o la de la base), guarda el Excel e intenta el
correo con el transporte configurado. Repetirlo no crea otro reporte ni otro correo.

`estado` da una línea por reporte del día: cuenta, estado del último correo, resultado del reconteo, hora de
emisión y cuántas notificaciones quedaron ENVIADA.

`encendidas` da una línea por cuenta ACTIVA con el reporte encendido en un contrato vigente, futuro o cerrado
hace 7 días o menos. `prueba=si`: el nombre empieza por «E2E Reporte » y el único destinatario es la
dirección de entrega simulada del proveedor. Con alguna `prueba=no` sale con código 4: en dev no se enciende
ninguna cuenta real.

La salida lleva solo ids internos, estados y conteos: nunca nombres, correos ni guías. Un error se avisa con
su código de dominio o solo con el nombre de su tipo.

Regla 9, cerrada por defecto (T-4.2-38): usa la guardia de `envios.cli_custodia` (APP_ENV explícito en local,
test o dev; ni la URL de la base ni ningún argumento mencionan prod) y se niega con código 3 antes de abrir
conexión.

Código de salida: 0 bien, 1 error, 2 argumento inválido, 3 ambiente o argumento no permitido, 4 hay una
cuenta encendida que no es de prueba.
"""

import argparse
import sys
import uuid
from collections import Counter
from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text

from app.core.correo import transporte_configurado
from app.core.db import SessionLocal, fijar_contexto
from app.core.errors import ErrorDominio
from app.modules.envios.cli_custodia import ambiente_permitido
from app.modules.envios.plazos import BOGOTA
from app.modules.recepcion import notificaciones
from app.modules.reportes import archivo, diario

PREFIJO_PRUEBA = "E2E Reporte "
#: Dirección de Resend que acepta el correo sin entregarlo a nadie.
DESTINATARIOS_PRUEBA = ("delivered@resend.dev",)

_RECONTEO = text("select reconteo->>'estado' from app.reportes_diarios where id = :id")
_ESTADO = text(
    "select r.cuenta_id, r.reconteo->>'estado' as reconteo, r.emitido_en,"
    " (select n.estado from app.notificaciones n where n.reporte_diario_id = r.id"
    "   order by n.creado_en desc, n.id desc limit 1) as correo,"
    " (select count(*) from app.notificaciones n where n.reporte_diario_id = r.id"
    "   and n.estado = 'ENVIADA') as enviadas"
    " from app.reportes_diarios r where r.dia = :dia"
    " and (cast(:c as uuid) is null or r.cuenta_id = cast(:c as uuid)) order by r.cuenta_id"
)
# `desde`: hace 7 días, así entra el contrato cerrado cuyo último día aún se puede emitir.
_ENCENDIDAS = text(
    "select c.id, c.nombre, case"
    "  when bool_or(k.vigente_desde <= :hoy and (k.vigente_hasta is null or k.vigente_hasta >= :hoy))"
    "  then 'vigente' when bool_or(k.vigente_desde > :hoy) then 'futuro' else 'cerrado' end as contrato"
    " from app.cuentas c join app.contratos k on k.cuenta_id = c.id"
    " and k.formato_reporte @> cast('{\"envio_diario\": true}' as jsonb)"
    " and (k.vigente_hasta is null or k.vigente_hasta >= :desde)"
    " where c.estado = 'ACTIVA' group by c.id order by c.id"
)


def _aviso(mensaje: str) -> None:
    sys.stderr.write(f"reportes: {mensaje}\n")


def _linea(texto: str) -> None:
    sys.stdout.write(f"{texto}\n")


def _con_zona(valor: str) -> datetime:
    hora = datetime.fromisoformat(valor)
    if hora.tzinfo is None:
        raise ValueError("sin zona horaria")
    return hora


def emitir(cuenta: uuid.UUID, dia: date, ahora: datetime | None) -> int:
    with diario.sesion_de_foto() as s:
        emision = diario.emitir(s, cuenta, dia, ahora=ahora or diario.hora_de_la_base(s))
    if emision is None:
        _linea("reporte: ninguno (la cuenta no lo tiene ese día)")
        return 0
    with SessionLocal() as s:
        pendientes = archivo.procesar_reporte(s, emision.reporte_id)
    correos: Counter[str | None] = Counter()
    for nid in pendientes:
        with SessionLocal() as s:
            correos[
                notificaciones.enviar(s, nid, transporte=transporte_configurado(), ahora=datetime.now(UTC))
            ] += 1
    with SessionLocal() as s:
        fijar_contexto(s, None)
        reconteo = s.execute(_RECONTEO, {"id": emision.reporte_id}).scalar_one()
    _linea(f"reporte: {'nuevo' if emision.nuevo else 'existente'}")
    _linea(f"contenido: {'si' if emision.con_contenido else 'no'}")
    _linea(f"reconteo: {reconteo or 'sin'}")
    _linea("correos: " + (" ".join(f"{e}={n}" for e, n in sorted(correos.items(), key=str)) or "0"))
    return 0


def estado(cuenta: uuid.UUID | None, dia: date) -> int:
    with SessionLocal() as s:
        fijar_contexto(s, None)
        filas = s.execute(_ESTADO, {"dia": dia, "c": cuenta}).all()
    for f in filas:
        emitido = f.emitido_en.astimezone(BOGOTA).isoformat(timespec="minutes")
        _linea(
            f"cuenta={f.cuenta_id} correo={f.correo or 'ninguno'} reconteo={f.reconteo or 'sin'}"
            f" emitido={emitido} enviadas={f.enviadas}"
        )
    if not filas:
        _linea("reportes: 0")
    return 0


def encendidas() -> int:
    codigo = 0
    with SessionLocal() as s:
        fijar_contexto(s, None)
        hoy = diario.hora_de_la_base(s).astimezone(BOGOTA).date()
        desde = hoy - timedelta(days=diario.DIAS_RECUPERACION)
        filas = s.execute(_ENCENDIDAS, {"hoy": hoy, "desde": desde}).all()
        for f in filas:
            prueba = (
                f.nombre.startswith(PREFIJO_PRUEBA)
                and notificaciones.destinatarios(s, f.id) == DESTINATARIOS_PRUEBA
            )
            if not prueba:
                codigo = 4
            _linea(f"cuenta={f.id} contrato={f.contrato} prueba={'si' if prueba else 'no'}")
    if not filas:
        _linea("encendidas: 0")
    return codigo


def _argumentos() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="reportes", description=__doc__)
    sub = p.add_subparsers(dest="orden", required=True)
    e = sub.add_parser("emitir", help="emite el reporte de una cuenta y un día, con su Excel y su correo")
    e.add_argument("--cuenta", required=True, type=uuid.UUID)
    e.add_argument("--dia", required=True, type=date.fromisoformat)
    e.add_argument("--ahora", type=_con_zona, help="ISO-8601 con zona horaria (por defecto, la de la base)")
    c = sub.add_parser("estado", help="correo y reconteo de los reportes de un día")
    c.add_argument("--cuenta", type=uuid.UUID)
    c.add_argument("--dia", required=True, type=date.fromisoformat)
    sub.add_parser("encendidas", help="cuentas que tienen o tendrán el reporte encendido")
    return p


def main(argv: list[str] | None = None) -> int:
    argumentos = sys.argv[1:] if argv is None else argv
    if not ambiente_permitido(argumentos):
        _aviso("solo corre en local, test o dev (regla 9)")
        return 3
    try:
        args = _argumentos().parse_args(argumentos)
    except SystemExit:
        return 2
    try:
        if args.orden == "emitir":
            return emitir(args.cuenta, args.dia, args.ahora)
        if args.orden == "estado":
            return estado(args.cuenta, args.dia)
        return encendidas()
    except ErrorDominio as e:
        _aviso(e.codigo)
    except Exception as e:  # el texto de un error de la base trae los parámetros: solo el tipo
        _aviso(f"operación interrumpida ({type(e).__name__})")
    return 1


if __name__ == "__main__":
    sys.exit(main())
