"""RLS completa (D-19, regla 1 de CLAUDE.md; ADR-012, ADR-016, ADR-020): la prueba que obliga a toda tabla.

Dos capas, ambas contra la base local:

A. Estructural, sobre el catálogo del sistema (`pg_class`, `pg_policies`, `pg_proc`). No necesita datos y
   obliga a las tablas futuras: una tabla nueva en `app` sin RLS, sin políticas o sin `cuenta_id`
   justificado hace fallar la prueba hasta que alguien la declare en las listas de abajo.
B. Matriz con dos cuentas (A y B) sembradas en TODAS las tablas con `cuenta_id` y los tres roles externos
   (administrador, operador, consulta): con el contexto de A no se ve nada de B y no se escribe nada de B.

La separación entre los roles internos (bodega, repartidor, coordinador...) NO se hace en la RLS:
`interno_todo` les da todo a nivel de base y las restricciones por rol viven en la API (matriz de
permisos). La última prueba de la matriz lo documenta para que nadie lo dé por hecho.

Las listas son explícitas a propósito: cualquier excepción nueva debe justificarse aquí y, si es de fondo,
respaldarse con un ADR.
"""

# Los nombres de tabla de los f-strings salen del catálogo (information_schema), nunca de una entrada externa.
# ruff: noqa: S608
import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from tests.fabricas import (
    apartar_tarifa_general,
    crear_cuenta_imile,
    crear_tarifa_cuenta,
    sembrar_cuenta_completa,
    sesion_en,
)

# --- listas de excepciones (toda entrada lleva justificación) --------------------------------------------

#: Tablas de `app` sin `cuenta_id`. Una tabla nueva sin `cuenta_id` falla hasta que se justifique aquí; una
#: entrada que sí tenga `cuenta_id` (o que ya no exista) también falla: no se acumulan entradas obsoletas.
EXCEPCIONES_SIN_CUENTA: dict[str, str] = {
    "municipios": "catálogo global de códigos estables (regla 8); lectura para todos, escritura interna",
    "zonas": "catálogo global de códigos estables (regla 8); lectura para todos, escritura interna",
    "causas_novedad": "catálogo global de códigos estables (regla 8); lectura para todos, escritura interna",
    "tipos_receptor": "catálogo global de códigos estables (regla 8); lectura para todos, escritura interna",
    "conceptos_cargo": "catálogo global de códigos estables (regla 8); lectura para todos, escritura interna",
    "roles": "catálogo global de roles por ámbito (ADR-020); lectura para todos, escritura interna",
    "motivos_bloqueo": "catálogo interno de códigos estables (regla 8): solo el personal de LUCG lo ve",
    "motivos_devolucion": "catálogo interno de códigos estables (regla 8, ADR-035): solo personal de LUCG",
    "controles_calidad": "catálogo interno de los controles de calidad de IMILE: solo el personal de LUCG",
    "vinculaciones": "catálogo global de códigos estables (regla 8): lectura para todos, escritura interna",
    "tipos_documento_repartidor": "catálogo global de códigos estables: lectura global, escritura interna",
    "textos_legales": "catálogo global de textos legales (ADR-022): lectura para todos, escritura interna",
    "bodegas": (
        "catálogo global de bodegas de LUCG (regla 8, ADR-010); lectura para todos,"
        " escritura interna por migración"
    ),
    "cuentas": "es la propia cuenta: se filtra por `id = app.org_id()`, no por `cuenta_id`",
    "parametros": "parámetros globales de la plataforma: solo el personal de LUCG",
    "repartidores": "personal de LUCG, no pertenece a ninguna cuenta aliada (ADR-012): solo interno",
    "tarifas_repartidor": "lo que LUCG paga a sus repartidores, sin cuenta (ADR-012): solo interno",
    "periodos_liquidacion": "el cierre de mes es global de LUCG y no de una cuenta (ADR-016): solo interno",
    "conteos_inventario": "el conteo es de una bodega y cruza cuentas (ADR-028): solo interno",
    "vehiculos": "vehículo de la operación de LUCG, una hoja cruza cuentas (ADR-029): solo interno",
    "vehiculo_conductores": "conductores del vehículo de LUCG; la hoja cruza cuentas (ADR-029): solo interno",
    "hojas_ruta": "la hoja de un repartidor lleva bultos de varias cuentas (ADR-029): solo interno",
    "dispositivos_repartidor": (
        "teléfonos del personal de LUCG; el repartidor no pertenece a una cuenta (ADR-012, ADR-030):"
        " solo interno"
    ),
    "causas_cruce": "catálogo interno de causas del cruce (regla 8, ADR-038): solo el personal de LUCG",
    "servicios": "catálogo de servicios (ADR-040): solo el personal de LUCG hasta la 5.2",
    "tipos_vehiculo": "catálogo global de códigos estables (regla 8): lectura para todos, escritura interna",
    "categorias_licencia": "catálogo global de códigos estables (regla 8): lectura global, escritura interna",
}

#: Tablas cuya política `lectura` abre el SELECT a cualquier contexto de LUCG o de cuenta sin `org_id()`.
LECTURA_GLOBAL_PERMITIDA: frozenset[str] = frozenset(
    {
        "municipios",
        "zonas",
        "causas_novedad",
        "tipos_receptor",
        "conceptos_cargo",
        "roles",
        "vinculaciones",
        "tipos_documento_repartidor",
        "textos_legales",
        "bodegas",
        "tipos_vehiculo",
        "categorias_licencia",
    }
)

#: Tablas donde una política NO interna deja escribir (INSERT/UPDATE/DELETE/ALL) a un contexto de cuenta.
ESCRITURA_EXTERNA_PERMITIDA: dict[str, str] = {
    "usuarios": "el administrador de la cuenta invita y edita a su operador/consulta (D-04, ADR-020)",
    "idempotencia": "toda escritura de la cuenta lleva Idempotency-Key y la guarda con su cuenta (regla 4)",
    "auditoria": "el administrador de la cuenta registra su auditoría; no la lee (ADR-020 5b)",
    "aceptaciones_legales": "cualquier usuario de la cuenta registra su aceptación; inmutable (ADR-022)",
}

