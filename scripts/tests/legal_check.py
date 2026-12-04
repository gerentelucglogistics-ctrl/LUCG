#!/usr/bin/env python3
"""Verificador estático de docs/legal (fase 0.4, plan 01; D-02, D-03a, D-04, D-05, D-22 de 0.2).

Solo biblioteca estándar, Python 3.9+, sin git (CI no trae la historia). Comprueba que:
(1) cada tema (habilitacion-postal, datos-personales, polizas-y-siniestros, pago-repartidores) tiene la tabla de
    obligaciones con id único y con el prefijo del archivo, cita [Fn], «aplica a LUCG», fase y estado válidos y sin
    «IMILE»; datos-personales.md trae la tabla de retención con los 6 códigos obligatorios (D-13);
(2) cada [Fn] citado tiene entrada en «## Fuentes», cada entrada se cita y trae URL y «consultado el AAAA-MM-DD» (D-02);
(3) riesgos.md tiene la cabecera punto · valor por defecto · dónde vive · a quién · estado, «a quién» válido, cada
    obligación con «validar con abogado» o «por confirmar: X» y cada pregunta GL/CT tiene fila con su destinatario
    y su respuesta adoptada (D-05);
(4) impacto-por-fase.md cubre las 13 fases, cita D-NN o ids existentes, usa todos los ids y no menciona «IMILE»;
(5) el README enlaza cada .md de docs/legal y trae la trazabilidad D-01..D-21 (una fila por decisión, con ruta) (D-03a);
(6) las preguntas (guia, gerencia GL, contador CT) tienen pregunta, propuesta por defecto, decide y respuesta, con las
    preguntas de prioridad (GL-01 habilitación, GL-02 clientes directos, una CT de «documento soporte»);
(7) los 4 textos tienen el estado de borrador, los marcadores [RAZÓN SOCIAL] y [VERSIÓN] y sus requisitos mínimos;
(8) docs/legal no tiene montos, celulares ni correos fuera de marcadores […] y no hay PDF (D-22 de 0.2);
(9) los archivos de docs/dominio enlazan docs/legal/riesgos.md y declaran modalidad_legal, operador_responsable y
    pqr_plazo_habiles (solo en modo normal y --cierre);
(10) existen acta/acta.md y acta/firma.md y, si verificacion.md trae la línea «Acta firmada», lleva 64 hex
    (obligatoria con --cierre; --parcial no la evalúa) (D-04).
Modos: normal (todo archivo es obligatorio), --parcial (olas intermedias: solo los archivos que existen; sin C9 ni C10)
y --cierre (normal + línea «Acta firmada» obligatoria).
Con LEGAL_RAIZ se prueba sobre una copia (solo para pruebas).
Salida: `legal: OK (4 temas, N obligaciones, M fuentes, K riesgos abiertos, 13 fases)` (o `legal (parcial): OK (...)`)
o `legal: N fallos` + una línea por fallo con sangría de dos espacios; código 1.
"""
import os
import re
import sys

RAIZ = os.environ.get("LEGAL_RAIZ") or os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LEG = os.path.join(RAIZ, "docs", "legal")
TEMAS = {"habilitacion-postal.md": "HP", "datos-personales.md": "DP", "polizas-y-siniestros.md": "PS",
         "pago-repartidores.md": "PR"}
CAB_OBLIG = ["id", "obligación", "norma y artículo", "aplica a LUCG", "fase", "default", "estado"]
CAB_RET = ["código", "tipo de dato", "mínimo legal", "default", "después del plazo", "norma"]
RET_OBLIGATORIOS = ["FOTOS_ENTREGA", "FIRMAS_ENTREGA", "COORDENADAS_ENTREGA", "DATOS_DESTINATARIO", "ARCHIVOS_ALIADOS",
                    "SOPORTES_LIQUIDACION"]
CAB_RIESGOS = ["punto", "valor por defecto", "dónde vive", "a quién", "estado"]
CAB_RESPUESTAS = ["ID", "archivo que decide", "resultado"]
CAB_IMPACTO = ["obligación o decisión", "fase", "campo, regla o pantalla", "origen"]
CAB_TRAZA = ["decisión", "qué exige", "archivo que la cumple"]
FASES = ["1.1", "1.4", "2.1", "2.4", "3.1", "3.2", "3.3", "4.3", "5.2", "5.5", "5.6", "6.2", "6.4"]
DESTINOS = {"gerencia", "contador", "abogado"}
ESTADOS_RIESGO = {"abierto", "resuelto"}
APLICA = {"subcontratista", "servicio_propio", "ambas"}
ESTADOS_OBLIG = {"validar con abogado": "abogado", "por confirmar: gerencia": "gerencia",
                 "por confirmar: contador": "contador"}
