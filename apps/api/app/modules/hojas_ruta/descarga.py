"""Ruta descargada al teléfono (fase 3.2; D-06, D-07, D-12, D-16; ADR-030 §5; regla 5).

`instantanea` arma la ruta de hoy del repartidor de la sesión para trabajar sin red. La ruta HTTP (solo con
teléfono activo) la agrega el plan 07.

- **Paradas (D-06):** un envío por parada con los datos mínimos para entregarlo: nombre, teléfono, dirección
  e indicaciones del destinatario, municipio y zona; teléfono, WhatsApp y mapa los calcula `contacto.py`
  (D-10 de 3.2). Nada más del envío sale de aquí (T-3.2-18): ni lo que declara la cuenta ni quien envía ni el
  resto del JSON del destinatario. Un envío IMILE llega sin destinatario: esos campos van en null (no se
  inventa nada).
- **Reglas de entrega (fase 3.3; D-09, D-12, D-16):** cada parada lleva las reglas del contrato vigente de su
  cuenta (`reglas_vigentes`, leídas una vez por cuenta; las claves ausentes valen lo de `ReglasContrato`):
  evidencias exigidas, receptores (`receptores_permitidos` ∩ catálogo activo, leído una vez; sin
  `firma_delegada_permitida` solo DESTINATARIO), si se exige firma y si se permite recaudo. `recaudo` solo
  sale con `recaudo_permitido` y monto > 0; `estado_recaudo` dice si ya se cobró. La app las refleja sin
  decidir (regla 5); el servidor las revalida al sincronizar.
- **Causas e intentos (fase 3.4; D-02, D-05..D-08):** la ruta lleva una vez las causas activas de
  `app.causas_novedad` ordenadas por código, con la evidencia que exige cada una (`exige_foto`, `exige_nota`),
  y cada parada los intentos usados / máximo, si están agotados y la fecha acordada vigente, de
  la política de `envios.intentos` (una lectura para todas las paradas, a la hora de la descarga). Solo para
  mostrar: la API revalida la causa y la evidencia al sincronizar y aplica la política al asignar (regla 5).
  Fase 3.5 (D-15, ADR-034 §11): también `ventana_vence` y `reprogramar_hasta` (con el INTENTO_FALLIDO de hoy
  simulado: la novedad que el repartidor registre es un intento), de otra lectura de `envios.intentos` para
  todas las paradas; el teléfono limita con ella el selector de fecha, la API sigue validando.
- **Plazo (fase 4.3; D-14, ADR-037 §8):** cada parada lleva `fecha_limite` y `amarillo_desde`, con las horas
  de amarillo de su cuenta (`envios.semaforo`, una lectura para toda la ruta). Nunca un nivel.
- **Receptor (D-10 de 3.3, T-3.3-43):** la ruta nunca lleva datos de un receptor (nombre, documento) de
  entregas anteriores: no se leen eventos.
- **Versión (D-07):** `sha256:` + huella del contenido canónico (hoja, paradas, lecturas y causas, sin
  `generada_en`)
  con el canon de `core/idempotency._hash`: misma ruta ⇒ misma versión.
- **Lecturas (D-12, D-16, Pitfall 10):** para cada bulto de la hoja (también los ya recibidos) y cada código
  con que se puede leer (código del bulto, etiqueta LUCG canónica si la cuenta no tiene conector y el bulto
  tiene posición en la relación, guía LUCG y referencias externas del envío), lo que respondería
  `identificar_bulto(s, codigo, admite=_ADMITE, elegir_por_guia=False)`: BULTO (de esta hoja),
  LEER_CODIGO_BULTO (incluye AGOTADO) o AMBIGUO. Lo que señala un bulto ajeno o nada no entra (T-3.2-20).
  Se calcula con consultas de conjunto que replican los niveles de `envios/resolver.py` (mismos joins, misma
  regla de vigentes) bajo el mismo contexto RLS; `test_lecturas_paridad.py` lo comprueba contra el
  resolvedor.

Todas las consultas son constantes `text(...)`.
"""

