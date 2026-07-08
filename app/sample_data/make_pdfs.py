#!/usr/bin/env python3
"""Generate simple, real PDFs for the Textract+Bedrock extraction demo (no dependencies).

Produces a CUMPLE-shaped hipotecario case: applicant Juan Perez Garcia, age ~35, three
payslips averaging ~40k with low variance (stable), and a property deed in his name.
Run: python make_pdfs.py  ->  writes app/sample_data/pdfs/*.pdf
"""
import os


def make_pdf(path: str, title: str, lines: list[str]) -> None:
    """Write a minimal single-page PDF with Helvetica text and a correct xref table."""
    body_lines = [title, ""] + lines
    text_ops = ["BT", "/F1 16 Tf", "72 720 Td", "18 TL"]
    for ln in body_lines:
        esc = ln.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
        text_ops.append(f"({esc}) Tj")
        text_ops.append("T*")
    text_ops.append("ET")
    content = "\n".join(text_ops).encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"

    xref_pos = len(out)
    out += b"xref\n0 %d\n" % (len(objects) + 1)
    out += b"0000000000 65535 f \n"
    for off in offsets:
        out += b"%010d 00000 n \n" % off
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    out += b"startxref\n%d\n%%%%EOF" % xref_pos

    with open(path, "wb") as fh:
        fh.write(out)


def main() -> None:
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(here, "pdfs")
    os.makedirs(out_dir, exist_ok=True)

    docs = {
        "identificacion-1.pdf": ("IDENTIFICACION OFICIAL (INE)", [
            "Nombre: Juan Perez Garcia",
            "Fecha de nacimiento: 1991-03-10",
            "CURP: PEGJ910310HDFRRN05",
        ]),
        "recibo_nomina-1.pdf": ("RECIBO DE NOMINA", [
            "Empleado: Juan Perez Garcia",
            "Periodo: 2026-03",
            "Ingreso neto: 40000.00 MXN",
        ]),
        "recibo_nomina-2.pdf": ("RECIBO DE NOMINA", [
            "Empleado: Juan Perez Garcia",
            "Periodo: 2026-04",
            "Ingreso neto: 40500.00 MXN",
        ]),
        "recibo_nomina-3.pdf": ("RECIBO DE NOMINA", [
            "Empleado: Juan Perez Garcia",
            "Periodo: 2026-05",
            "Ingreso neto: 39800.00 MXN",
        ]),
        "escritura_propiedad-1.pdf": ("ESCRITURA DE PROPIEDAD", [
            "Propietario: Juan Perez Garcia",
            "Inmueble: Av. Reforma 100, CDMX",
            "Folio real: 123456",
        ]),
    }
    for name, (title, lines) in docs.items():
        make_pdf(os.path.join(out_dir, name), title, lines)
        print("wrote", os.path.join("pdfs", name))


if __name__ == "__main__":
    main()