#: Tablas con `cuenta_id` que los contextos de cuenta escriben pero no leen.
SOLO_ESCRITURA_EXTERNA: dict[str, str] = {
    "auditoria": "registro interno: los externos escriben su auditoría pero no la leen (ADR-020 5b)",
}

#: Tablas con `cuenta_id` sin NINGUNA política de lectura para la cuenta: hoy solo las ve el personal de LUCG.
#: Si un plan les agrega lectura externa, la prueba obliga a quitarlas de aquí (y entran a la matriz).
SOLO_INTERNAS: dict[str, str] = {
    "cargos": "lo que se paga a los repartidores es interno (ADR-012, ADR-016); el portal no lo expone aún",
    "equivalencias_repartidor": "mapa DA a repartidor de LUCG (ADR-012): la cuenta no lo ve",
    "hallazgos_calidad": "controles de calidad de IMILE: reporte interno (fase 1.3); el portal no lo expone",
    "calculos_calidad": "huellas del recálculo de calidad (fase 1.3): solo interno",
    "conteo_lecturas": "inventario de bodega: interno hasta el portal de 5.2 (ADR-028)",
    "evidencias_entrega": (
        "prueba de entrega con datos del receptor; publicación a la cuenta diferida (HP-06, ADR-031)"
    ),
    "conflictos_sync": (
        "rechazos del teléfono para la bandeja del coordinador; la cuenta no los ve (D-04, ADR-034)"
    ),
    "devoluciones": "los lotes los ve la cuenta desde 5.2 (ADR-035)",
    "lotes_devolucion": "los lotes los ve la cuenta desde 5.2 (ADR-035)",
    "lote_devolucion_bultos": "los lotes los ve la cuenta desde 5.2 (ADR-035)",
    "recibos_devolucion": "los lotes los ve la cuenta desde 5.2 (ADR-035)",
    "recibo_devolucion_bultos": "los lotes los ve la cuenta desde 5.2 (ADR-035)",
    "reportes_diarios": "el portal es de 5.2 (ADR-036)",
    "reporte_diario_eventos": "el portal es de 5.2 (ADR-036)",
    "listas_facturables": "el portal es de 5.2 (ADR-036)",
    "lista_facturable_envios": "el portal es de 5.2 (ADR-036)",
    "pqr": "el portal es de 5.2 (ADR-037)",
    "pqr_movimientos": "el portal es de 5.2 (ADR-037)",
    "cruce_archivos": "documento interno de operación (ADR-038)",
    "cruce_hechos": "documento interno de operación (ADR-038)",
    "cruce_mediciones": "documento interno de operación (ADR-038)",
    "cruce_diferencias": "documento interno de operación (ADR-038)",
    "cruce_causas": "documento interno de operación (ADR-038)",
    "cruce_inicios": "documento interno de operación (ADR-038)",
    "cruce_errores_corregidos": "documento interno de operación (ADR-038)",
    "cruce_logros": "documento interno de operación (ADR-038)",
    "cruce_revisiones": "documento interno de operación (ADR-038)",
    "tarifas_cuenta": "el portal es de 5.2 (ADR-040)",
    "tarifa_revisiones": "el portal es de 5.2 (ADR-040)",
    "tarifa_valores": "el portal es de 5.2 (ADR-040)",
    "precios_envio": "el portal es de 5.2 (ADR-040)",
    "precios_envio_historial": "el portal es de 5.2 (ADR-040)",
    "pesos_envio": "el portal es de 5.2 (ADR-040)",
}

#: Vistas y vistas materializadas permitidas en `app` (ninguna: una vista saltaría la RLS de sus tablas).
VISTAS_PERMITIDAS: frozenset[str] = frozenset()

#: Los únicos `security definer` del esquema `app`; todos con `search_path` fijo.
DEFINERS_CONOCIDOS: frozenset[str] = frozenset(
    {
        "sincronizar_usuario",
        "usuario_sesion",
        "id_auth_por_correo",
        "contratos_sin_huecos",
        "contratos_inmutables",  # WR-03: ve todos los contratos de la cuenta para rechazar uno retroactivo
        # lee auth.users para el respaldo de destinatarios del acta, D-13; guardia es_interno
        "correos_administradores",
    }
)

ROLES_EXTERNOS = ("administrador", "operador", "consulta")
LECTURAS = ("SELECT", "ALL")
ESCRITURAS = ("INSERT", "UPDATE", "DELETE", "ALL")


# --- A. capa estructural ---------------------------------------------------------------------------------

CONSULTA_TABLAS = text(
    "select c.relname, c.relkind::text as relkind, c.relrowsecurity,"
    " exists (select 1 from information_schema.columns k where k.table_schema = 'app'"
    "   and k.table_name = c.relname and k.column_name = 'cuenta_id') as tiene_cuenta"
    " from pg_class c join pg_namespace n on n.oid = c.relnamespace"
    " where n.nspname = 'app' and c.relkind in ('r', 'p', 'v', 'm') order by c.relname"
)
CONSULTA_POLITICAS = text(
    "select tablename, policyname, cmd, coalesce(qual, '') as qual, coalesce(with_check, '') as with_check"
    " from pg_policies where schemaname = 'app' order by tablename, policyname"
)


@dataclass(frozen=True)
class Politica:
    nombre: str
    cmd: str
    qual: str
    with_check: str

    @property
    def interna(self) -> bool:
        return self.nombre.startswith("interno_")

    @property
    def expresion(self) -> str:
        return f"{self.qual} {self.with_check}"


@dataclass
class Tabla:
    nombre: str
    relkind: str
    rls: bool
    tiene_cuenta: bool
    politicas: list[Politica] = field(default_factory=list)

    def externas(self, comandos: tuple[str, ...]) -> list[Politica]:
        return [p for p in self.politicas if not p.interna and p.cmd in comandos]


def leer_catalogo(con: Connection) -> dict[str, Tabla]:
    tablas = {
        f.relname: Tabla(f.relname, f.relkind, f.relrowsecurity, f.tiene_cuenta)
        for f in con.execute(CONSULTA_TABLAS)
    }
    for f in con.execute(CONSULTA_POLITICAS):
        if f.tablename in tablas:
            tablas[f.tablename].politicas.append(Politica(f.policyname, f.cmd, f.qual, f.with_check))
    return tablas