import hashlib
import json
import uuid
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.auth import Principal
from app.core.db import fijar_contexto
from app.modules.cuentas.esquemas import ReceptorOpcionOut
from app.modules.cuentas.reglas import ReglasContrato
from app.modules.cuentas.servicio import PREDICADO_CONECTOR
from app.modules.envios import intentos
from app.modules.envios.estados import TERMINALES, EstadoOperativo
from app.modules.envios.resolver import LONGITUD_MAXIMA
from app.modules.envios.semaforo import horas_amarillo_por_cuenta
from app.modules.envios.servicio import reglas_vigentes
from app.modules.envios.vencimientos import amarillo_desde
from app.modules.etiquetas.codigo import codigo_etiqueta, codigo_mostrado, leer_etiqueta, normalizar_lectura
from app.modules.hojas_ruta.contacto import contacto, enlace_mapa
from app.modules.hojas_ruta.esquemas import (
    BultoParadaOut,
    CausaRutaOut,
    HojaDescargadaOut,
    LecturaRutaOut,
    ParadaRutaOut,
    ReglasEntregaOut,
    ResultadoLectura,
    RutaDescargadaOut,
)
from app.modules.hojas_ruta.repartidor import hoja_de_hoy
from app.modules.liquidacion.repartidores import hoy_bogota

#: Conector cuyas cuentas nunca se leen por etiqueta LUCG (el mismo de `envios/resolver.py`).
_CONECTOR = "IMILE"
_TERMINALES = sorted(e.value for e in TERMINALES)
_VIGENTE = "e.estado_operativo::text <> all(:terminales) as vigente"
_DESDE_BULTO = (
    " from app.bultos b join app.envios e on e.id = b.envio_id join app.cuentas c on c.id = e.cuenta_id"
)

# Los bultos de la hoja con lo que la parada muestra (molde de `repartidor._BULTO`); `posicion_relacion` es la
# de la etiqueta LUCG (solo de relacion_bultos, como el resolvedor). Un FALTANTE, SINIESTRADO o ANULADO
# conserva la hoja (ADR-029 §2), pero el repartidor ya no puede hacer nada con él: no baja al teléfono.
_BULTOS_HOJA = text(
    f"""
    select b.id as bulto_id, b.envio_id, b.codigo, b.estado::text as estado, e.guia_lucg, c.nombre as cuenta,
      e.destinatario->>'nombre' as destinatario, e.destinatario->>'telefono' as telefono,
      e.destinatario->>'indicaciones' as indicaciones, e.direccion, m.nombre as municipio, z.nombre as zona,
      e.cuenta_id, e.fecha_limite, e.monto_recaudo, e.estado_recaudo::text as estado_recaudo,
      coalesce(rel.origen = 'CAPTURA' or not rb.anunciado, false) as de_captura,
      rb.posicion as posicion_relacion,
      coalesce(rb.posicion, (select count(*) from app.bultos x where x.envio_id = b.envio_id
        and (x.codigo, x.id) <= (b.codigo, b.id))) as posicion,
      (select count(*) from app.bultos x where x.envio_id = b.envio_id) as total,
      not ({PREDICADO_CONECTOR}) as admite_etiqueta
    {_DESDE_BULTO}
    left join app.municipios m on m.codigo = e.municipio_codigo
    left join app.zonas z on z.id = e.zona_id
    left join app.relacion_bultos rb on rb.bulto_id = b.id
    left join app.relaciones rel on rel.id = rb.relacion_id
    where b.hoja_ruta_id = :h
      and b.estado::text not in ('FALTANTE', 'SINIESTRADO', 'ANULADO')
    order by e.guia_lucg, posicion, b.id
    """  # noqa: S608
)
_RECEPTORES_ACTIVOS = text("select codigo, nombre from app.tipos_receptor where activo")
_CAUSAS_ACTIVAS = text(
    "select codigo, nombre, categoria, exige_foto, exige_nota from app.causas_novedad where activo"
    " order by codigo"
)
_REFERENCIAS = text("select envio_id, valor from app.referencias_externas where envio_id = any(:envios)")

# Niveles del resolvedor, por conjunto de códigos (mismos joins que `resolver._BULTO` y `_ENVIOS_POR_NIVEL`).
_POR_ETIQUETA = text(
    f"""
    select e.guia_lucg, rb.posicion, b.id as bulto_id {_DESDE_BULTO}
    join app.relacion_bultos rb on rb.bulto_id = b.id
    where e.guia_lucg = any(:guias) and not ({PREDICADO_CONECTOR})
    """
)
_POR_CODIGO = text(
    f"select b.codigo as valor, b.id, {_VIGENTE} {_DESDE_BULTO} where b.codigo = any(:codigos)"
)
_POR_GUIA = text(
    f"select e.guia_lucg as valor, e.id, {_VIGENTE} from app.envios e"  # noqa: S608
    " where e.guia_lucg = any(:codigos)"
)
_POR_REFERENCIA = text(
    f"select distinct r.valor, e.id, {_VIGENTE} from app.referencias_externas r"  # noqa: S608
    " join app.envios e on e.id = r.envio_id where r.valor = any(:codigos)"
)
_BULTOS_DE_ENVIOS = text(f"select b.envio_id, b.id {_DESDE_BULTO} where b.envio_id = any(:envios)")


