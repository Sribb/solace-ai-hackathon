"""Plain words as a PDF, for record systems that only file documents.

Uses the fonts every PDF reader already has, so nothing is embedded and no library is needed.
Those fonts cover Western European letters. Anything else is spelled out where it can be, and
otherwise refused: a note with a symbol quietly missing is worse than one that didn't save.
"""
from __future__ import annotations

import textwrap
import unicodedata

_SPELLED = {"≥": ">=", "≤": "<=", "→": "->", "←": "<-", "≈": "~", "≠": "not equal to ", "−": "-", "✓": "yes", "\t": "    ",
            "\u00a0": " ", "\u202f": " ", "\u2011": "-", "°": "°", "µ": "µ", "μ": "µ", "½": "1/2", "↑": "raised ", "↓": "lowered "}
_WIDE, _TALL, _LEADING = 92, 46, 15


class CannotPrint(ValueError):
    """The text has letters these fonts don't have."""


def _printable(text: str) -> str:
    out = "".join(_SPELLED.get(ch, ch) for ch in unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n")))
    try:
        out.encode("cp1252")
    except UnicodeEncodeError as e:
        raise CannotPrint(out[e.start]) from e
    return out


def _escaped(line: str) -> bytes:
    return line.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def make(title: str, text: str) -> bytes:
    lines: list[str] = []
    for paragraph in _printable(text).split("\n"):
        lines += textwrap.wrap(paragraph, _WIDE, drop_whitespace=True) or [""]
    pages = [lines[i:i + _TALL] for i in range(0, len(lines), _TALL)] or [[""]]
    heading = _printable(title)

    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(pages), b" ".join(b"%d 0 R" % (5 + 2 * i) for i in range(len(pages)))),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    ]
    for i, page in enumerate(pages):
        body = b"BT /B 13 Tf 56 742 Td (%s) Tj ET\n" % _escaped(heading if len(pages) == 1 else f"{heading}, page {i + 1} of {len(pages)}")
        body += b"BT /R 11 Tf %d TL 56 716 Td\n" % _LEADING + b"".join(b"(%s) Tj T*\n" % _escaped(line) for line in page) + b"ET"
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents %d 0 R "
                       b"/Resources << /Font << /R 3 0 R /B 4 0 R >> >> >>" % (6 + 2 * i))
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))

    out, at = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        at.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    table = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + b"".join(b"%010d 00000 n \n" % n for n in at)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, table)