def revisar_rls_y_politicas(cat: dict[str, Tabla]) -> list[str]:
    fallos = []
    for t in cat.values():
        if t.relkind in ("v", "m") and t.nombre not in VISTAS_PERMITIDAS:
            fallos.append(f"{t.nombre}: vista no permitida en app (saltaría la RLS)")
        if not t.rls:
            fallos.append(f"{t.nombre}: sin RLS activa")
        if not t.politicas:
            fallos.append(f"{t.nombre}: sin políticas (nadie la podría leer ni escribir)")
    return fallos


def revisar_tablas_sin_cuenta(cat: dict[str, Tabla]) -> list[str]:
    fallos = []
    for t in cat.values():
        if not t.tiene_cuenta and t.nombre not in EXCEPCIONES_SIN_CUENTA:
            fallos.append(f"{t.nombre}: sin cuenta_id y sin justificación en EXCEPCIONES_SIN_CUENTA")
    for nombre, justificacion in EXCEPCIONES_SIN_CUENTA.items():
        if nombre not in cat:
            fallos.append(f"{nombre}: entrada obsoleta, la tabla ya no existe")
        elif cat[nombre].tiene_cuenta:
            fallos.append(f"{nombre}: entrada obsoleta, la tabla ya tiene cuenta_id")
        if not justificacion.strip():
            fallos.append(f"{nombre}: justificación vacía")
    return fallos


def revisar_politicas_externas(cat: dict[str, Tabla]) -> list[str]:
    """Las políticas no internas filtran por `app.org_id()`; las internas exigen `app.es_interno()`."""
    fallos = []
    for t in cat.values():
        for p in t.politicas:
            if p.interna:
                if "app.es_interno()" not in p.expresion:
                    fallos.append(f"{t.nombre}.{p.nombre}: política interna sin app.es_interno()")
                continue
            catalogo_global = t.nombre in LECTURA_GLOBAL_PERMITIDA and p.cmd == "SELECT"
            if catalogo_global:
                continue
            if "app.org_id()" not in p.expresion:
                fallos.append(f"{t.nombre}.{p.nombre}: política externa sin app.org_id()")
    for nombre in LECTURA_GLOBAL_PERMITIDA:
        if nombre not in cat or not cat[nombre].externas(("SELECT",)):
            fallos.append(f"{nombre}: entrada obsoleta en LECTURA_GLOBAL_PERMITIDA (sin política de lectura)")
        elif cat[nombre].externas(("INSERT", "UPDATE", "DELETE", "ALL")):
            fallos.append(f"{nombre}: catálogo de lectura global con escritura externa")
    return fallos


def revisar_sin_true(cat: dict[str, Tabla]) -> list[str]:
    fallos = []
    for t in cat.values():
        for p in t.politicas:
            for expr in (p.qual, p.with_check):
                if expr.strip().strip("()").strip().lower() == "true":
                    fallos.append(f"{t.nombre}.{p.nombre}: política con condición `true`")
    return fallos


def revisar_escritura_externa(cat: dict[str, Tabla]) -> list[str]:
    fallos = []
    for t in cat.values():
        if t.externas(ESCRITURAS) and t.nombre not in ESCRITURA_EXTERNA_PERMITIDA:
            nombres = ", ".join(p.nombre for p in t.externas(ESCRITURAS))
            fallos.append(f"{t.nombre}: políticas de escritura externa sin justificar ({nombres})")
    for nombre in ESCRITURA_EXTERNA_PERMITIDA:
        if nombre not in cat or not cat[nombre].externas(ESCRITURAS):
            fallos.append(f"{nombre}: entrada obsoleta en ESCRITURA_EXTERNA_PERMITIDA (no deja escribir)")
    return fallos


def tablas_sin_lectura_externa(cat: dict[str, Tabla]) -> set[str]:
    return {t.nombre for t in cat.values() if t.tiene_cuenta and not t.externas(LECTURAS)}


def revisar_listas_de_lectura(cat: dict[str, Tabla]) -> list[str]:
    """SOLO_ESCRITURA_EXTERNA y SOLO_INTERNAS coinciden con el catálogo: sin lectura en silencio."""
    declaradas = set(SOLO_ESCRITURA_EXTERNA) | set(SOLO_INTERNAS)
    reales = tablas_sin_lectura_externa(cat)
    fallos = [
        f"{n}: tiene cuenta_id y ninguna lectura externa, sin justificar" for n in sorted(reales - declaradas)
    ]
    fallos += [
        f"{n}: entrada obsoleta, ya tiene lectura externa o no existe" for n in sorted(declaradas - reales)
    ]
    fallos += [
        f"{n}: SOLO_ESCRITURA_EXTERNA sin escritura externa"
        for n in SOLO_ESCRITURA_EXTERNA
        if n not in ESCRITURA_EXTERNA_PERMITIDA
    ]
    fallos += [
        f"{n}: justificación vacía"
        for n, j in {**SOLO_ESCRITURA_EXTERNA, **SOLO_INTERNAS}.items()
        if not j.strip()
    ]
    return fallos


def revisar_catalogo(cat: dict[str, Tabla]) -> list[str]:
    """Todas las revisiones puras sobre el catálogo (las pruebas las llaman por separado y juntas)."""
    return [
        *revisar_rls_y_politicas(cat),
        *revisar_tablas_sin_cuenta(cat),
        *revisar_politicas_externas(cat),
        *revisar_sin_true(cat),
        *revisar_escritura_externa(cat),
        *revisar_listas_de_lectura(cat),
    ]


def revisar_privilegios(con: Connection) -> list[str]:
    fallos = []
    filas = con.execute(
        text(
            "select r.rolname, c.relname from pg_roles r cross join pg_class c"
            " join pg_namespace n on n.oid = c.relnamespace"
            " where r.rolname in ('anon', 'authenticated') and n.nspname = 'app'"
            " and c.relkind in ('r', 'p', 'v', 'm') and has_table_privilege(r.rolname, c.oid,"
            " 'select,insert,update,delete,truncate,references,trigger')"
        )
    )
    fallos += [f"{f.rolname} tiene privilegios sobre app.{f.relname}" for f in filas]
    for rol in ("anon", "authenticated"):
        if con.execute(text("select has_schema_privilege(:r, 'app', 'usage')"), {"r": rol}).scalar_one():
            fallos.append(f"{rol} tiene usage en el esquema app")
    return fallos