@dataclass(frozen=True)
class _Coincidencia:
    id: uuid.UUID  # bulto (nivel código) o envío (niveles guía y referencia)
    vigente: bool


Lectura = tuple[ResultadoLectura, uuid.UUID | None]


def instantanea(s: Session, principal: Principal) -> RutaDescargadaOut:
    """La ruta de hoy del repartidor de la sesión, con versión y mapa de lecturas; sin hoja hoy, `hoja` null
    y listas vacías. La hoja CERRADA baja con su estado (D-12 de 3.4)."""
    fijar_contexto(s, principal)
    ahora = datetime.now(UTC)
    hoy = hoy_bogota()
    # D-12 de 3.4: la hoja de hoy CERRADA también baja, con su estado: el teléfono deja de pedir la ubicación
    # y de ofrecer entregar o reportar novedad (lo que suba después, la API lo rechaza HOJA_CERRADA).
    h = hoja_de_hoy(s, uuid.UUID(principal.user_id), con_cerrada=True)
    hoja: HojaDescargadaOut | None = None
    paradas: list[ParadaRutaOut] = []
    lecturas: list[LecturaRutaOut] = []
    if h is not None:
        hoja = HojaDescargadaOut(id=h.id, numero=h.numero, estado=h.estado, vehiculo_placa=h.vehiculo_placa)
        filas = [dict(f) for f in s.execute(_BULTOS_HOJA, {"h": h.id, "conector": _CONECTOR}).mappings()]
        referencias: dict[uuid.UUID, list[str]] = defaultdict(list)
        envios = list(dict.fromkeys(f["envio_id"] for f in filas))
        for r in s.execute(_REFERENCIAS, {"envios": envios}):
            referencias[r.envio_id].append(r.valor)
        cuentas = {f["cuenta_id"] for f in filas}
        reglas = _reglas_por_cuenta(s, cuentas)
        paradas = _paradas(
            filas,
            reglas,
            horas_amarillo_por_cuenta(s, list(cuentas)),
            intentos.politicas_de(s, envios, ahora),
            intentos.reprogramar_hasta_de(s, envios, ahora, simular_fallido=True),
        )
        lecturas = _lecturas(s, filas, referencias)
    causas = [CausaRutaOut.model_validate(dict(f)) for f in s.execute(_CAUSAS_ACTIVAS).mappings()]
    contenido = {
        "hoja": None if hoja is None else hoja.model_dump(mode="json"),
        "paradas": [p.model_dump(mode="json") for p in paradas],
        "lecturas": [x.model_dump(mode="json") for x in lecturas],
        "causas": [c.model_dump(mode="json") for c in causas],
    }
    return RutaDescargadaOut(
        fecha=hoy,
        generada_en=ahora,
        version=f"sha256:{_huella(contenido)}",
        hoja=hoja,
        paradas=paradas,
        lecturas=lecturas,
        causas=causas,
    )


def _huella(contenido: Mapping[str, Any]) -> str:
    """sha256 del JSON canónico (el canon de `core/idempotency._hash`)."""
    canonico = json.dumps(contenido, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonico.encode()).hexdigest()


# --- paradas (D-06) ---------------------------------------------------------------------------------------


_DEFECTO = ReglasContrato()
_DESTINATARIO = "DESTINATARIO"


def _reglas_por_cuenta(s: Session, cuentas: Iterable[uuid.UUID]) -> dict[uuid.UUID, ReglasEntregaOut]:
    """Reglas de entrega del contrato vigente de cada cuenta: una lectura por cuenta y una del catálogo."""
    cuentas = sorted(cuentas)
    if not cuentas:
        return {}
    activos = {f.codigo: f.nombre for f in s.execute(_RECEPTORES_ACTIVOS)}
    return {c: _reglas_entrega(reglas_vigentes(s, c), activos) for c in cuentas}


