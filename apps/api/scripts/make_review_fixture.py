#!/usr/bin/env python3
"""Build the review fixture invoice without extra dependencies.

The generated PDF has no issuer tax id and incoherent totals, so deterministic
validation keeps the run in ``needs_review`` and the backoffice opens a review
case.
"""

from __future__ import annotations

import sys
import zlib
from pathlib import Path

LINES = [
    "FACTURA ELECTRONICA",
    "Comprobante clase A",
    "SERVICIOS DEL SUR SRL",
    "Fecha de emision: 14/10/2026",
    "Comprobante: 00003-00001234",
    "Moneda: ARS",
    "Neto gravado: 1.000.000,00",
    "IVA 21%: 210.000,00",
    "Total: 1.500.000,00",
]


def _escape(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _content_stream() -> bytes:
    commands = ["BT", "/F1 12 Tf", "50 780 Td", "18 TL"]
    for index, line in enumerate(LINES):
        if index:
            commands.append("T*")
        commands.append(f"({_escape(line)}) Tj")
    commands.append("ET")
    return "\n".join(commands).encode("latin-1")


def build_pdf() -> bytes:
    stream = zlib.compress(_content_stream())
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length "
        + str(len(stream)).encode()
        + b" /Filter /FlateDecode >>\nstream\n"
        + stream
        + b"\nendstream",
    ]

    output = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode()
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(output)


def main() -> int:
    api_root = Path(__file__).resolve().parents[1]
    target = Path(
        sys.argv[1]
        if len(sys.argv) > 1
        else api_root / "tests/fixtures/documents/synthetic-review-invoice.pdf"
    )
    target.write_bytes(build_pdf())
    print(f"wrote {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