def revisar_lucg_api(con: Connection) -> list[str]:
    fallos = []
    rol = con.execute(text("select rolbypassrls, rolsuper from pg_roles where rolname = 'lucg_api'")).one()
    if rol.rolbypassrls:
        fallos.append("lucg_api tiene BYPASSRLS")
    if rol.rolsuper:
        fallos.append("lucg_api es superusuario")
    duenas = con.execute(
        text(
            "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace"
            " where n.nspname = 'app' and c.relowner = (select oid from pg_roles where rolname = 'lucg_api')"
        )
    ).scalars()
    fallos += [f"lucg_api es dueño de app.{n}" for n in duenas]
    return fallos


def revisar_definers(con: Connection) -> list[str]:
    fallos = []
    filas = con.execute(
        text(
            "select p.proname, coalesce(array_to_string(p.proconfig, ','), '') as config"
            " from pg_proc p join pg_namespace n on n.oid = p.pronamespace"
            " where n.nspname = 'app' and p.prosecdef"
        )
    ).all()
    for f in filas:
        if f.proname not in DEFINERS_CONOCIDOS:
            fallos.append(f"app.{f.proname}: security definer fuera de la lista")
        if "search_path=" not in f.config:
            fallos.append(f"app.{f.proname}: security definer sin search_path fijo")
    conocidos = {f.proname for f in filas}
    fallos += [
        f"app.{n}: entrada obsoleta en DEFINERS_CONOCIDOS" for n in sorted(DEFINERS_CONOCIDOS - conocidos)
    ]
    return fallos


@pytest.fixture
def catalogo(conexion: Connection) -> dict[str, Tabla]:
    return leer_catalogo(conexion)


def test_toda_tabla_tiene_rls_y_politicas(catalogo: dict[str, Tabla]) -> None:
    assert len(catalogo) >= 30  # el catálogo se leyó de verdad
    assert revisar_rls_y_politicas(catalogo) == []


def test_tablas_sin_cuenta_justificadas(catalogo: dict[str, Tabla]) -> None:
    assert revisar_tablas_sin_cuenta(catalogo) == []


def test_excepciones_sin_cuenta_no_incluyen_idempotencia_ni_auditoria() -> None:
    # 0011 les dio cuenta_id: ya no son excepciones.
    assert "idempotencia" not in EXCEPCIONES_SIN_CUENTA
    assert "auditoria" not in EXCEPCIONES_SIN_CUENTA
    assert all(j.strip() for j in EXCEPCIONES_SIN_CUENTA.values())


def test_politicas_externas_usan_org_id(catalogo: dict[str, Tabla]) -> None:
    assert revisar_politicas_externas(catalogo) == []


def test_sin_qual_true_salvo_catalogos(catalogo: dict[str, Tabla]) -> None:
    assert revisar_sin_true(catalogo) == []


def test_escritura_externa_solo_permitida(catalogo: dict[str, Tabla]) -> None:
    assert revisar_escritura_externa(catalogo) == []


def test_listas_de_lectura_externa_al_dia(catalogo: dict[str, Tabla]) -> None:
    assert revisar_listas_de_lectura(catalogo) == []


def test_anon_authenticated_sin_privilegios(conexion: Connection) -> None:
    assert revisar_privilegios(conexion) == []


def test_lucg_api_sin_bypass_ni_dueno(conexion: Connection) -> None:
    assert revisar_lucg_api(conexion) == []


def test_definers_conocidos_con_search_path(conexion: Connection) -> None:
    assert revisar_definers(conexion) == []


def test_la_revision_detecta_una_tabla_sin_rls(conexion: Connection) -> None:
    """Prueba de la prueba: una tabla nueva sin RLS, sin políticas y sin cuenta_id hace fallar la revisión."""
    conexion.execute(text("create table app.tabla_temporal_prueba (id int)"))  # revertida por la fixture
    fallos = revisar_catalogo(leer_catalogo(conexion))
    assert any(f.startswith("tabla_temporal_prueba: sin RLS") for f in fallos)
    assert any(f.startswith("tabla_temporal_prueba: sin políticas") for f in fallos)
    assert any(f.startswith("tabla_temporal_prueba: sin cuenta_id") for f in fallos)


def test_la_revision_detecta_politicas_peligrosas(conexion: Connection) -> None:
    conexion.execute(text("create table app.tabla_temporal_prueba (id int, cuenta_id uuid)"))
    conexion.execute(text("alter table app.tabla_temporal_prueba enable row level security"))
    conexion.execute(text("create policy abierta on app.tabla_temporal_prueba for all using (true)"))
    fallos = revisar_catalogo(leer_catalogo(conexion))
    assert "tabla_temporal_prueba.abierta: política con condición `true`" in fallos
    assert "tabla_temporal_prueba.abierta: política externa sin app.org_id()" in fallos
    assert any(
        f.startswith("tabla_temporal_prueba: políticas de escritura externa sin justificar") for f in fallos
    )


def test_la_revision_detecta_una_vista_y_privilegios(conexion: Connection) -> None:
    conexion.execute(text("create view app.vista_temporal_prueba as select 1 as x"))
    conexion.execute(text("grant select on app.vista_temporal_prueba to anon"))
    assert any(
        f.startswith("vista_temporal_prueba: vista no permitida")
        for f in revisar_catalogo(leer_catalogo(conexion))
    )
    assert "anon tiene privilegios sobre app.vista_temporal_prueba" in revisar_privilegios(conexion)


def test_la_revision_detecta_un_definer_sin_search_path(conexion: Connection) -> None:
    conexion.execute(
        text(
            "create function app.definer_temporal_prueba() returns int language sql security definer"
            " as 'select 1'"
        )
    )
    fallos = revisar_definers(conexion)
    assert "app.definer_temporal_prueba: security definer fuera de la lista" in fallos
    assert "app.definer_temporal_prueba: security definer sin search_path fijo" in fallos


# --- B. matriz de dos cuentas y tres roles externos ------------------------------------------------------


