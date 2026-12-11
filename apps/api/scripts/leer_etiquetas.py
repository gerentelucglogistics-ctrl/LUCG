"""Lee los códigos de un PDF de etiquetas LUCG con zxing (D-10): pruebas y compuerta de la fase 2.4.

Uso (desde apps/api):
    uv run python scripts/leer_etiquetas.py <pdf> [--dpi 203] [--esperados <archivo>]

Renderiza cada página con pypdfium2 al dpi pedido (203 = térmica común, 300 = térmica fina) y decodifica
con zxing-cpp, el mismo motor que `zxing-wasm` de la consola. Imprime una línea por código:
`pagina<TAB>formato<TAB>texto`. Con `--esperados` (un código por línea) compara: falla si falta o sobra
algún código, o si alguna página no tiene un Code128 y un QR con el mismo texto.

Garantías:
- Solo imprime códigos de etiqueta, nunca otros datos del PDF (destinatario, dirección, teléfono).
- Solo depende del grupo dev (pypdfium2, zxing-cpp); nada en `app` lo importa.
- Códigos de salida: 0 ok, 1 fallo, 2 uso.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

import pypdfium2 as pdfium
import zxingcpp

FORMATOS = ("Code128", "QRCode")


def leer_etiquetas(datos: bytes, dpi: int = 203) -> list[set[tuple[str, str]]]:
    """Por página, {(formato, texto)} decodificados de la imagen renderizada a `dpi`."""
    doc = pdfium.PdfDocument(datos)
    try:
        salida: list[set[tuple[str, str]]] = []
        for pagina in doc:
            imagen = pagina.render(scale=dpi / 72).to_pil()
            salida.append({(r.format.name, r.text) for r in zxingcpp.read_barcodes(imagen)})
        return salida
    finally:
        doc.close()


def _pagina_valida(leidos: set[tuple[str, str]]) -> bool:
    """Un Code128 y un QR, y el mismo texto en los dos."""
    por_formato = [{t for f, t in leidos if f == formato} for formato in FORMATOS]
    return all(len(textos) == 1 for textos in por_formato) and por_formato[0] == por_formato[1]


def _argumentos() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Lee los códigos de un PDF de etiquetas LUCG con zxing.")
    p.add_argument("pdf", type=Path)
    p.add_argument("--dpi", type=int, default=203)
    p.add_argument("--esperados", type=Path, help="archivo con un código esperado por línea")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    try:
        args = _argumentos().parse_args(argv)
    except SystemExit as salida:
        return 2 if salida.code else 0
    try:
        datos = args.pdf.read_bytes()
        esperados = (
            {
                linea.strip()
                for linea in args.esperados.read_text(encoding="utf-8").splitlines()
                if linea.strip()
            }
            if args.esperados
            else None
        )
    except OSError as error:
        print(f"No se pudo leer el archivo: {error.strerror}", file=sys.stderr)
        return 2

    paginas = leer_etiquetas(datos, args.dpi)
    for n, leidos in enumerate(paginas, start=1):
        for formato, texto in sorted(leidos):
            print(f"{n}\t{formato}\t{texto}")
    if esperados is None:
        return 0

    fallo = False
    for n, leidos in enumerate(paginas, start=1):
        if not _pagina_valida(leidos):
            print(f"Página {n}: no tiene un Code128 y un QR con el mismo código", file=sys.stderr)
            fallo = True
    leidos_todos = {texto for leidos in paginas for _, texto in leidos}
    for etiqueta, codigos in (("Falta", esperados - leidos_todos), ("Sobra", leidos_todos - esperados)):
        for codigo in sorted(codigos):
            print(f"{etiqueta}: {codigo}", file=sys.stderr)
            fallo = True
    return 1 if fallo else 0


if __name__ == "__main__":
    sys.exit(main())
