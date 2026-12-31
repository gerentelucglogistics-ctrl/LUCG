#!/usr/bin/env python3
"""Verificador estático de coherencia del dominio (fase 0.2, plan 07; D-01a, D-03, D-07, D-09, D-10, D-11, D-15, D-18, D-19, D-22).

Solo biblioteca estándar, Python 3.9+, sin git (CI no trae la historia). Comprueba que:
(1) los 21 estados del enum, de la skill lucg-dominio y de estados.md son idénticos, con nombre, hito H1..H6, grupo,
    custodia y terminal válidos (terminal solo en los 5 terminales), con los nombres del informe (D-10) y sin EN_CLASIFICACION;
(2) la matriz de transiciones usa solo estados, eventos, actores y custodias válidos; los terminales salen solo por
    CORRECCION; hay sección CONECTOR con IMILE_LLEGADA e IMILE_ENTREGA; SINIESTRO sale de cualquier no terminal; cada no
    terminal tiene salida explícita y cada estado tiene entrada; los 32 eventos aparecen en la matriz o en la tabla de eventos;
(3) los códigos de catalogos.md son los de la migración 0005_catalogos más los que agregan las migraciones posteriores
    (por ejemplo NO_UBICADO en 0020, tipos_vehiculo y categorias_licencia en 0021, motivos_devolucion en 0029 y servicios en 0034), con
    categoría y origen válidos en las causas,
    toda causa de la migración con categoría, y los alias Apagado y de la CRC en la migración y en el documento;
(4) docs/dominio/ no tiene montos, celulares ni correos, y no hay PDF bajo docs/, salvo las tres guías de docs/guias/;
(5) toda marca «por confirmar» nombra un área válida y riesgos-abiertos.md tiene la cabecera y estados válidos;
(6) los 5 archivos de entrevistas existen, con una propuesta por defecto por pregunta;
(7) la especificación de 1.1 y las reglas IMILE coinciden con el contrato del seed (que trae también las claves PQR);
(8) la skill remite a docs/dominio/transiciones.md y no usa «paquete»;
(9) el acta menciona 0.3 y, si existe, la línea «Acta firmada» de verificacion.md trae 64 hex (obligatoria con --cierre).
Con DOMINIO_RAIZ se prueba sobre una copia (solo para pruebas). Salida: `dominio: OK (...)` o `dominio: N fallos` + detalle.
"""
import glob
import os
import re
import sys

RAIZ = os.environ.get("DOMINIO_RAIZ") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DOM = os.path.join(RAIZ, "docs", "dominio")
AREAS = ("gerencia", "bodega", "coordinación", "liquidación")
TERMINALES = ["ENTREGADO", "DEVUELTO_REMITENTE", "ENTREGADO_TRANSPORTADOR_TERCERO", "SINIESTRADO", "ANULADO"]
ORIGENES = {"DESTINATARIO", "REMITENTE", "EXTERNO", "LUCG", "OTRO"}
HITOS = {"H1", "H2", "H3", "H4", "H5", "H6"}
NOMBRES_INFORME = {
    "GUIA_CREADA": "Guía creada", "PENDIENTE_RECOGIDA": "Pendiente de recogida", "RECIBIDO_BODEGA": "Recibido en bodega",
    "DISPONIBLE_ASIGNACION": "Disponible para asignación", "ASIGNADO": "Asignado al repartidor",
    "EN_PODER_REPARTIDOR": "Recibido por repartidor", "EN_RUTA": "En ruta de entrega", "ENTREGADO": "Entregado",
    "CON_NOVEDAD": "Novedad reportada", "REPROGRAMADO": "Pendiente de reintento", "DEVUELTO_BODEGA": "Devuelto a bodega",
    "EN_DEVOLUCION": "En proceso de devolución al remitente", "DEVUELTO_REMITENTE": "Devuelto al remitente",
}
CLAVES_REGLAS = ["intentos_max", "intentos_ventana_dias", "plazo_dias", "plazo_habiles", "plazo_corte", "multa",
                 "riesgo_perdido_dias", "semaforo_amarillo_horas"]
