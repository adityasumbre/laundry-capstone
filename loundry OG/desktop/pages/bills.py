"""All Bills list and Bill Detail view with cloth code display and label printing."""
import os

import customtkinter as ctk

from ui import (card, label, button, badge, entry, option, Table, Modal,
                LabeledOption, PRIMARY, TEXT, TEXT_MUTED, CARD, BORDER)
from database import fmt_date, today_iso
from pages.common import page_header, section, table_card
from pages.billing import send_bill_to_customer
import invoice_pdf
import label_print
from label_print import LabelPrintError, generate_cloth_labels_pdf


def build(app, parent):
    db = app.db
    page_header(parent, "All Bills", "Every regular & hotel bill")

    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(0, 10))
    se = entry(bar, placeholder_text="Search bill no, customer or cloth code...", width=300)
    se.pack(side="left")
    tf = option(bar, ["All", "Regular", "Hotel"], width=130)
    tf.pack(side="left", padx=8)

    t = table_card(parent)

    def refresh(*_):
        for w in t.winfo_children():
            w.destroy()
        btype = None if tf.get() == "All" else tf.get()
        search_term = se.get()
        # Search by cloth code — find matching bill_ids
        code_bill_ids = set()
        if search_term:
            for c in db.clothes(search=search_term):
                if c.get("bill_id"):
                    code_bill_ids.add(c["bill_id"])
        bills = db.bills(btype=btype, search=search_term)
        # Also include bills matched by cloth code search
        if search_term and code_bill_ids:
            bill_ids_in = {b["id"] for b in bills}
            for b in db.bills():
                if b["id"] in code_bill_ids and b["id"] not in bill_ids_in:
                    bills.append(b)
            bills.sort(key=lambda x: x["date"], reverse=True)
        rows = []
        for b in bills:
            rows.append([
                b["bill_no"], b["name"], ("badge", b["type"]), str(b["clothes"]),
                db.money(b["total"]), db.money(b["paid"]), db.money(b["pending"]),
                fmt_date(b["date"]),
                ("buttons", [
                    ("View", "ghost", lambda bid=b["id"]: app.navigate("bill-details", bill_id=bid), 46),
                    ("PDF", "secondary", lambda bno=b["bill_no"]: open_bill_pdf(app, bno), 40),
                    ("Send", "secondary", lambda bid=b["id"]: open_share(app, bid), 44),
                ]),
            ])
        Table(t, [("Bill No", 125), ("Customer / Hotel", 155), ("Type", 72),
                  ("Clothes", 65), ("Total", 85), ("Paid", 85), ("Pending", 85),
                  ("Date", 95), ("Actions", 115)], rows).pack(fill="x")

    se.bind("<KeyRelease>", refresh)
    tf.configure(command=refresh)
    refresh()


def open_share(app, bill_id):
    """Send the saved bill's invoice PDF on WhatsApp (link or Web mode)."""
    send_bill_to_customer(app, bill_id)


def open_bill_pdf(app, bill_no):
    path = str(invoice_pdf.INVOICE_DIR / invoice_pdf.safe_filename(bill_no))
    if not os.path.isfile(path):
        if not invoice_pdf.open_pdf(path):
            app.toast("PDF not found yet — save or send the bill first", "error")
        return
    invoice_pdf.open_pdf(path)