FUENTE = re.compile(r"^- \[F(\d+)\] .+https?://\S+ .*consultad[oa] el (\d{4}-\d{2}-\d{2})")
ID_OBLIG = re.compile(r"\b(HP|DP|PS|PR)-\d{2}\b")
FASE_TOKEN = re.compile(r"^\d\.\d(\.\d)?$")
LINEA_ESTADO = "Estado: Borrador 0.4 — validar con abogado antes de publicar"
ARCHIVOS_ESPERADOS = (list(TEMAS) + ["impacto-por-fase.md", "riesgos.md", "preguntas/guia.md", "preguntas/gerencia.md",
                                     "preguntas/contador.md", "textos/politica-tratamiento.md",
                                     "textos/aviso-privacidad.md", "textos/autorizacion-repartidor.md",
                                     "textos/clausula-transmision.md", "acta/acta.md", "acta/firma.md"])
# (encabezados exactos, palabras sin distinguir mayúsculas, palabras exactas)
TEXTOS = {
    "politica-tratamiento.md": (
        ["## 1. Identificación del responsable", "## 2. Tratamiento y finalidades", "## 3. Derechos de los titulares",
         "## 4. Área responsable de la atención", "## 5. Procedimiento para consultas y reclamos", "## 6. Vigencia"],
        [], ["Responsable", "Encargado"]),
    "aviso-privacidad.md": (
        ["## Responsable del tratamiento", "## Tratamiento y finalidad", "## Derechos del titular",
         "## Política de tratamiento"], [], []),
    "autorizacion-repartidor.md": ([], ["facultativ", "solo durante la ruta"], []),
    "clausula-transmision.md": (
        [], ["principios", "seguridad", "confidencialidad", "subencargad", "transmisión internacional"], []),
}
PREGUNTAS = {"gerencia.md": "GL", "contador.md": "CT"}
ETIQUETAS = ["**Pregunta:**", "**Propuesta por defecto:**", "**Decide:**", "**Respuesta:**"]

fallos = []
parcial = False


def cargar(*partes):
    """Lee un archivo de docs/legal; en modo normal su ausencia es fallo, en parcial devuelve None sin fallo."""
    ruta = os.path.join(LEG, *partes)
    try:
        with open(ruta, encoding="utf-8") as f:
            return f.read()
    except OSError:
        if not parcial:
            fallos.append("falta el archivo docs/legal/%s" % "/".join(partes))
        return None


def leer(*partes):
    ruta = os.path.join(RAIZ, *partes)
    try:
        with open(ruta, encoding="utf-8") as f:
            return f.read()
    except OSError:
        fallos.append("falta el archivo %s" % "/".join(partes))
        return ""


def leer_abs(ruta):
    with open(ruta, encoding="utf-8") as f:
        return f.read()


def rel(ruta):
    return os.path.relpath(ruta, RAIZ)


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


def archivos_md():
    res = []
    for base, _, nombres in os.walk(LEG):
        for n in sorted(nombres):
            if n.endswith(".md"):
                res.append(os.path.join(base, n))
    return res


def seccion_fuentes(texto):
    """Devuelve (texto sin la sección «## Fuentes», líneas de la sección o None si no existe)."""
    lineas = texto.split("\n")
    fuera = []
    dentro = []
    en = False
    hay = False
    for linea in lineas:
        if linea.startswith("## "):
            en = linea[3:].strip() == "Fuentes"
            hay = hay or en
            if en:
                continue
        (dentro if en else fuera).append(linea)
    return "\n".join(fuera), (dentro if hay else None)


