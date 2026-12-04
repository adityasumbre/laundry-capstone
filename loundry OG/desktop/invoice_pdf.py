"""Invoice / receipt PDF generation for Laundry Pro (ReportLab).

Single source of truth for bill PDFs. Every PDF is written to the ``invoices``
folder next to the app and named after the order number, e.g.
``invoices/REG-2026-0001.pdf``. The file is kept after sending so it can be
re-sent or opened later.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import datetime
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
INVOICE_DIR = APP_DIR / "invoices"
LOGO_PATH = APP_DIR / "assets" / "logo.png"

_PRIMARY = "#0284c7"
_BRAND_RED = "#b91c1c"
_BRAND_BLUE = "#0284c7"
_TEXT = "#0f172a"
_MUTED = "#64748b"
_LINE = "#e2e8f0"
_HEAD_BG = "#eff6ff"


class PdfGenerationError(Exception):
    """Raised when the receipt PDF could not be produced."""

    stage = "PDF generation"


def invoice_folder():
    """Return the invoice folder, creating it on first use."""
    try:
        INVOICE_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise PdfGenerationError(
            f"Could not create the invoice folder {INVOICE_DIR}: {e}") from e
    return INVOICE_DIR


def safe_filename(bill_no, fallback="bill"):
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(bill_no or "").strip())
    name = name.strip("-.") or fallback
    return f"{name}.pdf"


def build_caption(bill, laundry_name="Sai Bhakti Laundry Services", footer=""):
    """Plain-text WhatsApp caption placed above the PDF attachment."""
    money = lambda v: f"{float(v or 0):,.2f}"  # noqa: E731
    grand = float(bill.get("total") or 0)
    discount = float(bill.get("discount") or 0)
    subtotal = float(bill.get("subtotal") or (grand + discount))
    lines = [f"*{laundry_name}*", ""]
    lines.append(f"Bill No: {bill.get('bill_no', '')}")
    lines.append(f"Date: {bill.get('date', '')}")
    lines.append(f"Customer: {bill.get('name', '')}")
    if bill.get("type") == "Hotel":
        lines.append("Account: Hotel / Monthly Billing")
    lines.append(f"Total Clothes: {bill.get('clothes', 0)}")
    lines.append("")
    lines.append(f"Subtotal: Rs.{money(subtotal)}")
    if discount > 0:
        lines.append(f"Discount: -Rs.{money(discount)}")
    lines.append(f"Grand Total: Rs.{money(grand)}")
    lines.append(f"Paid: Rs.{money(bill.get('paid'))}")
    pending = float(bill.get("pending") or 0)
    lines.append(f"Pending: Rs.{money(pending)}" if pending > 0 else "Pending: Rs.0.00")
    if footer:
        lines.append("")
        lines.append(footer)
    lines.append("Your invoice PDF is attached.")
    return "\n".join(lines)


def generate_invoice_pdf(db, bill, folder=None):
    """Render the bill to ``<invoices>/<bill_no>.pdf`` and return the path.

    ``bill`` is a row from :meth:`database.Database.bill` or an equivalent dict.
    Raises PdfGenerationError on any failure.
    """
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER, TA_RIGHT
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle
        from reportlab.lib.units import mm
        from reportlab.platypus import (Image as RLImage, Paragraph, SimpleDocTemplate,
                                        Spacer, Table, TableStyle)
    except ImportError as e:
        raise PdfGenerationError(
            "PDF library missing. Run: pip install reportlab") from e

    if not bill:
        raise PdfGenerationError("No bill data available for the invoice.")

    folder = Path(folder) if folder else INVOICE_DIR
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise PdfGenerationError(
            f"Could not create the invoice folder {folder}: {e}") from e
    target = folder / safe_filename(bill.get("bill_no"))

    try:
        items = db.bill_items(bill["id"])
    except Exception as e:
        raise PdfGenerationError(f"Could not read bill items: {e}") from e

    laundry_name = db.get_setting("laundry_name", "Sai Bhakti Laundry Services")
    address = db.get_setting("address", "")
    mobile = db.get_setting("mobile", "")
    email = db.get_setting("email", "")
    footer = db.get_setting("invoice_footer", "")
    symbol = "Rs." if db.get_setting("currency", "INR").startswith("INR") else "$"
    is_hotel = bill.get("type") == "Hotel"
    title = "INVOICE" if not is_hotel else "MONTHLY HOTEL BILL"

    def money(v):
        return f"{symbol}{float(v or 0):,.2f}"

    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5,
                          textColor=colors.HexColor(_TEXT), leading=13)
    small = ParagraphStyle("small", parent=body, fontSize=8.5,
                           textColor=colors.HexColor(_MUTED))
    right = ParagraphStyle("right", parent=body, alignment=TA_RIGHT)
    center = ParagraphStyle("center", parent=body, alignment=TA_CENTER)

    try:
        doc = SimpleDocTemplate(
            str(target), pagesize=A4,
            leftMargin=16 * mm, rightMargin=16 * mm,
            topMargin=14 * mm, bottomMargin=14 * mm,
            title=f"{title} {bill.get('bill_no', '')}",
            author=laundry_name)
    except Exception as e:
        raise PdfGenerationError(
            f"Could not create the invoice file at {target}: {e}") from e

    story = []

    # ------------------------------------------------------------- header
    if "Sai Bhakti" in laundry_name:
        brand_name_markup = (f'<b><font color="{_BRAND_RED}" size=16>Sai Bhakti</font> '
                             f'<font color="{_BRAND_BLUE}" size=14>Laundry Services</font></b>')
    else:
        brand_name_markup = f'<b><font color="{_BRAND_BLUE}" size=16>{laundry_name}</font></b>'

    contact_parts = []
    if mobile:
        contact_parts.append(f"Phone: {mobile}")
    if email:
        contact_parts.append(f"Email: {email}")
    contact_line = "  |  ".join(contact_parts)

    brand_para = Paragraph(
        f"{brand_name_markup}"
        f"{f'<br/><font size=8 color=\"{_MUTED}\">{address}</font>' if address else ''}"
        f"{f'<br/><font size=8 color=\"{_MUTED}\">{contact_line}</font>' if contact_line else ''}",
        body)

    bill_box = Paragraph(
        f"<b><font size=15 color='{_BRAND_BLUE}'>{title}</font></b><br/>"
        f"<font size=8.5 color='{_MUTED}'>Bill No</font><br/>"
        f"<b><font size=12 color='{_TEXT}'>{bill.get('bill_no', '')}</font></b>",
        center)

    if LOGO_PATH.is_file():
        logo_img = RLImage(str(LOGO_PATH), width=24 * mm, height=26.4 * mm)
        head = Table(
            [[logo_img, brand_para, bill_box]],
            colWidths=[26 * mm, 95 * mm, 57 * mm])
    else:
        head = Table(
            [[brand_para, bill_box]],
            colWidths=[121 * mm, 57 * mm])

    head.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    story.append(head)
    story.append(Spacer(1, 6 * mm))

    meta = Table(
        [[Paragraph("Bill Date", small), Paragraph(str(bill.get("date", "")), right),
          Paragraph("Bill Type", small),
          Paragraph(str(bill.get("type", "")), right)],
         [Paragraph("Customer", small), Paragraph(str(bill.get("name", "")), right),
          Paragraph("Total Clothes", small),
          Paragraph(str(bill.get("clothes", 0)), right)],
         [Paragraph("Mobile", small), Paragraph(str(bill.get("mobile") or "-"), right),
          Paragraph("Payment Method", small),
          Paragraph(str(bill.get("payment_method", "")), right)],
         ],
        colWidths=[24 * mm, 58 * mm, 28 * mm, 68 * mm])
    meta.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.HexColor(_LINE)),
    ]))
    story.append(meta)
    story.append(Spacer(1, 5 * mm))

    # -------------------------------------------------------------- items
    data = [[Paragraph("<b>Cloth Type</b>", body), Paragraph("<b>Service</b>", body),
             Paragraph("<b>Qty</b>", right), Paragraph("<b>Rate</b>", right),
             Paragraph("<b>Amount</b>", right)]]
    for it in items:
        data.append([Paragraph(str(it.get("cloth_type") or ""), body),
                     Paragraph(str(it.get("service") or ""), body),
                     Paragraph(str(it.get("quantity") or 0), right),
                     Paragraph(money(it.get("rate")), right),
                     Paragraph(money(float(it.get("quantity") or 0) *
                                     float(it.get("rate") or 0)), right)])

    discount = float(bill.get("discount") or 0)
    grand = float(bill.get("total") or 0)
    paid = float(bill.get("paid") or 0)
    pending = float(bill.get("pending") or 0)
    subtotal = float(bill.get("subtotal", grand + discount))

    def total_row(label_text, value, muted=False):
        return [Paragraph("", body), Paragraph("", body), Paragraph("", body),
                Paragraph(f"<font color='{_MUTED}'>{label_text}</font>"
                          if muted else f"<b>{label_text}</b>", right),
                Paragraph(f"<font color='{_MUTED}'>{value}</font>"
                          if muted else f"<b>{value}</b>", right)]

    data.append(total_row("Subtotal", money(subtotal), muted=True))
    if discount > 0:
        data.append(total_row("Discount", "- " + money(discount), muted=True))
    data.append(total_row("Grand Total", money(grand)))
    data.append(total_row("Paid", money(paid)))
    data.append(total_row("Pending", money(pending),
                          muted=pending <= 0))

    tbl = Table(data, colWidths=[45 * mm, 55 * mm, 20 * mm, 28 * mm, 30 * mm],
                repeatRows=1)
    style = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(_HEAD_BG)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("LINEBELOW", (0, 0), (-1, -2), 0.4, colors.HexColor(_LINE)),
        ("LINEABOVE", (0, 1), (-1, -3), 0.6, colors.HexColor(_LINE)),
    ]
    for r in range(1, len(data) - 3):
        if r % 2 == 1:
            style.append(("BACKGROUND", (0, r), (-1, r), colors.HexColor("#f8fafc")))
    tbl.setStyle(TableStyle(style))
    story.append(tbl)
    story.append(Spacer(1, 6 * mm))

    note = footer or "Thank you for your business!"
    story.append(Paragraph(f"<font color='{_MUTED}'>{note}</font>", center))
    story.append(Spacer(1, 2 * mm))
    story.append(Paragraph(
        f"<font size=7 color='{_MUTED}'>This is a computer generated invoice from "
        f"{laundry_name}. Generated on "
        f"{datetime.now().strftime('%d %b %Y %H:%M')}.</font>", center))

    try:
        doc.build(story)
    except Exception as e:
        raise PdfGenerationError(
            f"Failed to render the invoice PDF: {e}") from e

    if not target.is_file() or target.stat().st_size == 0:
        raise PdfGenerationError(
            f"Invoice PDF was not written to {target}.")
    return str(target)


def open_pdf(path):
    """Open a generated PDF in the OS default viewer. Returns False on failure."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))  # noqa: S606
        elif sys.platform == "darwin":
            os.system(f'open "{path}"')
        else:
            os.system(f'xdg-open "{path}"')
        return True
    except Exception:
        return False