def _tablas_con_cuenta() -> list[str]:
    """Tablas base de `app` con `cuenta_id`, del catálogo (una tabla nueva entra sola a la matriz)."""
    engine = create_engine(os.environ["DATABASE_URL_ADMIN"])
    try:
        with engine.connect() as con:
            return list(
                con.execute(
                    text(
                        "select c.table_name from information_schema.columns c"
                        " join information_schema.tables t on t.table_schema = c.table_schema"
                        "   and t.table_name = c.table_name and t.table_type = 'BASE TABLE'"
                        " where c.table_schema = 'app' and c.column_name = 'cuenta_id' order by c.table_name"
                    )
                ).scalars()
            )
    finally:
        engine.dispose()


TABLAS = _tablas_con_cuenta()
SIN_LECTURA = set(SOLO_ESCRITURA_EXTERNA) | set(SOLO_INTERNAS)
TABLAS_LECTURA = [t for t in TABLAS if t not in SIN_LECTURA]
TABLAS_SIN_ESCRITURA = [t for t in TABLAS if t not in ESCRITURA_EXTERNA_PERMITIDA]


@dataclass(frozen=True)
class Mundo:
    """Dos cuentas sembradas: sus ids, sus usuarios por rol y cuántas filas tiene cada una por tabla."""

    con: Connection
    a: uuid.UUID
    b: uuid.UUID
    usuarios_a: dict[str, uuid.UUID]
    usuarios_b: dict[str, uuid.UUID]
    filas_a: dict[str, int]
    filas_b: dict[str, int]


@pytest.fixture(scope="module")
def mundo(engine_admin: Engine, storage_compartido: dict[str, bytes]) -> Iterator[Mundo]:
    """Siembra A y B como `postgres` en una transacción que se revierte al terminar el módulo."""
    with engine_admin.connect() as con:
        trans = con.begin()
        try:
            con.execute(text("grant lucg_api to postgres"))
            with sesion_en(con) as s:
                a = crear_cuenta_imile(s, "IMILE RLS A")
                b = crear_cuenta_imile(s, "IMILE RLS B")
                usuarios_a = sembrar_cuenta_completa(s, a)
                usuarios_b = sembrar_cuenta_completa(s, b)

            def contar(cuenta: uuid.UUID) -> dict[str, int]:
                return {
                    t: con.execute(
                        text(f"select count(*) from app.{t} where cuenta_id = :c"), {"c": cuenta}
                    ).scalar_one()
                    for t in TABLAS
                }

            yield Mundo(con, a, b, usuarios_a, usuarios_b, contar(a), contar(b))
        finally:
            trans.rollback()


@contextmanager
def como(m: Mundo, rol: str, *, cuenta: uuid.UUID | None = None) -> Iterator[Connection]:
    """Dentro de un savepoint: rol `lucg_api` con el contexto de un usuario externo de A (o de `cuenta`)."""
    cuenta = cuenta or m.a
    usuarios = m.usuarios_a if cuenta == m.a else m.usuarios_b
    savepoint = m.con.begin_nested()
    try:
        m.con.execute(text("set local role lucg_api"))
        m.con.execute(
            text("select app.set_contexto('cuenta', :o, cast(:r as text[]), :u)"),
            {"o": cuenta, "r": "{" + rol + "}", "u": usuarios[rol]},
        )
        yield m.con
    finally:
        savepoint.rollback()
        m.con.execute(text("reset role"))


def _afectadas(con: Connection, sql: str, params: dict[str, Any]) -> int:
    """Filas que toca una escritura; un `permission denied` también cuenta como 0 (no tocó nada)."""
    savepoint = con.begin_nested()
    try:
        return int(con.execute(text(sql), params).rowcount)
    except ProgrammingError as e:
        assert "permission denied" in str(e)
        return 0
    finally:
        savepoint.rollback()


def test_la_matriz_cubre_todas_las_tablas_del_catalogo(mundo: Mundo) -> None:
    assert len(TABLAS) >= 15
    assert set(mundo.filas_a) == set(TABLAS) == set(mundo.filas_b)


@pytest.mark.parametrize("tabla", TABLAS)
def test_semilla_en_las_dos_cuentas(mundo: Mundo, tabla: str) -> None:
    assert mundo.filas_a[tabla] > 0, f"tabla sin semilla: {tabla} (cuenta A)"
    assert mundo.filas_b[tabla] > 0, f"tabla sin semilla: {tabla} (cuenta B)"


@pytest.mark.parametrize("tabla", TABLAS)
@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_cuenta_no_ve_filas_ajenas(mundo: Mundo, rol: str, tabla: str) -> None:
    with como(mundo, rol) as con:
        ajenas = con.execute(
            text(f"select count(*) from app.{tabla} where cuenta_id = :b"), {"b": mundo.b}
        ).scalar_one()
        total = con.execute(
            text(f"select count(*) from app.{tabla} where cuenta_id <> :a"), {"a": mundo.a}
        ).scalar_one()
    assert ajenas == 0
    assert total == 0


@pytest.mark.parametrize("tabla", TABLAS)
@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_cuenta_ve_lo_suyo_si_la_tabla_se_lee(mundo: Mundo, rol: str, tabla: str) -> None:
    with como(mundo, rol) as con:
        propias = con.execute(
            text(f"select count(*) from app.{tabla} where cuenta_id = :a"), {"a": mundo.a}
        ).scalar_one()
    if tabla in SIN_LECTURA:
        # auditoria (solo escritura) y las internas: la semilla existe (comprobada como postgres) y no se ve.
        assert mundo.filas_a[tabla] > 0, f"tabla sin semilla: {tabla}"
        assert propias == 0
    else:
        assert mundo.filas_a[tabla] > 0, f"tabla sin semilla: {tabla}"
        assert propias > 0


@pytest.mark.parametrize("tabla", TABLAS)
@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_update_y_delete_de_filas_de_b_afectan_cero(mundo: Mundo, rol: str, tabla: str) -> None:
    with como(mundo, rol) as con:
        assert (
            _afectadas(
                con, f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :b", {"b": mundo.b}
            )
            == 0
        )
        assert _afectadas(con, f"delete from app.{tabla} where cuenta_id = :b", {"b": mundo.b}) == 0


