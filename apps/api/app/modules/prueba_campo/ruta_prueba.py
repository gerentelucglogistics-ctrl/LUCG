"""Ruta fija de la prueba de campo (fase 0.3, D-11). Datos falsos; los nombres de estado, causas y receptores
se copian literalmente de docs/dominio (estados.md y catalogos.md). El plan 08 imprime las etiquetas con esta
misma ruta: no cambiar sin cambiar ambos."""

import uuid
from typing import Final, TypedDict

RUTA_ID: Final = uuid.UUID("00000000-0000-0000-0000-0000000000a3")
VERSION: Final = 1
CUENTA_PRUEBA_ID: Final = "00000000-0000-0000-0000-000000000030"

# Fila ASIGNADO de docs/dominio/estados.md: estado previo a la recepción por escaneo (no EN_PODER_REPARTIDOR).
ESTADO_CODIGO: Final = "ASIGNADO"
ESTADO_NOMBRE: Final = "Asignado al repartidor"
GRUPO: Final = "asignados"  # grupo del panel «Asignados a repartidores» en kebab-case
GRUPO_NOMBRE: Final = "Asignados a repartidores"

# Municipios de Urabá (sección municipios de catalogos.md), rotados por parada.
MUNICIPIOS: Final = ("Apartadó", "Carepa", "Chigorodó", "Turbo", "Necoclí")

BULTOS_EXTRA: Final = {"03": 1, "07": 1}  # envíos con un segundo bulto (12 bultos en total)
RECAUDOS: Final = {"04": 85000, "08": 120000}


class Causa(TypedDict):
    codigo: str
    nombre: str
    categoria: str


class Receptor(TypedDict):
    codigo: str
    nombre: str


CAUSAS_NOVEDAD: Final[list[Causa]] = [
    {"codigo": "AUSENTE", "nombre": "Destinatario ausente", "categoria": "No entregado"},
    {"codigo": "NO_CONTACTABLE", "nombre": "No contactable", "categoria": "No entregado"},
    {"codigo": "RECHAZADO", "nombre": "Rechazado", "categoria": "No entregado"},
    {"codigo": "DIRECCION_INCORRECTA", "nombre": "Dirección incorrecta", "categoria": "Debido al remitente"},
    {"codigo": "ZONA_RIESGO", "nombre": "Zona peligrosa", "categoria": "Reprogramado"},
    {"codigo": "CLIMA", "nombre": "Condiciones naturales", "categoria": "Reprogramado"},
    {"codigo": "DANO", "nombre": "Bulto dañado", "categoria": "Novedad"},
    {
        "codigo": "REPROGRAMADO_DESTINATARIO",
        "nombre": "Reprogramado por el destinatario",
        "categoria": "Reprogramado",
    },
    {"codigo": "OTRO", "nombre": "Otras novedades", "categoria": "Novedad"},
]

TIPOS_RECEPTOR: Final[list[Receptor]] = [
    {"codigo": "DESTINATARIO", "nombre": "Destinatario"},
    {"codigo": "FAMILIAR", "nombre": "Familiar"},
    {"codigo": "HIJO", "nombre": "Hijo o hija"},
    {"codigo": "PADRE", "nombre": "Padre o madre"},
    {"codigo": "AMIGO", "nombre": "Amigo"},
    {"codigo": "AUTORIZADO", "nombre": "Persona autorizada"},
    {"codigo": "PORTERIA", "nombre": "Portería"},
    {"codigo": "VECINO", "nombre": "Vecino"},
    {"codigo": "TIENDA", "nombre": "Tienda o establecimiento autorizado"},
    {"codigo": "OTRO", "nombre": "Otro receptor"},
]


class Parada(TypedDict):
    id: uuid.UUID
    orden: int
    envio_ref: str
    destinatario: str
    telefono: str
    direccion: str
    municipio: str
    estado_codigo: str
    estado_nombre: str
    grupo: str
    bultos: list[dict[str, str]]
    recaudo: int | None


def _parada(n: int) -> Parada:
    nn = f"{n:02d}"
    ref = f"LUCG-PRUEBA-{nn}"
    return {
        "id": uuid.uuid5(RUTA_ID, ref),
        "orden": n,
        "envio_ref": ref,
        "destinatario": f"Destinatario de prueba {nn}",
        "telefono": f"+57 300 000 00{nn}",
        "direccion": f"Calle de prueba {nn} # 1-{nn}",
        "municipio": MUNICIPIOS[(n - 1) % len(MUNICIPIOS)],
        "estado_codigo": ESTADO_CODIGO,
        "estado_nombre": ESTADO_NOMBRE,
        "grupo": GRUPO,
        "bultos": [{"bulto_ref": f"{ref}-{k}"} for k in range(1, 2 + BULTOS_EXTRA.get(nn, 0))],
        "recaudo": RECAUDOS.get(nn),
    }


PARADAS: Final[list[Parada]] = [_parada(n) for n in range(1, 11)]
ENVIOS_RUTA: Final = frozenset(p["envio_ref"] for p in PARADAS)