def comprobar_tema(nombre, prefijo, texto, ids_vistos):
    """C1 y C2 de un tema. Devuelve (obligaciones, fuentes, filas de obligaciones)."""
    ts = tabla(texto, CAB_OBLIG, nombre)
    if not ts:
        fallos.append("%s: falta la tabla de obligaciones con la cabecera «%s»" % (nombre, " | ".join(CAB_OBLIG)))
    filas_ok = []
    for _, _, filas in ts:
        for n, c in filas:
            pos = "%s:%d" % (nombre, n)
            ident = c[0]
            if not re.match(r"^%s-\d{2}$" % prefijo, ident):
                fallos.append("%s: id «%s» inválido (se espera %s-NN)" % (pos, ident, prefijo))
            elif ident in ids_vistos:
                fallos.append("%s: id %s repetido (ya está en %s)" % (pos, ident, ids_vistos[ident]))
            else:
                ids_vistos[ident] = nombre
            if not re.search(r"\[F\d+\]", c[2]):
                fallos.append("%s: %s sin cita [Fn] en «norma y artículo»" % (pos, ident))
            if c[3] not in APLICA:
                fallos.append("%s: %s con «aplica a LUCG» inválido «%s»" % (pos, ident, c[3]))
            tokens = [t.strip() for t in c[4].split(",")]
            if not c[4] or any(t != "futura" and not FASE_TOKEN.match(t) for t in tokens):
                fallos.append("%s: %s con fase inválida «%s»" % (pos, ident, c[4]))
            if c[6] not in ESTADOS_OBLIG:
                fallos.append("%s: %s con estado inválido «%s»" % (pos, ident, c[6]))
            if any("IMILE" in x.upper() for x in c):
                fallos.append("%s: celda con «IMILE»; usar «el operador aliado del contrato»" % pos)
            filas_ok.append((ident, c[6]))
    if prefijo == "DP":
        comprobar_retencion(nombre, texto)
    n_fuentes = comprobar_fuentes(nombre, texto)
    return len(filas_ok), n_fuentes, filas_ok


def comprobar_retencion(nombre, texto):
    ts = [t for t in tabla(texto, CAB_RET, nombre) if t[0] == "Retención por tipo de dato"]
    if not ts:
        fallos.append("%s: falta «## Retención por tipo de dato» con la cabecera «%s»" % (nombre, " | ".join(CAB_RET)))
        return
    codigos = set(c[0] for _, c in ts[0][2])
    for cod in RET_OBLIGATORIOS:
        if cod not in codigos:
            fallos.append("%s: falta el código %s en la retención (D-13)" % (nombre, cod))


def comprobar_fuentes(nombre, texto):
    fuera, entradas = seccion_fuentes(texto)
    if entradas is None:
        fallos.append("%s: falta la sección «## Fuentes»" % nombre)
        entradas = []
    definidas = {}
    for linea in entradas:
        if not linea.startswith("- [F"):
            continue
        m = FUENTE.match(linea)
        if not m:
            fallos.append("%s: Fuentes: la entrada «%s» no trae URL y «consultado el AAAA-MM-DD»" % (
                nombre, linea[:40]))
            continue
        if m.group(1) in definidas:
            fallos.append("%s: Fuentes: F%s repetida" % (nombre, m.group(1)))
        definidas[m.group(1)] = True
    citadas = set(re.findall(r"\[F(\d+)\]", fuera))
    for n in sorted(citadas, key=int):
        if n not in definidas:
            fallos.append("%s: F%s citada sin entrada en Fuentes" % (nombre, n))
    for n in sorted(definidas, key=int):
        if n not in citadas:
            fallos.append("%s: Fuentes: F%s nunca se cita" % (nombre, n))
    return len(definidas)


def exige_destinatario(riesgos_filas, destino, etiqueta, ident):
    ok = any(re.search(r"\b%s\b" % re.escape(ident), c[0]) and c[3] == destino for _, c in riesgos_filas)
    if not ok:
        fallos.append("riesgos.md: %s%s sin fila con a quién = %s" % (ident, etiqueta, destino))