@pytest.mark.parametrize("tabla", TABLAS_SIN_ESCRITURA)
@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_tablas_sin_politica_de_escritura_no_se_tocan_ni_las_propias(
    mundo: Mundo, rol: str, tabla: str
) -> None:
    with como(mundo, rol) as con:
        assert (
            _afectadas(
                con, f"update app.{tabla} set cuenta_id = cuenta_id where cuenta_id = :a", {"a": mundo.a}
            )
            == 0
        )
        assert _afectadas(con, f"delete from app.{tabla} where cuenta_id = :a", {"a": mundo.a}) == 0


@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_una_pqr_sin_cuenta_solo_la_ve_lucg(mundo: Mundo, rol: str) -> None:
    """La fila con `cuenta_id` nulo (ADR-037) no entra en la matriz, que filtra por cuenta."""
    savepoint = mundo.con.begin_nested()
    try:
        pqr = mundo.con.execute(
            text(
                "insert into app.pqr (clase, descripcion, nombre, relacion, correo, canal, recibida_en,"
                " inicio_plazo, plazo_habiles, vence_en, registrado_por) values ('CONSULTA_DATOS',"
                " 'Consulta de prueba', 'Persona de prueba', 'OTRA', 'persona@example.com', 'CORREO',"
                " current_date, current_date + 1, 10, current_date + 14, :u) returning id"
            ),
            {"u": mundo.usuarios_a["administrador"]},
        ).scalar_one()
        contar = text("select count(*) from app.pqr where id = :p")
        for cuenta in (mundo.a, mundo.b):
            with como(mundo, rol, cuenta=cuenta) as con:
                assert con.execute(contar, {"p": pqr}).scalar_one() == 0
        mundo.con.execute(text("set local role lucg_api"))
        mundo.con.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
        assert mundo.con.execute(contar, {"p": pqr}).scalar_one() == 1
    finally:
        savepoint.rollback()
        mundo.con.execute(text("reset role"))


@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_la_tarifa_general_solo_la_ve_lucg(mundo: Mundo, rol: str) -> None:
    """La tarifa con `cuenta_id` nulo (ADR-040) no entra en la matriz, que filtra por cuenta."""
    savepoint = mundo.con.begin_nested()
    try:
        with sesion_en(mundo.con) as s:
            apartar_tarifa_general(s)
            hoy = s.execute(text("select (now() at time zone 'America/Bogota')::date")).scalar_one()
            tarifa = crear_tarifa_cuenta(s, None, hoy, {"base": 9000})
            s.commit()  # libera el savepoint de la sesión; el de la prueba lo revierte
        contar = [
            text("select count(*) from app.tarifas_cuenta where id = :t"),
            text("select count(*) from app.tarifa_revisiones where tarifa_id = :t"),
            text(
                "select count(*) from app.tarifa_valores v join app.tarifa_revisiones r"
                " on r.id = v.revision_id where r.tarifa_id = :t"
            ),
        ]
        for cuenta in (mundo.a, mundo.b):
            with como(mundo, rol, cuenta=cuenta) as con:
                assert [con.execute(q, {"t": tarifa}).scalar_one() for q in contar] == [0, 0, 0]
        mundo.con.execute(text("set local role lucg_api"))
        mundo.con.execute(text("select app.set_contexto('lucg', null, '{coordinador}')"))
        assert [mundo.con.execute(q, {"t": tarifa}).scalar_one() for q in contar] == [1, 1, 1]
    finally:
        savepoint.rollback()
        mundo.con.execute(text("reset role"))


# Inserts cruzados en las tablas donde un contexto de cuenta sí puede escribir -------------------------------

INSERTS: dict[str, str] = {
    "usuarios": (
        "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
        " values (gen_random_uuid(), 'cuenta', :c, 'Usuario RLS', '{consulta}', 'ACTIVO')"
    ),
    "idempotencia": (
        "insert into app.idempotencia (clave, hash_cuerpo, respuesta, expira_en, cuenta_id)"
        " values ('rls-' || gen_random_uuid(), 'h', '{}', now() + interval '1 day', :c)"
    ),
    "auditoria": (
        "insert into app.auditoria (accion, objeto, cuenta_id) values ('PRUEBA_RLS', 'cuenta', :c)"
    ),
    "aceptaciones_legales": (
        "insert into app.aceptaciones_legales (cuenta_id, usuario_id, texto_codigo, version, hash_texto)"
        " values (:c, app.usuario_id(), 'TEXTO_RLS', 'v0', repeat('0', 64))"
    ),
}


def test_los_inserts_cubren_las_escrituras_permitidas() -> None:
    assert set(INSERTS) == set(ESCRITURA_EXTERNA_PERMITIDA)


@pytest.mark.parametrize("tabla", sorted(INSERTS))
@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_insert_con_cuenta_ajena_falla_por_rls(mundo: Mundo, rol: str, tabla: str) -> None:
    with como(mundo, rol) as con, pytest.raises(ProgrammingError, match="row-level security"):
        con.execute(text(INSERTS[tabla]), {"c": mundo.b})


@pytest.mark.parametrize("tabla", ["idempotencia"])
@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_insert_propio_en_idempotencia_funciona_para_todo_rol(mundo: Mundo, rol: str, tabla: str) -> None:
    with como(mundo, rol) as con:
        assert con.execute(text(INSERTS[tabla]), {"c": mundo.a}).rowcount == 1


@pytest.mark.parametrize("tabla", ["auditoria", "usuarios"])
@pytest.mark.parametrize("rol", ["operador", "consulta"])
def test_operador_y_consulta_no_insertan_auditoria_ni_usuarios(mundo: Mundo, rol: str, tabla: str) -> None:
    with como(mundo, rol) as con, pytest.raises(ProgrammingError, match="row-level security"):
        con.execute(text(INSERTS[tabla]), {"c": mundo.a})