CAB_ESTADOS = ["código", "nombre", "descripción", "hito", "grupo del panel", "custodia típica", "terminal"]
CAB_MATRIZ = ["desde", "evento", "actor", "hacia", "custodia", "hito", "condición"]
CAB_EVENTOS = ["evento", "actor", "efecto", "hito"]
CAB_CASOS = ["caso", "evento", "estado actual", "efecto", "marca", "hito"]
CAB_RIESGOS = ["punto", "valor por defecto", "dónde vive", "a quién", "estado"]
CAB_CAUSAS = ["código", "nombre", "categoría", "origen", "alias"]
ENTREVISTAS = {"guia.md": None, "gerencia-contrato-imile.md": "G", "bodega.md": "B", "coordinacion-rutas.md": "C",
               "liquidacion.md": "L"}
CATALOGOS = ["municipios", "zonas", "causas_novedad", "tipos_receptor", "conceptos_cargo", "motivos_bloqueo",
             "tipos_vehiculo", "categorias_licencia",
             "motivos_devolucion", "servicios"]
# Motivos de devolución de la CRC como alias de causas_novedad (docs/legal/impacto-por-fase.md, HP-07)
ALIAS_CRC = ["Desconocido", "Rehusado", "No reside", "No reclamado", "Dirección errada", "Otros"]
CLAVES_PQR = ["pqr_plazo_habiles", "pqr_recurso_plazo_habiles"]
MIG_CATALOGOS = "0005_catalogos"

fallos = []


def leer(*partes):
    ruta = os.path.join(RAIZ, *partes)
    try:
        with open(ruta, encoding="utf-8") as f:
            return f.read()
    except OSError:
        fallos.append("falta el archivo %s" % "/".join(partes))
        return ""


def celdas(linea):
    return [c.strip() for c in linea.strip().strip("|").split("|")]


def tablas(texto):
    """Devuelve [(encabezado `## ` vigente, cabecera, [(n.º de línea, celdas)])] para cada tabla de pipes."""
    res = []
    seccion = ""
    lineas = texto.split("\n")
    i = 0
    while i < len(lineas):
        linea = lineas[i]
        if linea.startswith("## "):
            seccion = linea[3:].strip()
        if linea.startswith("|") and i + 1 < len(lineas) and re.match(r"^\|[\s:|-]+\|?\s*$", lineas[i + 1]):
            cab = celdas(linea)
            filas = []
            i += 2
            while i < len(lineas) and lineas[i].startswith("|"):
                filas.append((i + 1, celdas(lineas[i])))
                i += 1
            res.append((seccion, cab, filas))
            continue
        i += 1
    return res


def completa(t, archivo):
    """Omite y registra como fallo las filas con menos celdas que la cabecera."""
    seccion, cab, filas = t
    for n, c in filas:
        if len(c) < len(cab):
            fallos.append("%s:%d: la fila tiene %d celdas y la cabecera %d" % (archivo, n, len(c), len(cab)))
    return seccion, cab, [(n, c) for n, c in filas if len(c) >= len(cab)]


def tabla(texto, cabecera, archivo):
    return [completa(t, archivo) for t in tablas(texto) if t[1] == cabecera]


def enum(sql, nombre):
    m = re.search(r"create type app\.%s as enum \((.*?)\);" % nombre, sql, re.DOTALL)
    if not m:
        fallos.append("enum app.%s no encontrado en la migración base" % nombre)
        return []
    return re.findall(r"'([A-Z_0-9]+)'", m.group(1))


def archivos_md():
    res = []
    for base, _, nombres in os.walk(DOM):
        for n in sorted(nombres):
            if n.endswith(".md"):
                res.append(os.path.join(base, n))
    readme = os.path.join(RAIZ, "apps", "api", "tests", "fixtures", "imile", "README.md")
    if os.path.exists(readme):
        res.append(readme)
    return res


def rel(ruta):
    return os.path.relpath(ruta, RAIZ)