def comprobar_riesgos(texto, obligaciones, preguntas):
    """C3. obligaciones: [(id, estado)]; preguntas: {"GL": [ids], "CT": [ids]}. Devuelve riesgos abiertos."""
    ts = tabla(texto, CAB_RIESGOS, "riesgos.md")
    if not ts:
        fallos.append("riesgos.md: falta la tabla con la cabecera «%s»" % " | ".join(CAB_RIESGOS))
        return 0
    filas = ts[0][2]
    abiertos = 0
    for n, c in filas:
        if c[3] not in DESTINOS:
            fallos.append("riesgos.md:%d: «a quién» inválido «%s» (gerencia, contador o abogado)" % (n, c[3]))
        if c[4] not in ESTADOS_RIESGO:
            fallos.append("riesgos.md:%d: estado inválido «%s»" % (n, c[4]))
        elif c[4] == "abierto":
            abiertos += 1
    for ident, estado in obligaciones:
        exige_destinatario(filas, ESTADOS_OBLIG.get(estado, "abogado"), " (%s)" % estado, ident)
    for ident in preguntas.get("GL", []):
        exige_destinatario(filas, "gerencia", "", ident)
    for ident in preguntas.get("CT", []):
        exige_destinatario(filas, "contador", "", ident)
    resp = tabla(texto, CAB_RESPUESTAS, "riesgos.md")
    if not resp:
        fallos.append("riesgos.md: falta la tabla «%s» bajo «## Respuestas adoptadas por pregunta»" % " | ".join(
            CAB_RESPUESTAS))
        return abiertos
    ids_resp = [c[0] for t in resp for _, c in t[2]]
    for ident in preguntas.get("GL", []) + preguntas.get("CT", []):
        if not any(re.search(r"\b%s\b" % re.escape(ident), x) for x in ids_resp):
            fallos.append("riesgos.md: %s no aparece en la tabla de respuestas adoptadas" % ident)
    return abiertos


def comprobar_impacto(texto, ids_por_prefijo):
    """C4. ids_por_prefijo: {prefijo: set(ids)} solo de los temas presentes."""
    ts = tabla(texto, CAB_IMPACTO, "impacto-por-fase.md")
    if not ts:
        fallos.append("impacto-por-fase.md: falta la tabla con la cabecera «%s»" % " | ".join(CAB_IMPACTO))
        return 0
    fases = set()
    citados = set()
    for _, _, filas in ts:
        for n, c in filas:
            pos = "impacto-por-fase.md:%d" % n
            if c[1] != "futura" and not FASE_TOKEN.match(c[1]):
                fallos.append("%s: fase inválida «%s» (un solo token)" % (pos, c[1]))
            fases.add(c[1])
            ids = [m.group(0) for m in ID_OBLIG.finditer(c[3])]
            if not ids and not re.search(r"\bD-\d\d\b", c[3]):
                fallos.append("%s: «origen» sin D-NN ni id de obligación" % pos)
            for ident in ids:
                citados.add(ident)
                pref = ident[:2]
                if pref in ids_por_prefijo and ident not in ids_por_prefijo[pref]:
                    fallos.append("%s: el id %s no existe en los temas" % (pos, ident))
            if any("IMILE" in x.upper() for x in c):
                fallos.append("%s: celda con «IMILE»; usar «el operador aliado del contrato»" % pos)
    for f in FASES:
        if f not in fases:
            fallos.append("impacto-por-fase.md: falta la fase %s" % f)
    for ids in ids_por_prefijo.values():
        for ident in sorted(ids):
            if ident not in citados:
                fallos.append("impacto-por-fase.md: el id %s no aparece en ningún «origen»" % ident)
    return len([f for f in FASES if f in fases])


def enlaces(texto):
    return [m.group(1).split("#")[0] for m in re.finditer(r"\]\(([^)\s]+)\)", texto)]


def comprobar_readme(texto):
    """C5."""
    n = "docs/legal/README.md"
    partes = re.split(r"^## ", texto, flags=re.MULTILINE)
    secciones = dict((p.split("\n", 1)[0].strip(), p) for p in partes[1:])
    indice = secciones.get("Índice")
    if indice is None:
        fallos.append("%s: falta la sección «## Índice»" % n)
    else:
        enl = set(enlaces(indice))
        if parcial:
            esperados = [os.path.relpath(p, LEG) for p in archivos_md() if os.path.relpath(p, LEG) != "README.md"]
        else:
            esperados = [a for a in ARCHIVOS_ESPERADOS]
            for p in archivos_md():
                r = os.path.relpath(p, LEG)
                if r != "README.md" and r not in esperados:
                    esperados.append(r)
        for r in sorted(esperados):
            if r not in enl:
                fallos.append("%s: el índice no enlaza %s" % (n, r))
    traza = secciones.get("Trazabilidad de decisiones")
    if traza is None:
        fallos.append("%s: falta la sección «## Trazabilidad de decisiones»" % n)
        return
    ts = tabla("## Trazabilidad de decisiones\n" + traza.split("\n", 1)[1], CAB_TRAZA, "README.md")
    filas = [f for t in ts for f in t[2]]
    if not ts:
        fallos.append("%s: falta la tabla «%s»" % (n, " | ".join(CAB_TRAZA)))
        return
    for i in range(1, 22):
        ident = "D-%02d" % i
        propias = [(ln, c) for ln, c in filas if c[0] == ident]
        if len(propias) != 1:
            fallos.append("%s: la trazabilidad debe tener exactamente una fila %s (hay %d)" % (n, ident, len(propias)))
            continue
        rutas = re.findall(r"`([^`]+)`", propias[0][1][2])
        if not rutas:
            fallos.append("%s:%d: %s sin ruta entre acentos graves en «archivo que la cumple»" % (n, propias[0][0], ident))
        elif not parcial:
            for ruta in rutas:
                if not os.path.exists(os.path.join(RAIZ, ruta)):
                    fallos.append("%s:%d: %s apunta a «%s», que no existe" % (n, propias[0][0], ident, ruta))


