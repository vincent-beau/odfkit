"""Feature-rich source docs for the real-world corpus (see make_corpus.sh).

Everything here is converted to ODF by LibreOffice afterwards, so the corpus
contains real generator output. Requires python-docx + openpyxl.
"""

from __future__ import annotations

import csv
import datetime
import pathlib
import struct
import zlib

GEN = pathlib.Path(__file__).parent / "corpus" / "gen"


def tiny_png(path: pathlib.Path) -> None:
    """4x4 solid-red PNG, stdlib-only (zlib + struct)."""
    width = height = 4
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * width for _ in range(height))

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    png = b"\x89PNG\r\n\x1a\n"
    png += chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    png += chunk(b"IDAT", zlib.compress(raw))
    png += chunk(b"IEND", b"")
    path.write_bytes(png)


HTML = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>HTML Rich</title></head>
<body>
<h1>Top heading</h1>
<p>Intro paragraph with <b>bold</b>, <i>italic</i>, <s>strike</s> and
<a href="https://example.com">a link</a>.</p>
<h2>Lists</h2>
<ul>
  <li>bullet one
    <ul><li>nested bullet</li><li>nested bullet two</li></ul>
  </li>
  <li>bullet two</li>
</ul>
<ol>
  <li>first
    <ol><li>nested first</li></ol>
  </li>
  <li>second</li>
</ol>
<h2>Table</h2>
<table border="1">
  <tr><th>H1</th><th>H2</th><th>H3</th></tr>
  <tr><td>a</td><td colspan="2">wide</td></tr>
  <tr><td rowspan="2">tall</td><td>b</td><td>c</td></tr>
  <tr><td>d</td><td>e</td></tr>
</table>
<h2>Image</h2>
<p><img src="dot.png" alt="red dot"></p>
<blockquote>A quoted passage.</blockquote>
<hr>
<p>End of document.</p>
</body></html>
"""


def make_docx() -> None:
    from docx import Document
    from docx.shared import Inches, Pt

    doc = Document()
    doc.add_heading("Feature doc", level=0)
    doc.add_heading("Section one", level=1)
    p = doc.add_paragraph("Runs: ")
    p.add_run("bold").bold = True
    p.add_run(" / ")
    p.add_run("italic").italic = True
    p.add_run(" / ")
    p.add_run("strike").font.strike = True
    p.add_run(" / plain, size ")
    p.add_run("big").font.size = Pt(18)

    doc.add_heading("Lists", level=2)
    doc.add_paragraph("outer bullet", style="List Bullet")
    doc.add_paragraph("nested bullet", style="List Bullet 2")
    doc.add_paragraph("nested bullet two", style="List Bullet 2")
    doc.add_paragraph("outer bullet two", style="List Bullet")
    doc.add_paragraph("first numbered", style="List Number")
    doc.add_paragraph("nested numbered", style="List Number 2")
    doc.add_paragraph("second numbered", style="List Number")

    doc.add_heading("Table with merge", level=2)
    t = doc.add_table(rows=3, cols=3)
    t.style = "Table Grid"
    t.cell(0, 0).text = "H1"
    t.cell(0, 1).text = "H2"
    t.cell(0, 2).text = "H3"
    t.cell(1, 1).merge(t.cell(1, 2)).text = "wide merged"
    t.cell(2, 0).text = "a"
    t.cell(2, 1).text = "b"
    t.cell(2, 2).text = "c"

    doc.add_heading("Image + page break", level=2)
    doc.add_picture(str(GEN / "dot.png"), width=Inches(0.5))
    doc.add_page_break()
    doc.add_paragraph("Content after the page break.")

    section = doc.sections[0]
    section.header.paragraphs[0].text = "Running header"
    section.footer.paragraphs[0].text = "Footer text"

    doc.save(GEN / "feat.docx")


def make_xlsx() -> None:
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Numbers"
    ws.append(["item", "qty", "price", "total"])
    ws.append(["apple", 3, 1.5, "=B2*C2"])
    ws.append(["pear", 5, 2.25, "=B3*C3"])
    ws.append(["sum", "=SUM(B2:B3)", "", "=SUM(D2:D3)"])
    ws["A5"] = "percent"
    ws["B5"] = 0.125
    ws["B5"].number_format = "0.0%"
    ws["A6"] = "currency"
    ws["B6"] = 1234.5
    ws["B6"].number_format = '"€" #,##0.00'
    ws["A7"] = "date"
    ws["B7"] = datetime.datetime(2026, 12, 25)
    ws["B7"].number_format = "YYYY-MM-DD"
    ws["A8"] = "bool"
    ws["B8"] = True
    ws["A9"] = "text"
    ws["B9"] = "héllo, wörld — ünïcode ✓"
    ws["A10"] = "formula text"
    ws["B10"] = '=IF(B2>2,"big","small")'
    ws["A11"] = "empty-ish"  # no value on purpose

    ws2 = wb.create_sheet("Merged")
    ws2.append(["merged below", "", ""])
    ws2.merge_cells("A1:B1")
    ws2.append(["x", "y", "z"])
    ws2.append([1, 2, 3])

    ws3 = wb.create_sheet("Repeated")
    for i in range(1, 601):
        ws3.cell(row=i, column=1, value=i)
        ws3.cell(row=i, column=2, value=f"row {i}")

    wb.save(GEN / "feat.xlsx")


def make_csv_rtf() -> None:
    with open(GEN / "data2.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "amount", "note"])
        w.writerow(["alpha", "10", 'has "quotes", and, commas'])
        w.writerow(["beta", "20", ""])
        w.writerow(["", "30", "empty first cell"])

    # RTF stores non-ASCII as \'xx escapes (raw UTF-8 in an \ansi RTF is
    # mojibake — learned the hard way).
    rtf = (
        r"{\rtf1\ansi\ansicpg1252\deff0"
        r"{\fonttbl{\f0 Times New Roman;}}"
        r"\f0 RTF \b bold\i\i0  and \b0 underline-check\ul\ulnone  done.\par"
        r"\par"
        r"\pard\qc Centered paragraph.\par"
        r"\pard Left again, with \'e9 accents.\par}"
    )
    (GEN / "feat.rtf").write_text(rtf, encoding="ascii")


if __name__ == "__main__":
    GEN.mkdir(parents=True, exist_ok=True)
    tiny_png(GEN / "dot.png")
    (GEN / "rich2.html").write_text(HTML, encoding="utf-8")
    make_docx()
    make_xlsx()
    make_csv_rtf()
    print("sources written to", GEN)