def build_detail(app, parent, bill_id):
    db = app.db
    b = db.bill(bill_id)
    if not b:
        label(parent, "Bill not found").pack(pady=40)
        return

    def refresh_page():
        for w in parent.winfo_children():
            w.destroy()
        build_detail(app, parent, bill_id)

    def do_print_labels():
        cloth_codes = db.cloth_codes_for_bill(bill_id)
        if not cloth_codes:
            app.toast("No cloth items to print labels for", "warning")
            return
        try:
            pdf_path = generate_cloth_labels_pdf(
                cloth_codes, b["name"], b["bill_no"])
            label_print.open_pdf(pdf_path)
            app.toast(f"{len(cloth_codes)} cloth labels generated.")
        except LabelPrintError as e:
            app.toast(f"Label printing failed: {e}", "error")

    page_header(parent, b["bill_no"],
                f"{fmt_date(b['date'])}  •  {b['type']} bill",
                back=("back", lambda: app.navigate("all-bills")),
                actions=[
                    ("🏷 Print Cloth Labels", "secondary", do_print_labels),
                    ("View PDF", "secondary", lambda: open_bill_pdf(app, b["bill_no"])),
                    ("Send on WhatsApp", "primary", lambda: open_share(app, bill_id)),
                ])

    # ── Customer / Bill info ──────────────────────────────────────────────
    top = card(parent)
    top.pack(fill="x", padx=20, pady=(0, 10))
    row = ctk.CTkFrame(top, fg_color="transparent")
    row.pack(fill="x", padx=16, pady=14)
    info = ctk.CTkFrame(row, fg_color="transparent")
    info.pack(side="left")
    label(info, b["name"], size=16, bold=True).pack(anchor="w")
    label(info, f"Bill No: {b['bill_no']}",
          size=13, bold=True, color=PRIMARY).pack(anchor="w", pady=(2, 0))
    label(info, f"📱 {b['mobile'] or '—'}   📅 {fmt_date(b['date'])}",
          size=12.5, color=TEXT_MUTED).pack(anchor="w")
    label(info, f"Total Qty: {b['clothes']}",
          size=12.5, color=TEXT_MUTED).pack(anchor="w")
    badges = ctk.CTkFrame(row, fg_color="transparent")
    badges.pack(side="right")
    badge(badges, b["type"]).pack(side="left", padx=4)

    # ── Items ─────────────────────────────────────────────────────────────
    section(parent, "Items")
    items = db.bill_items(bill_id)
    t = table_card(parent)
    Table(t, [("Cloth Type", 200), ("Service", 200), ("Quantity", 100),
              ("Rate", 110), ("Amount", 120)],
          [[i["cloth_type"], i["service"], str(i["quantity"]),
            db.money(i["rate"]), db.money(i["quantity"] * i["rate"])]
           for i in items]).pack(fill="x")

    # ── Cloth Codes ────────────────────────────────────────────────────────
    section(parent, "Generated Cloth Codes")
    codes_wrap = table_card(parent)
    fresh_codes = db.cloth_codes_for_bill(bill_id)
    rows = []
    for c in fresh_codes:
        rows.append([
            c["code"],
            c["cloth_type"]
        ])
    Table(codes_wrap,
          [("Cloth Code", 350), ("Cloth Type", 250)],
          rows).pack(fill="x")

    # ── Summary ───────────────────────────────────────────────────────────
    section(parent, "Summary")
    sc = card(parent)
    sc.pack(fill="x", padx=20, pady=(0, 20))
    b_fresh = db.bill(bill_id)
    sent_at = b_fresh.get("whatsapp_sent_at") or ""
    sent_to = b_fresh.get("whatsapp_sent_to") or b_fresh["mobile"]
    for k, v in [("Total Clothes", str(b_fresh["clothes"])),
                 ("Subtotal", db.money(b_fresh["total"] + b_fresh["discount"])),
                 ("Discount", db.money(b_fresh["discount"])),
                 ("Grand Total", db.money(b_fresh["total"])),
                 ("Paid", db.money(b_fresh["paid"])),
                 ("Pending", db.money(b_fresh["pending"])),
                 ("Payment Method", b_fresh["payment_method"]),
                 ("WhatsApp Invoice",
                  f"Sent {sent_at} to {sent_to}" if sent_at else "Not sent yet")]:
        f = ctk.CTkFrame(sc, fg_color="transparent")
        f.pack(fill="x", padx=16, pady=3)
        label(f, k, size=12.5, color=TEXT_MUTED).pack(side="left")
        color = TEXT
        if k == "Pending":
            color = "#dc2626" if b_fresh["pending"] > 0 else "#16a34a"
        label(f, v, size=13, bold=True, color=color).pack(side="right")
    ctk.CTkFrame(sc, fg_color="transparent", height=10).pack()