def bloques_pregunta(texto, prefijo):
    partes = re.split(r"^(?=### %s-\d\d\b)" % prefijo, texto, flags=re.MULTILINE)
    return [p for p in partes if re.match(r"### %s-\d\d\b" % prefijo, p)]


def comprobar_preguntas(nombre, prefijo, texto):
    """C6. Devuelve la lista de ids de pregunta."""
    etiqueta = "preguntas/" + nombre
    bloques = bloques_pregunta(texto, prefijo)
    ids = [re.match(r"### (%s-\d\d)" % prefijo, b).group(1) for b in bloques]
    if not ids:
        fallos.append("%s: sin preguntas %s-NN" % (etiqueta, prefijo))
    for et in ETIQUETAS:
        if texto.count(et) != len(ids):
            fallos.append("%s: %d preguntas y %d de «%s»; falta o sobra una (Propuesta, Decide o Respuesta)" % (
                etiqueta, len(ids), texto.count(et), et))
    for b, ident in zip(bloques, ids):
        m = re.search(r"\*\*Decide:\*\*\s*`?([^\s`]+)", b)
        if not m:
            continue
        destino = m.group(1).rstrip(".,;")
        if "#" in destino or not destino.endswith(".md"):
            fallos.append("%s: %s: «Decide» debe nombrar un archivo .md sin ancla (%s)" % (etiqueta, ident, destino))
        elif not parcial and not os.path.exists(os.path.join(LEG, destino)):
            fallos.append("%s: %s: «Decide» apunta a %s, que no existe" % (etiqueta, ident, destino))
    if prefijo == "GL":
        exige_bloque(etiqueta, bloques, ids, "GL-01", "habilitación")
        exige_bloque(etiqueta, bloques, ids, "GL-02", "clientes directos")
    if prefijo == "CT" and not any("documento soporte" in b.lower() for b in bloques):
        fallos.append("%s: ninguna pregunta CT trata el «documento soporte»" % etiqueta)
    return ids


def exige_bloque(etiqueta, bloques, ids, ident, palabra):
    if ident not in ids:
        fallos.append("%s: falta la pregunta %s" % (etiqueta, ident))
    elif palabra not in bloques[ids.index(ident)].lower():
        fallos.append("%s: %s debe tratar «%s»" % (etiqueta, ident, palabra))


def comprobar_texto(nombre, texto):
    """C7."""
    etiqueta = "textos/" + nombre
    encabezados, palabras, exactas = TEXTOS[nombre]
    if not re.search(r"^%s" % re.escape(LINEA_ESTADO), texto, re.MULTILINE):
        fallos.append("%s: falta la línea «%s»" % (etiqueta, LINEA_ESTADO))
    for marca in ("[RAZÓN SOCIAL]", "[VERSIÓN]"):
        if marca not in texto:
            fallos.append("%s: falta el marcador %s" % (etiqueta, marca))
    lineas = texto.split("\n")
    for h in encabezados:
        if h not in lineas:
            fallos.append("%s: falta el encabezado «%s»" % (etiqueta, h))
    bajo = texto.lower()
    for p in palabras:
        if p not in bajo:
            fallos.append("%s: falta «%s»" % (etiqueta, p))
    for p in exactas:
        if p not in texto:
            fallos.append("%s: falta la palabra «%s»" % (etiqueta, p))