def test_administrador_audita_su_cuenta_pero_no_la_lee(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con:
        assert con.execute(text(INSERTS["auditoria"]), {"c": mundo.a}).rowcount == 1
        visibles = con.execute(text("select count(*) from app.auditoria")).scalar_one()
    assert visibles == 0  # ni lo que acaba de escribir: SOLO_ESCRITURA_EXTERNA


def test_administrador_crea_operador_y_consulta_de_su_cuenta(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con:
        assert con.execute(text(INSERTS["usuarios"]), {"c": mundo.a}).rowcount == 1


@pytest.mark.parametrize("roles", ["{administrador}", "{administrador,consulta}", "{coordinador}", "{}"])
def test_administrador_no_crea_roles_fuera_de_operador_y_consulta(mundo: Mundo, roles: str) -> None:
    sql = INSERTS["usuarios"].replace("'{consulta}'", f"'{roles}'")
    with como(mundo, "administrador") as con, pytest.raises((ProgrammingError, DBAPIError)):
        con.execute(text(sql), {"c": mundo.a})


@pytest.mark.parametrize("rol", ["operador", "consulta"])
def test_operador_y_consulta_no_actualizan_usuarios(mundo: Mundo, rol: str) -> None:
    with como(mundo, rol) as con:
        n = _afectadas(
            con, "update app.usuarios set nombre = 'Cambiado' where cuenta_id = :a", {"a": mundo.a}
        )
    assert n == 0


def test_administrador_actualiza_solo_operador_y_consulta_de_su_cuenta(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con:
        n = _afectadas(
            con,
            "update app.usuarios set nombre = 'Cambiado' where cuenta_id = :a"
            " and roles <@ array['operador', 'consulta']",
            {"a": mundo.a},
        )
        assert n == 2
        # El administrador (él mismo incluido) queda fuera: USING exige roles operador/consulta.
        assert (
            _afectadas(
                con,
                "update app.usuarios set nombre = 'Cambiado' where id = :u",
                {"u": mundo.usuarios_a["administrador"]},
            )
            == 0
        )
        assert (
            _afectadas(
                con, "update app.usuarios set nombre = 'Cambiado' where cuenta_id = :b", {"b": mundo.b}
            )
            == 0
        )


def test_administrador_no_asciende_a_un_operador(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con, pytest.raises(ProgrammingError, match="row-level security"):
        con.execute(
            text("update app.usuarios set roles = '{administrador}' where id = :u"),
            {"u": mundo.usuarios_a["operador"]},
        )


def test_administrador_no_pasa_un_operador_a_otra_cuenta(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con, pytest.raises(ProgrammingError, match="row-level security"):
        con.execute(
            text("update app.usuarios set cuenta_id = :b where id = :u"),
            {"b": mundo.b, "u": mundo.usuarios_a["operador"]},
        )


def test_operador_y_consulta_solo_se_ven_a_si_mismos_en_usuarios(mundo: Mundo) -> None:
    for rol in ("operador", "consulta"):
        with como(mundo, rol) as con:
            ids = set(con.execute(text("select id from app.usuarios")).scalars())
        assert ids == {mundo.usuarios_a[rol]}
    with como(mundo, "administrador") as con:
        ids = set(con.execute(text("select id from app.usuarios")).scalars())
    assert ids == set(mundo.usuarios_a.values())


@pytest.mark.parametrize("rol", ROLES_EXTERNOS)
def test_cuenta_no_lee_la_cuenta_ajena(mundo: Mundo, rol: str) -> None:
    with como(mundo, rol) as con:
        ids = set(con.execute(text("select id from app.cuentas")).scalars())
    assert ids == {mundo.a}


# Roles internos: la separación es de la API, no de la RLS --------------------------------------------------


@pytest.mark.parametrize("tabla", TABLAS)
@pytest.mark.parametrize("rol", ["bodega", "repartidor"])
def test_contexto_interno_ve_las_dos_cuentas_la_separacion_es_de_la_api(
    mundo: Mundo, rol: str, tabla: str
) -> None:
    savepoint = mundo.con.begin_nested()
    try:
        mundo.con.execute(text("set local role lucg_api"))
        mundo.con.execute(
            text("select app.set_contexto('lucg', null, cast(:r as text[]))"), {"r": "{" + rol + "}"}
        )
        visibles = mundo.con.execute(
            text(f"select count(*) from app.{tabla} where cuenta_id in (:a, :b)"),
            {"a": mundo.a, "b": mundo.b},
        ).scalar_one()
    finally:
        savepoint.rollback()
        mundo.con.execute(text("reset role"))
    assert visibles == mundo.filas_a[tabla] + mundo.filas_b[tabla]


def test_sin_contexto_no_se_ve_nada(mundo: Mundo) -> None:
    savepoint = mundo.con.begin_nested()
    try:
        mundo.con.execute(text("set local role lucg_api"))
        mundo.con.execute(text("select app.set_contexto('', null, '{}')"))
        visibles = {t: mundo.con.execute(text(f"select count(*) from app.{t}")).scalar_one() for t in TABLAS}
    finally:
        savepoint.rollback()
        mundo.con.execute(text("reset role"))
    assert visibles == dict.fromkeys(TABLAS, 0)


# El administrador de una cuenta externa como segunda barrera (fase 2.1, plan 10; D-14, D-19, D-20) ----------
# La API ya le niega otra cuenta y los roles de más (403/422); estas pruebas dejan la RLS sola, sin servicio.

_INSERT_USUARIO = (
    "insert into app.usuarios (id, org_tipo, cuenta_id, nombre, roles, estado)"
    " values (gen_random_uuid(), :tipo, :c, 'Usuario RLS', cast(:roles as text[]), 'ACTIVO')"
)
_INSERT_IDEMPOTENCIA = (
    "insert into app.idempotencia (clave, hash_cuerpo, respuesta, expira_en)"
    " values (:k, 'h', '{}', now() + interval '1 day')"
)
_CONTAR_IDEMPOTENCIA = "select count(*) from app.idempotencia where clave = :k"
_AUDITAR_SIN_CUENTA = "insert into app.auditoria (accion, objeto) values ('PRUEBA_RLS_A', 'usuario')"


def _insertar_usuario(con: Connection, *, tipo: str = "cuenta", cuenta: uuid.UUID, roles: str) -> int:
    return int(con.execute(text(_INSERT_USUARIO), {"tipo": tipo, "c": cuenta, "roles": roles}).rowcount)


def _como_cuenta(con: Connection, cuenta: uuid.UUID, rol: str, usuario: uuid.UUID) -> None:
    con.execute(
        text("select app.set_contexto('cuenta', :o, cast(:r as text[]), :u)"),
        {"o": cuenta, "r": "{" + rol + "}", "u": usuario},
    )


@pytest.mark.parametrize("roles", ["{operador}", "{consulta}", "{operador,consulta}"])
def test_admin_externo_inserta_operador_y_consulta_de_su_cuenta(mundo: Mundo, roles: str) -> None:
    with como(mundo, "administrador") as con:
        assert _insertar_usuario(con, cuenta=mundo.a, roles=roles) == 1


@pytest.mark.parametrize("roles", ["{operador}", "{consulta}", "{administrador}"])
def test_admin_externo_no_inserta_usuarios_de_otra_cuenta(mundo: Mundo, roles: str) -> None:
    with como(mundo, "administrador") as con, pytest.raises(ProgrammingError, match="row-level security"):
        _insertar_usuario(con, cuenta=mundo.b, roles=roles)


@pytest.mark.parametrize(
    ("tipo", "roles"),
    [
        ("cuenta", "{administrador}"),
        ("cuenta", "{operador,administrador}"),
        ("cuenta", "{coordinador}"),
        ("cuenta", "{superadministrador}"),
        ("cuenta", "{}"),
        ("lucg", "{operador}"),
        ("lucg", "{superadministrador}"),
        ("lucg", "{bodega}"),
    ],
)
def test_admin_externo_no_inserta_roles_internos_ni_administrador(
    mundo: Mundo, tipo: str, roles: str
) -> None:
    with como(mundo, "administrador") as con, pytest.raises((ProgrammingError, DBAPIError)):
        _insertar_usuario(con, tipo=tipo, cuenta=mundo.a, roles=roles)


def test_admin_externo_no_actualiza_usuarios_de_b_ni_de_lucg(mundo: Mundo) -> None:
    ajeno = {"u": mundo.usuarios_b["operador"]}
    with como(mundo, "administrador") as con:
        assert _afectadas(con, "update app.usuarios set nombre = 'X' where id = :u", ajeno) == 0
        assert (
            _afectadas(
                con, "update app.usuarios set estado = 'INACTIVO' where cuenta_id = :b", {"b": mundo.b}
            )
            == 0
        )
        assert _afectadas(con, "update app.usuarios set nombre = 'X' where org_tipo = 'lucg'", {}) == 0


@pytest.mark.parametrize(
    "cambio",
    [
        "roles = '{administrador}'",
        "roles = '{coordinador}'",
        "roles = '{operador,administrador}'",
        "org_tipo = 'lucg'",
    ],
)
def test_admin_externo_no_sube_privilegios_de_un_operador_de_su_cuenta(mundo: Mundo, cambio: str) -> None:
    with como(mundo, "administrador") as con, pytest.raises((ProgrammingError, DBAPIError)):
        con.execute(
            text(f"update app.usuarios set {cambio} where id = :u"), {"u": mundo.usuarios_a["operador"]}
        )


def test_admin_externo_desactiva_a_su_operador_pero_no_al_de_b(mundo: Mundo) -> None:
    baja = "update app.usuarios set estado = 'INACTIVO' where id = :u"
    with como(mundo, "administrador") as con:
        assert _afectadas(con, baja, {"u": mundo.usuarios_a["operador"]}) == 1
        assert _afectadas(con, baja, {"u": mundo.usuarios_b["operador"]}) == 0


def test_admin_externo_audita_con_su_cuenta_y_consulta_no(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con:
        assert con.execute(text(_AUDITAR_SIN_CUENTA)).rowcount == 1  # cuenta_id sale de app.org_id()
        with pytest.raises(ProgrammingError, match="row-level security"):
            con.execute(text(INSERTS["auditoria"]), {"c": mundo.b})
    for rol in ("consulta", "operador"):
        with como(mundo, rol) as con, pytest.raises(ProgrammingError, match="row-level security"):
            con.execute(text(_AUDITAR_SIN_CUENTA))


def test_admin_externo_auditoria_e_idempotencia_de_a_no_son_visibles_para_b(mundo: Mundo) -> None:
    clave = f"usuarios:{mundo.a}:rls-{uuid.uuid4()}"
    with como(mundo, "administrador") as con:
        con.execute(text(_INSERT_IDEMPOTENCIA), {"k": clave})
        con.execute(text(_AUDITAR_SIN_CUENTA))
        assert con.execute(text(_CONTAR_IDEMPOTENCIA), {"k": clave}).scalar_one() == 1
        _como_cuenta(con, mundo.b, "administrador", mundo.usuarios_b["administrador"])
        assert con.execute(text(_CONTAR_IDEMPOTENCIA), {"k": clave}).scalar_one() == 0
        auditoria = con.execute(text("select count(*) from app.auditoria where accion = 'PRUEBA_RLS_A'"))
        assert auditoria.scalar_one() == 0


def test_admin_externo_misma_clave_con_ambito_de_cada_cuenta_no_choca(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con:
        assert con.execute(text(_INSERT_IDEMPOTENCIA), {"k": f"usuarios:{mundo.a}:misma"}).rowcount == 1
        _como_cuenta(con, mundo.b, "administrador", mundo.usuarios_b["administrador"])
        assert con.execute(text(_INSERT_IDEMPOTENCIA), {"k": f"usuarios:{mundo.b}:misma"}).rowcount == 1


def test_admin_externo_no_escribe_idempotencia_de_otra_cuenta(mundo: Mundo) -> None:
    with como(mundo, "administrador") as con, pytest.raises(ProgrammingError, match="row-level security"):
        con.execute(text(INSERTS["idempotencia"]), {"c": mundo.b})


def test_admin_externo_usuario_sesion_es_definer_solo_para_la_api(mundo: Mundo) -> None:
    """`usuario_sesion` devuelve la fila de cualquier usuario (es definer): solo la API la llama, antes de
    fijar contexto, con el `sub` ya verificado del token; no está expuesta a anon ni authenticated."""
    with como(mundo, "administrador") as con:
        fila = con.execute(
            text("select * from app.usuario_sesion(:u)"), {"u": mundo.usuarios_b["operador"]}
        ).one_or_none()
    assert fila is not None
    for rol in ("anon", "authenticated"):
        consulta = text("select has_function_privilege(:r, 'app.usuario_sesion(uuid)', 'execute')")
        assert mundo.con.execute(consulta, {"r": rol}).scalar_one() is False