def _reglas_entrega(reglas: Mapping[str, Any], activos: Mapping[str, str]) -> ReglasEntregaOut:
    def regla(clave: str) -> Any:
        return reglas.get(clave, getattr(_DEFECTO, clave))

    delegada = bool(regla("firma_delegada_permitida"))
    permitidos = dict.fromkeys(str(c) for c in regla("receptores_permitidos"))  # sin repetidos, en orden
    evidencias = list(regla("evidencias_requeridas"))
    return ReglasEntregaOut(
        evidencias_requeridas=evidencias,
        receptores=[
            ReceptorOpcionOut(codigo=c, nombre=activos[c])
            for c in permitidos
            if c in activos and (delegada or c == _DESTINATARIO)
        ],
        firma_requerida="firma" in evidencias,
        recaudo_permitido=bool(regla("recaudo_permitido")),
    )


def _paradas(
    filas: Sequence[Mapping[str, Any]],
    reglas: Mapping[uuid.UUID, ReglasEntregaOut],
    horas_amarillo: Mapping[uuid.UUID, int],
    politicas: Mapping[uuid.UUID, intentos.PoliticaIntentos],
    reprogramar_hasta: Mapping[uuid.UUID, date | None],
) -> list[ParadaRutaOut]:
    por_envio: dict[uuid.UUID, list[Mapping[str, Any]]] = defaultdict(list)
    for f in filas:  # ya en orden de guía y posición
        por_envio[f["envio_id"]].append(f)
    return [
        _parada(
            bultos,
            reglas[bultos[0]["cuenta_id"]],
            horas_amarillo[bultos[0]["cuenta_id"]],
            politicas[envio],
            reprogramar_hasta[envio],
        )
        for envio, bultos in por_envio.items()
    ]


def _parada(
    bultos: Sequence[Mapping[str, Any]],
    reglas: ReglasEntregaOut,
    horas_amarillo: int,
    politica: intentos.PoliticaIntentos,
    reprogramar_hasta: date | None,
) -> ParadaRutaOut:
    e = bultos[0]
    telefono, whatsapp = contacto(e["telefono"])
    monto: Decimal | None = e["monto_recaudo"]
    cobra = reglas.recaudo_permitido and monto is not None and monto > 0
    return ParadaRutaOut(
        envio_id=e["envio_id"],
        guia_lucg=e["guia_lucg"],
        cuenta=e["cuenta"],
        destinatario=_texto(e["destinatario"]),
        telefono=telefono,
        whatsapp=whatsapp,
        direccion=_texto(e["direccion"]),
        municipio=e["municipio"],
        zona=e["zona"],
        indicaciones=_texto(e["indicaciones"]),
        recaudo=monto if cobra else None,
        estado_recaudo=e["estado_recaudo"],
        reglas_entrega=reglas,
        mapa=enlace_mapa(e["direccion"], e["municipio"]),
        intentos_usados=politica.usados,
        intentos_maximo=politica.maximo,
        intentos_agotados=politica.agotado,
        fecha_acordada=politica.fecha_acordada,
        ventana_vence=politica.ventana_vence,
        reprogramar_hasta=reprogramar_hasta,
        fecha_limite=e["fecha_limite"],
        amarillo_desde=amarillo_desde(e["fecha_limite"], horas_amarillo),
        bultos=[
            BultoParadaOut(
                bulto_id=b["bulto_id"],
                codigo_mostrado=codigo_mostrado(
                    b["codigo"],
                    de_captura=bool(b["de_captura"]),
                    guia=b["guia_lucg"],
                    posicion=int(b["posicion"]),
                ),
                posicion=f"{b['posicion']} de {b['total']}",
                estado=EstadoOperativo(b["estado"]),
            )
            for b in bultos
        ],
    )


def _texto(valor: str | None) -> str | None:
    limpio = (valor or "").strip()
    return limpio or None


# --- lecturas (D-12, D-16) --------------------------------------------------------------------------------