def comprobar_datos(archivos):
    """C8."""
    patrones = [(r"\$\s?\d", "monto"), (r"\bCOP\b", "monto"), (r"\b3\d{9}\b", "celular"),
                (r"[\w.+-]+@[\w-]+\.[\w.]+", "correo")]
    for ruta in archivos:
        for n, linea in enumerate(leer_abs(ruta).split("\n"), 1):
            sin_marcas = re.sub(r"\[[^\]]*\]", "", linea)
            for pat, que in patrones:
                if re.search(pat, sin_marcas):
                    fallos.append("%s:%d: dato sensible (%s) fuera de marcadores […]" % (rel(ruta), n, que))
    for base, _, nombres in os.walk(LEG):
        for n in nombres:
            if n.lower().endswith(".pdf"):
                fallos.append("%s: no se versionan PDF bajo docs/legal (D-22)" % rel(os.path.join(base, n)))


def comprobar_dominio():
    """C9."""
    riesgos = leer("docs", "dominio", "riesgos-abiertos.md")
    if riesgos and "docs/legal/riesgos.md" not in riesgos:
        fallos.append("docs/dominio/riesgos-abiertos.md: debe enlazar docs/legal/riesgos.md")
    spec = leer("docs", "dominio", "especificacion-migracion-1.1.md")
    if spec:
        for palabra in ("modalidad_legal", "operador_responsable", "pqr_plazo_habiles"):
            if palabra not in spec:
                fallos.append("especificacion-migracion-1.1.md: falta «%s»" % palabra)


def comprobar_acta(cierre):
    """C10 (la existencia de acta.md y firma.md ya se exige al cargarlos)."""
    ruta = os.path.join(RAIZ, ".planning", "phases", "00.4-legal-y-contable", "verificacion.md")
    if not os.path.exists(ruta):
        if cierre:
            fallos.append("verificacion.md: es obligatorio con --cierre (Acta firmada)")
        return
    lineas = [x for x in leer_abs(ruta).split("\n") if "Acta firmada" in x]
    if not lineas:
        if cierre:
            fallos.append("verificacion.md: falta la línea «Acta firmada» (obligatoria con --cierre)")
        return
    if not re.search(r"\b[0-9a-f]{64}\b", lineas[0]):
        fallos.append("verificacion.md: la línea «Acta firmada» no trae un SHA-256 de 64 hex")


def main():
    global parcial
    args = sys.argv[1:]
    cierre = "--cierre" in args
    parcial = "--parcial" in args and not cierre
    readme = cargar("README.md")
    if readme is not None:
        comprobar_readme(readme)
    ids_vistos = {}
    obligaciones = []
    ids_por_prefijo = {}
    n_obl = 0
    n_fuentes = 0
    n_temas = 0
    for nombre, prefijo in TEMAS.items():
        texto = cargar(nombre)
        if texto is None:
            continue
        n_temas += 1
        o, f, filas = comprobar_tema(nombre, prefijo, texto, ids_vistos)
        n_obl += o
        n_fuentes += f
        obligaciones.extend(filas)
        ids_por_prefijo[prefijo] = set(i for i, _ in filas)
    preguntas = {}
    completas = True
    for nombre, prefijo in PREGUNTAS.items():
        texto = cargar("preguntas", nombre)
        if texto is None:
            completas = False
            continue
        preguntas[prefijo] = comprobar_preguntas(nombre, prefijo, texto)
    cargar("preguntas", "guia.md")
    impacto = cargar("impacto-por-fase.md")
    n_fases = 0
    if impacto is not None:
        n_fases = comprobar_impacto(impacto, ids_por_prefijo)
    riesgos = cargar("riesgos.md")
    abiertos = 0
    if riesgos is not None:
        # Las comprobaciones cruzadas se omiten en parcial si falta un lado.
        obl = obligaciones if (not parcial or len(ids_por_prefijo) == len(TEMAS)) else []
        preg = preguntas if (not parcial or completas) else {}
        abiertos = comprobar_riesgos(riesgos, obl, preg)
    for nombre in TEXTOS:
        texto = cargar("textos", nombre)
        if texto is not None:
            comprobar_texto(nombre, texto)
    for p in ("acta", "acta.md"), ("acta", "firma.md"):
        cargar(*p)
    comprobar_datos(archivos_md())
    if not parcial:
        comprobar_dominio()
        comprobar_acta(cierre)
    if fallos:
        print("legal: %d fallos" % len(fallos))
        for f in fallos:
            print("  " + f)
        return 1
    print("legal%s: OK (%d temas, %d obligaciones, %d fuentes, %d riesgos abiertos, %d fases)" % (
        " (parcial)" if parcial else "", n_temas, n_obl, n_fuentes, abiertos, n_fases))
    return 0


if __name__ == "__main__":
    sys.exit(main())