def leer_abs(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def comprobar_estados(estados, custodias, skill, texto_estados):
    m = re.search(r"## Estados operativos del envío[^\n]*\n(.*?)\n\s*\n", skill, re.DOTALL)
    lista_skill = []
    if m:
        lista_skill = [e.strip() for e in m.group(1).replace("\n", " ").rstrip(". ").split(",") if e.strip()]
    else:
        fallos.append("skill: falta la sección «Estados operativos del envío»")
    if lista_skill != estados:
        fallos.append("estados: la lista de la skill difiere del enum estado_operativo")
    filas = []
    for _, _, fs in tabla(texto_estados, CAB_ESTADOS, "estados.md"):
        filas.extend(fs)
    codigos = [c[0] for _, c in filas]
    if codigos != estados:
        fallos.append("estados: estados.md difiere del enum (faltan %s; sobran %s)" % (
            sorted(set(estados) - set(codigos)), sorted(set(codigos) - set(estados))))
    for n, c in filas:
        cod = c[0]
        if not c[1]:
            fallos.append("estados.md:%d: %s sin nombre" % (n, cod))
        if c[3] not in HITOS:
            fallos.append("estados.md:%d: %s con hito inválido «%s»" % (n, cod, c[3]))
        if not c[4]:
            fallos.append("estados.md:%d: %s sin grupo del panel" % (n, cod))
        if c[5] not in custodias:
            fallos.append("estados.md:%d: %s con custodia inválida «%s»" % (n, cod, c[5]))
        esperado = "sí" if cod in TERMINALES else "no"
        if c[6] != esperado:
            fallos.append("estados.md:%d: %s debe tener terminal «%s»" % (n, cod, esperado))
        if cod in NOMBRES_INFORME and NOMBRES_INFORME[cod] not in c[1]:
            fallos.append("estados.md:%d: %s debe llevar el nombre del informe «%s» (D-10)" % (n, cod, NOMBRES_INFORME[cod]))
    return len(codigos)


def comprobar_matriz(estados, eventos, actores, custodias, texto):
    no_terminales = [e for e in estados if e not in TERMINALES]
    desde_ok = set(estados) | {"(nuevo)", "* no terminal", "*"}
    filas = []  # (n, desde, evento, actor, hacia, custodia, hito, seccion)
    for seccion, _, fs in tabla(texto, CAB_MATRIZ, "transiciones.md"):
        for n, c in fs:
            filas.append((n, c[0], c[1], c[2], c[3], c[4], c[5], seccion))
    for n, desde, ev, actor, hacia, cust, hito, seccion in filas:
        pos = "transiciones.md:%d" % n
        if desde not in desde_ok:
            fallos.append("%s: desde inválido «%s»" % (pos, desde))
        if hacia not in estados and hacia != "(corregido)":
            fallos.append("%s: hacia inválido «%s»" % (pos, hacia))
        if cust not in custodias and cust != "(igual)":
            fallos.append("%s: custodia inválida «%s»" % (pos, cust))
        if actor not in actores:
            fallos.append("%s: actor inválido «%s»" % (pos, actor))
        if hito not in HITOS:
            fallos.append("%s: hito inválido «%s»" % (pos, hito))
        if ev not in eventos:
            fallos.append("%s: evento «%s» no está en app.tipo_evento" % (pos, ev))
        if hacia == "(corregido)" and ev != "CORRECCION":
            fallos.append("%s: (corregido) solo con CORRECCION" % pos)
        if desde == "*" and ev != "CORRECCION":
            fallos.append("%s: el comodín * solo con CORRECCION" % pos)
        if desde in TERMINALES and ev != "CORRECCION":
            fallos.append("%s: el terminal %s sale por %s; solo por CORRECCION (R14)" % (pos, desde, ev))
        if actor == "CONECTOR" and not seccion.startswith("Transiciones por actor CONECTOR"):
            fallos.append("%s: fila CONECTOR fuera de la sección CONECTOR" % pos)
    claves = set((f[1], f[2], f[3], f[4]) for f in filas)
    requeridas = [
        (("(nuevo)", "IMILE_LLEGADA", "CONECTOR", "RECIBIDO_BODEGA"), "(nuevo) · IMILE_LLEGADA · CONECTOR · RECIBIDO_BODEGA"),
        (("* no terminal", "IMILE_ENTREGA", "CONECTOR", "ENTREGADO"), "* no terminal · IMILE_ENTREGA · CONECTOR · ENTREGADO"),
        (("* no terminal", "SINIESTRO", "USUARIO", "SINIESTRADO"), "* no terminal · SINIESTRO · USUARIO · SINIESTRADO"),
    ]
    for clave, texto_fila in requeridas:
        if clave not in claves:
            fallos.append("transiciones.md: falta la fila «%s»" % texto_fila)
    if not any(f[1] == "*" and f[2] == "CORRECCION" for f in filas):
        fallos.append("transiciones.md: falta la fila «* · CORRECCION»")
    conector = [f for f in filas if f[7].startswith("Transiciones por actor CONECTOR")]
    if not conector:
        fallos.append("transiciones.md: falta la sección «Transiciones por actor CONECTOR» con filas")
    for e in no_terminales:
        if not any(f[1] == e for f in filas):
            fallos.append("transiciones.md: el no terminal %s no tiene salida explícita" % e)
    for e in estados:
        if not any(f[4] == e for f in filas):
            fallos.append("transiciones.md: el estado %s no tiene entrada" % e)
    citados = set(f[2] for f in filas)
    for _, _, fs in tabla(texto, CAB_EVENTOS, "transiciones.md"):
        for n, c in fs:
            citados.add(c[0])
            if c[0] not in eventos:
                fallos.append("transiciones.md:%d: evento «%s» no está en app.tipo_evento" % (n, c[0]))
    casos = tabla(texto, CAB_CASOS, "transiciones.md")
    n_casos = sum(len(t[2]) for t in casos)
    if n_casos < 4:
        fallos.append("transiciones.md: la tabla de casos de borde tiene %d filas (mínimo 4)" % n_casos)
    for _, _, fs in casos:
        for n, c in fs:
            citados.add(c[1])
            if c[1] not in eventos:
                fallos.append("transiciones.md:%d: evento «%s» no está en app.tipo_evento" % (n, c[1]))
    for e in eventos:
        if e not in citados:
            fallos.append("transiciones.md: el evento %s no aparece en la matriz ni en los eventos sin cambio de estado" % e)
    return len(filas)


def bloques_seed(seed):
    res = {}
    for m in re.finditer(r"insert into app\.(\w+)\s*\(.*?\)\s*values(.*?);", seed, re.DOTALL):
        res[m.group(1)] = m.group(2)
    return res


def bloques_catalogo(sql):
    """Bloques `values` de cada `insert into app.<catálogo>` de una migración posterior a 0005 (todos, no el último).

    La lista de columnas no admite paréntesis: un `insert ... select` de otra tabla no se traga el insert siguiente.
    """
    res = {}
    for m in re.finditer(r"insert into app\.(\w+)\s*\([^()]*\)\s*values(.*?);", sql, re.DOTALL):
        if m.group(1) in CATALOGOS:
            res[m.group(1)] = res.get(m.group(1), "") + "\n" + m.group(2)
    return res


def comprobar_catalogos(mig, texto, posteriores=()):
    mig_b = bloques_seed(mig)
    for sql in posteriores:
        for t, bloque in bloques_catalogo(sql).items():
            mig_b[t] = mig_b.get(t, "") + "\n" + bloque
    mig_codigos = {}
    for t in CATALOGOS:
        bloque = mig_b.get(t, "")
        if t == "zonas":
            mig_codigos[t] = set(re.findall(r"\('[0-9]+',\s*'([A-Z_0-9]+)'", bloque))
        else:
            mig_codigos[t] = set(re.findall(r"\('([A-Z_0-9]+)'", bloque))
        if not mig_codigos[t]:
            fallos.append("%s: sin códigos para app.%s" % (MIG_CATALOGOS, t))
    causas = mig_b.get("causas_novedad", "")
    mig_origen = dict(re.findall(r"\('([A-Z_0-9]+)','[^']*','([A-Z]+)'", causas))
    categorias = dict(re.findall(r"\('([A-Z_0-9]+)','[^']*','[A-Z]+','([^']*)'", causas))
    for cod in sorted(mig_codigos["causas_novedad"]):
        if not categorias.get(cod):
            fallos.append("%s: la causa %s no tiene categoría" % (MIG_CATALOGOS, cod))
    for a in ALIAS_CRC:
        if "'%s'" % a not in causas:
            fallos.append("%s: falta el alias CRC «%s» en causas_novedad" % (MIG_CATALOGOS, a))
    secciones = re.split(r"^### (\w+)\s*$", texto, flags=re.MULTILINE)
    doc = {}
    for i in range(1, len(secciones) - 1, 2):
        doc[secciones[i]] = secciones[i + 1].split("\n## ")[0]
    for t in CATALOGOS:
        if t not in doc:
            fallos.append("catalogos.md: falta la sección ### %s" % t)
            continue
        ts = tablas(doc[t])
        if not ts:
            fallos.append("catalogos.md: la sección %s no tiene tabla" % t)
            continue
        _, cab, filas = completa(ts[0], "catalogos.md (%s)" % t)
        if cab[0] != "código":
            fallos.append("catalogos.md: la primera columna de %s debe ser «código»" % t)
        codigos = set(c[0] for _, c in filas)
        if codigos != mig_codigos[t]:
            fallos.append("catalogos.md: %s difiere de las migraciones (solo en el documento: %s; solo en las migraciones:"
                          " %s)" % (t, sorted(codigos - mig_codigos[t]), sorted(mig_codigos[t] - codigos)))
        if t == "causas_novedad":
            if cab != CAB_CAUSAS:
                fallos.append("catalogos.md: cabecera de causas_novedad inválida")
                continue
            for n, c in filas:
                if not c[2]:
                    fallos.append("catalogos.md: la causa %s no tiene categoría" % c[0])
                if c[3] not in ORIGENES:
                    fallos.append("catalogos.md: la causa %s tiene origen inválido «%s»" % (c[0], c[3]))
                elif c[0] in mig_origen and mig_origen[c[0]] != c[3]:
                    fallos.append("catalogos.md: el origen de %s (%s) difiere de %s (%s)" % (
                        c[0], c[3], MIG_CATALOGOS, mig_origen[c[0]]))
            alias_doc = " ".join(c[4] for _, c in filas)
            for a in ALIAS_CRC:
                if a not in alias_doc:
                    fallos.append("catalogos.md: falta el alias CRC «%s» en causas_novedad" % a)
            fila = [c for _, c in filas if c[0] == "NO_CONTACTABLE"]
            if not fila or "Apagado" not in " ".join(fila[0]):
                fallos.append("catalogos.md: NO_CONTACTABLE debe tener el alias Apagado")


# Las guías por rol se generan de su HTML con datos ficticios (scripts/guias-pdf.sh, fase 4.4); D-22 es por los
# documentos recibidos.
GUIAS_PDF = {"docs/guias/guia-%s.pdf" % rol for rol in ("coordinacion", "bodega", "repartidores")}


def comprobar_datos(archivos):
    patrones = [(r"\$\s?\d", "monto"), (r"\bCOP\b", "monto"), (r"\b3\d{9}\b", "celular"),
                (r"[\w.+-]+@[\w-]+\.[\w.]+", "correo")]
    for ruta in archivos:
        for n, linea in enumerate(leer_abs(ruta).split("\n"), 1):
            for pat, que in patrones:
                if re.search(pat, linea):
                    fallos.append("%s:%d: dato sensible (%s)" % (rel(ruta), n, que))
    for base, _, nombres in os.walk(os.path.join(RAIZ, "docs")):
        for n in nombres:
            if n.lower().endswith(".pdf") and rel(os.path.join(base, n)) not in GUIAS_PDF:
                fallos.append("%s: no se versionan PDF bajo docs/ (D-22)" % rel(os.path.join(base, n)))


def comprobar_marcas(archivos):
    marcas = 0
    plantillas = ("<área>", "|".join(AREAS))
    for ruta in archivos:
        r = rel(ruta)
        if r.startswith(os.path.join("docs", "dominio", "entrevistas")) or r == os.path.join("docs", "dominio", "acta", "acta.md"):
            continue
        texto = leer_abs(ruta)
        for n, linea in enumerate(texto.split("\n"), 1):
            if linea.startswith("#"):
                continue  # los títulos pueden nombrar la convención
            for m in re.finditer(r"(«)?por confirmar(?::\s*([^»]*)»)?", linea):
                area = m.group(2)
                if m.group(1) and area is not None and (area in AREAS or area in plantillas):
                    if area in AREAS:
                        marcas += 1
                elif os.path.basename(ruta) == "riesgos-abiertos.md" and area is None:
                    continue
                else:
                    fallos.append("%s:%d: marca «por confirmar» sin área válida (%s)" % (r, n, "|".join(AREAS)))
    return marcas


def comprobar_riesgos(texto):
    ts = tabla(texto, CAB_RIESGOS, "riesgos-abiertos.md")
    if not ts:
        fallos.append("riesgos-abiertos.md: falta la tabla con la cabecera «%s»" % " | ".join(CAB_RIESGOS))
        return 0
    abiertos = 0
    for n, c in ts[0][2]:
        if c[4] not in ("abierto", "resuelto"):
            fallos.append("riesgos-abiertos.md:%d: estado inválido «%s»" % (n, c[4]))
        elif c[4] == "abierto":
            abiertos += 1
    return abiertos


def comprobar_entrevistas():
    for nombre, prefijo in ENTREVISTAS.items():
        ruta = os.path.join(DOM, "entrevistas", nombre)
        if not os.path.exists(ruta):
            fallos.append("falta docs/dominio/entrevistas/%s" % nombre)
            continue
        if prefijo is None:
            continue
        texto = leer_abs(ruta)
        preguntas = re.findall(r"^### %s-\d\d\b" % prefijo, texto, re.MULTILINE)
        propuestas = texto.count("**Propuesta por defecto:**")
        if not preguntas:
            fallos.append("entrevistas/%s: sin preguntas %s-NN" % (nombre, prefijo))
        if propuestas != len(preguntas):
            fallos.append("entrevistas/%s: %d preguntas y %d propuestas por defecto" % (nombre, len(preguntas), propuestas))
        if prefijo == "G":
            m = re.search(r"^### G-01\b.*?(?=^### |\Z)", texto, re.MULTILINE | re.DOTALL)
            if not m or "contrato" not in m.group(0).lower():
                fallos.append("entrevistas/%s: G-01 debe tratar el contrato" % nombre)


def comprobar_reglas(seed, reglas):
    spec = leer("docs", "dominio", "especificacion-migracion-1.1.md")
    for palabra in ("categoria", "alias", "tarifas_repartidor", "vigente_desde", "migrate.yml"):
        if palabra not in spec:
            fallos.append("especificacion-migracion-1.1.md: falta «%s»" % palabra)
    m = re.search(r"insert into app\.contratos.*?;", seed, re.DOTALL)
    contrato = m.group(0) if m else ""
    for clave in CLAVES_REGLAS:
        if clave not in reglas:
            fallos.append("reglas-imile.md: falta la clave %s" % clave)
        if '"%s"' % clave not in contrato:
            fallos.append("seed: el contrato IMILE no tiene la clave %s" % clave)
    for clave in CLAVES_PQR:
        if '"%s"' % clave not in contrato:
            fallos.append("seed: el contrato IMILE no tiene la clave %s" % clave)


def comprobar_skill(skill):
    if re.search(r"paquete", skill, re.IGNORECASE):
        for n, linea in enumerate(skill.split("\n"), 1):
            if re.search(r"paquete", linea, re.IGNORECASE) and not re.search(r'Usar "paquete"', linea):
                fallos.append("skill:%d: usa «paquete»" % n)
    if "docs/dominio/transiciones.md" not in skill:
        fallos.append("skill: no remite a docs/dominio/transiciones.md")


def comprobar_acta(cierre):
    if "0.3" not in leer("docs", "dominio", "acta", "acta.md"):
        fallos.append("acta.md: debe indicar que las pantallas se firman en 0.3")
    ruta = os.path.join(RAIZ, ".planning", "phases", "00.2-dominio", "verificacion.md")
    if not os.path.exists(ruta):
        if cierre:
            fallos.append("verificacion.md: es obligatorio con --cierre")
        return
    lineas = [x for x in leer_abs(ruta).split("\n") if "Acta firmada" in x]
    if not lineas:
        if cierre:
            fallos.append("verificacion.md: falta la línea «Acta firmada» (obligatoria con --cierre)")
        return
    if not re.search(r"\b[0-9a-f]{64}\b", lineas[0]):
        fallos.append("verificacion.md: la línea «Acta firmada» no trae un SHA-256 de 64 hex")


def leer_migraciones_catalogos():
    """La única *_0005_catalogos.sql y, en orden de nombre, el texto de todas las migraciones posteriores."""
    carpeta = os.path.join(RAIZ, "supabase", "migrations")
    rutas = glob.glob(os.path.join(carpeta, "*_%s.sql" % MIG_CATALOGOS))
    if len(rutas) != 1:
        fallos.append("supabase/migrations: se espera exactamente una migración *_%s.sql (hay %d)" % (MIG_CATALOGOS, len(rutas)))
        return "", []
    base = os.path.basename(rutas[0])
    posteriores = sorted(r for r in glob.glob(os.path.join(carpeta, "*.sql")) if os.path.basename(r) > base)
    return leer_abs(rutas[0]), [leer_abs(r) for r in posteriores]


def main():
    cierre = "--cierre" in sys.argv[1:]
    sql = leer("supabase", "migrations", "20261105000000_0001_base.sql")
    seed = leer("supabase", "seed.sql")
    skill = leer(".claude", "skills", "lucg-dominio", "SKILL.md")
    estados = enum(sql, "estado_operativo")
    eventos = enum(sql, "tipo_evento")
    actores = enum(sql, "actor_tipo")
    custodias = enum(sql, "tipo_custodia")
    if len(estados) != 21:
        fallos.append("enum estado_operativo tiene %d estados (se esperan 21)" % len(estados))
    if len(eventos) != 32:
        fallos.append("enum tipo_evento tiene %d eventos (se esperan 32)" % len(eventos))
    n_estados = comprobar_estados(estados, custodias, skill, leer("docs", "dominio", "estados.md"))
    n_trans = comprobar_matriz(estados, eventos, actores, custodias, leer("docs", "dominio", "transiciones.md"))
    mig_catalogos, mig_posteriores = leer_migraciones_catalogos()
    comprobar_catalogos(mig_catalogos, leer("docs", "dominio", "catalogos.md"), mig_posteriores)
    archivos = archivos_md()
    for ruta in archivos:
        for fila in re.findall(r"^\|.*$", leer_abs(ruta), re.MULTILINE):
            if "EN_CLASIFICACION" in celdas(fila):
                fallos.append("%s: EN_CLASIFICACION no es un estado (D-07)" % rel(ruta))
    comprobar_datos(archivos)
    marcas = comprobar_marcas(archivos)
    abiertos = comprobar_riesgos(leer("docs", "dominio", "riesgos-abiertos.md"))
    comprobar_entrevistas()
    comprobar_reglas(seed, leer("docs", "dominio", "reglas-imile.md"))
    comprobar_skill(skill)
    comprobar_acta(cierre)
    if fallos:
        print("dominio: %d fallos" % len(fallos))
        for f in fallos:
            print("  " + f)
        return 1
    print("dominio: OK (%d estados, %d transiciones, %d eventos, %d marcas por confirmar, %d riesgos abiertos)" % (
        n_estados, n_trans, len(eventos), marcas, abiertos))
    return 0


if __name__ == "__main__":
    sys.exit(main())
