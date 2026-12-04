"""Cloth label printing — generates a 2 cm wide strip for each cloth code."""
from __future__ import annotations

import os, re, sys, tempfile
from pathlib import Path

from reportlab.lib.units import cm, mm
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas as rl_canvas

APP_DIR   = Path(__file__).resolve().parent
LABEL_DIR = APP_DIR / "labels"


class LabelPrintError(Exception):
    pass


def _label_dir():
    try:
        LABEL_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise LabelPrintError(f"Cannot create label folder: {e}") from e
    return LABEL_DIR


def _safe_name(text, fallback="labels"):
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", str(text or "").strip()).strip("-.")
    return (name or fallback) + ".pdf"


def generate_cloth_labels_pdf(cloth_codes, customer_name, bill_no, folder=None):
    """
    Generate a PDF of 2 cm × 1.2 cm labels, one per cloth code.
    Each label shows only the code — nothing else.
    Labels are tiled across A4 in as many columns as fit.

    Args
    ----
    cloth_codes  : list of dicts with key 'code', OR list of plain strings
    customer_name: not printed (kept for call-site compat)
    bill_no      : used for the output filename
    folder       : optional output path

    Returns
    -------
    str – path to the generated PDF
    """
    folder = Path(folder) if folder else _label_dir()
    target = folder / _safe_name(bill_no)

    # Normalise input
    codes = [c.get("code", str(c)) if isinstance(c, dict) else str(c)
             for c in cloth_codes]
    if not codes:
        raise LabelPrintError("No cloth codes to print.")

    # ── Label geometry ──────────────────────────────────────────────────────
    STRIP_W  = 2.0 * cm        # 20 mm wide
    STRIP_H  = 1.2 * cm        # 12 mm tall
    H_PAD    = 1.2 * mm        # horizontal inner padding
    FONT     = "Helvetica-Bold"
    FONT_SZ  = 7               # pt — fits neatly in 2 cm

    page_w, page_h = A4
    cols          = max(int(page_w / STRIP_W), 1)
    rows_per_page = max(int(page_h / STRIP_H), 1)
    per_page      = cols * rows_per_page
    total_pages   = max((len(codes) + per_page - 1) // per_page, 1)

    try:
        c = rl_canvas.Canvas(str(target), pagesize=A4)
    except Exception as e:
        raise LabelPrintError(f"Cannot create PDF at {target}: {e}") from e

    try:
        for page in range(total_pages):
            page_codes = codes[page * per_page : (page + 1) * per_page]
            for idx, code in enumerate(page_codes):
                col     = idx % cols
                row_num = idx // cols
                x = col * STRIP_W
                y = page_h - (row_num + 1) * STRIP_H

                # Dashed border for easy cutting
                c.setStrokeColorRGB(0.7, 0.7, 0.7)
                c.setLineWidth(0.3)
                c.setDash(2, 2)
                c.rect(x, y, STRIP_W, STRIP_H, stroke=1, fill=0)
                c.setDash()   # reset dash

                # Code text — auto-shrink if too wide
                avail_w = STRIP_W - 2 * H_PAD
                sz = FONT_SZ
                c.setFont(FONT, sz)
                tw = c.stringWidth(code, FONT, sz)
                if tw > avail_w:
                    sz = max(4.5, sz * avail_w / tw)
                    c.setFont(FONT, sz)
                    tw = c.stringWidth(code, FONT, sz)

                tx = x + H_PAD + max((avail_w - tw) / 2, 0)
                ty = y + (STRIP_H - sz) / 2
                c.setFillColorRGB(0.05, 0.05, 0.05)
                c.drawString(tx, ty, code)

            if page < total_pages - 1:
                c.showPage()
        c.save()
    except Exception as e:
        raise LabelPrintError(f"Failed to render labels: {e}") from e

    if not target.is_file() or target.stat().st_size == 0:
        raise LabelPrintError(f"Label PDF not written to {target}.")
    return str(target)


def open_pdf(path):
    """Open the generated PDF in the system default viewer."""
    try:
        if sys.platform.startswith("win"):
            os.startfile(str(path))
        elif sys.platform == "darwin":
            os.system(f'open "{path}"')
        else:
            os.system(f'xdg-open "{path}"')
        return True
    except Exception:
        return False