def _lecturas(
    s: Session, filas: Sequence[Mapping[str, Any]], referencias: Mapping[uuid.UUID, list[str]]
) -> list[LecturaRutaOut]:
    """Cada código con que se lee un bulto de la hoja y lo que respondería el resolvedor (ver el módulo)."""
    codigos = _codigos(filas, referencias)
    de_la_hoja = {f["bulto_id"] for f in filas}
    resolver = _Resolvedor(s, codigos)
    salida: list[LecturaRutaOut] = []
    for codigo in sorted(codigos):
        lectura = resolver.lectura(codigo)
        if lectura is None:
            continue
        resultado, bulto = lectura
        if resultado == "BULTO" and bulto not in de_la_hoja:
            continue  # señala un bulto de otra hoja (T-3.2-20)
        salida.append(LecturaRutaOut(codigo=codigo, resultado=resultado, bulto_id=bulto))
    return salida


def _codigos(filas: Sequence[Mapping[str, Any]], referencias: Mapping[uuid.UUID, list[str]]) -> set[str]:
    codigos: set[str] = set()
    for f in filas:
        codigos |= {f["codigo"], f["guia_lucg"], *referencias.get(f["envio_id"], ())}
        if f["admite_etiqueta"] and f["posicion_relacion"] is not None:
            codigos.add(codigo_etiqueta(f["guia_lucg"], int(f["posicion_relacion"])))
    # Solo lo que el teléfono buscaría tal cual: la lectura ya normalizada y dentro del largo admitido.
    return {c for c in codigos if c and normalizar_lectura(c) == c and len(c) <= LONGITUD_MAXIMA}


def _vigentes(coincidencias: list[_Coincidencia]) -> list[_Coincidencia]:
    """Entre varias coincidencias cuentan solo las vigentes; si ninguna lo es, todas (como
    `resolver._vigentes`)."""
    if len(coincidencias) <= 1:
        return coincidencias
    return [c for c in coincidencias if c.vigente] or coincidencias


def _agrupar(filas: Iterable[Any]) -> dict[str, list[_Coincidencia]]:
    grupos: dict[str, list[_Coincidencia]] = defaultdict(list)
    for f in filas:
        grupos[f.valor].append(_Coincidencia(uuid.UUID(str(f.id)), bool(f.vigente)))
    return grupos


class _Resolvedor:
    """Los niveles de `identificar_bulto(elegir_por_guia=False)` para un conjunto de códigos, con una consulta
    por nivel en lugar de una por código."""

    def __init__(self, s: Session, codigos: set[str]) -> None:
        lista = sorted(codigos)
        params = {"codigos": lista, "terminales": _TERMINALES}
        etiquetas = {c: leida for c in lista if (leida := leer_etiqueta(c)) is not None}
        self._etiquetas: dict[tuple[str, int], uuid.UUID] = {}
        if etiquetas:
            guias = sorted({g for g, _ in etiquetas.values()})
            for f in s.execute(_POR_ETIQUETA, {"guias": guias, "conector": _CONECTOR}):
                self._etiquetas[(f.guia_lucg, int(f.posicion))] = uuid.UUID(str(f.bulto_id))
        self._leidas = etiquetas
        self._por_codigo = _agrupar(s.execute(_POR_CODIGO, params))
        self._por_guia = _agrupar(s.execute(_POR_GUIA, params))
        self._por_referencia = _agrupar(s.execute(_POR_REFERENCIA, params))
        envios = sorted({c.id for g in (*self._por_guia.values(), *self._por_referencia.values()) for c in g})
        self._bultos: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
        if envios:
            for f in s.execute(_BULTOS_DE_ENVIOS, {"envios": envios}):
                self._bultos[uuid.UUID(str(f.envio_id))].append(uuid.UUID(str(f.id)))

    def lectura(self, codigo: str) -> Lectura | None:
        """BULTO, LEER_CODIGO_BULTO o AMBIGUO; None si el resolvedor diría NO_ENCONTRADO."""
        leida = self._leidas.get(codigo)
        if leida is not None and (bulto := self._etiquetas.get(leida)) is not None:
            return "BULTO", bulto
        por_codigo = _vigentes(self._por_codigo.get(codigo, []))
        if len(por_codigo) == 1:
            return "BULTO", por_codigo[0].id
        if por_codigo:
            return "AMBIGUO", None
        for nivel in (self._por_guia, self._por_referencia):
            envios = _vigentes(nivel.get(codigo, []))
            if len(envios) > 1:
                return "AMBIGUO", None
            if envios:
                bultos = self._bultos.get(envios[0].id, [])
                if not bultos:
                    return None
                return ("BULTO", bultos[0]) if len(bultos) == 1 else ("LEER_CODIGO_BULTO", None)
        return None
