"""Printable PDFs: barcode labels, member cards and receipts."""

import io
from pathlib import Path

import barcode as barcode_lib
import qrcode
from barcode.writer import ImageWriter
from fpdf import FPDF

from .errors import ShelfwiseError


def _latin(text) -> str:
    """The built-in PDF fonts are Latin-1 only; replace anything else."""
    return str(text).encode("latin-1", "replace").decode("latin-1")


def barcode_png(value: str) -> io.BytesIO:
    out = io.BytesIO()
    barcode_lib.get("code128", value, writer=ImageWriter()).write(
        out, {"write_text": False, "module_height": 9, "quiet_zone": 2, "dpi": 300}
    )
    out.seek(0)
    return out


def qr_png(value: str) -> io.BytesIO:
    out = io.BytesIO()
    qrcode.make(value, border=1).save(out, "PNG")
    out.seek(0)
    return out


def _save(pdf: FPDF, path: str | Path) -> Path:
    try:
        pdf.output(str(path))
    except OSError as exc:
        raise ShelfwiseError(f"Couldn't save the PDF (is it open?): {exc}") from None
    return Path(path)


def labels_pdf(copies: list[dict], path: str | Path) -> Path:
    """A4 sheet, 3 x 8 labels. Each item needs `barcode`, `title` and optional `shelf`."""
    if not copies:
        raise ShelfwiseError("There are no copies to print.")
    pdf = FPDF()
    pdf.set_auto_page_break(False)
    width, height = 63, 34
    for index, copy in enumerate(copies):
        slot = index % 24
        if slot == 0:
            pdf.add_page()
        x, y = 8 + (slot % 3) * (width + 2), 10 + (slot // 3) * (height + 1)
        pdf.set_draw_color(200)
        pdf.rect(x, y, width, height)
        pdf.set_font("helvetica", "B", 8)
        pdf.set_xy(x + 2, y + 2)
        pdf.cell(width - 4, 4, _latin(copy["title"])[:40], align="C")
        pdf.image(barcode_png(copy["barcode"]), x + 8, y + 7, width - 16, 18)
        pdf.set_font("helvetica", "", 8)
        pdf.set_xy(x + 2, y + 27)
        caption = "  ".join(filter(None, [copy["barcode"], copy.get("shelf")]))
        pdf.cell(width - 4, 4, _latin(caption), align="C")
    return _save(pdf, path)


def member_card_pdf(member: dict, library: str, path: str | Path) -> Path:
    pdf = FPDF(unit="mm", format=(86, 54))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_fill_color(31, 41, 82)
    pdf.rect(0, 0, 86, 14, "F")
    pdf.set_text_color(255)
    pdf.set_font("helvetica", "B", 11)
    pdf.set_xy(4, 4)
    pdf.cell(78, 6, _latin(library)[:36])
    pdf.set_text_color(20)
    pdf.set_xy(4, 19)
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(54, 6, _latin(member["full_name"])[:24])
    pdf.set_xy(4, 26)
    pdf.set_font("helvetica", "", 9)
    pdf.cell(54, 5, _latin(member["member_code"]))
    pdf.image(qr_png(member["member_code"]), 60, 17, 22, 22)
    pdf.image(barcode_png(member["member_code"]), 4, 36, 50, 14)
    return _save(pdf, path)


def receipt_pdf(title: str, library: str, lines: list[tuple[str, str]], path: str | Path) -> Path:
    pdf = FPDF(unit="mm", format=(80, 60 + 7 * len(lines)))
    pdf.set_auto_page_break(False)
    pdf.add_page()
    pdf.set_font("helvetica", "B", 12)
    pdf.cell(0, 7, _latin(library)[:34], align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("helvetica", "", 10)
    pdf.cell(0, 6, _latin(title), align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    for label, value in lines:
        pdf.set_font("helvetica", "B", 8)
        pdf.cell(20, 7, _latin(label))
        pdf.set_font("helvetica", "", 8)
        pdf.cell(0, 7, _latin(value)[:34], new_x="LMARGIN", new_y="NEXT")
    return _save(pdf, path)
