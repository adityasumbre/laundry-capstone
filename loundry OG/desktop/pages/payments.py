import customtkinter as ctk

from ui import (card, label, button, badge, Table, Modal, LabeledEntry,
                LabeledOption, PRIMARY, TEXT, TEXT_MUTED)
from database import fmt_date, today_iso
from pages.common import page_header, stats_row, section, table_card

METHODS = ["Cash", "UPI", "Bank Transfer", "Other"]


def record_payment_modal(app, preselect_bill_id=None, on_done=None):
    db = app.db
    unpaid = [b for b in db.bills() if b["status"] != "Paid"]
    if not unpaid:
        app.toast("No pending bills 🎉", "info")
        return
    opts = [""] + [f"{b['bill_no']} — {b['name']} ({db.money(b['pending'])} pending)"
                    for b in unpaid]
    m = Modal(app.root, "Record Payment", width=480, height=560)
    sel = LabeledOption(m.body, "Bill No *", opts, width=420)
    sel.pack(anchor="w", padx=20, pady=(14, 6))
    if preselect_bill_id:
        b = db.bill(preselect_bill_id)
        if b:
            sel.set(f"{b['bill_no']} — {b['name']} ({db.money(b['pending'])} pending)")

    summary_box = ctk.CTkFrame(m.body, fg_color="#f8fafc", corner_radius=10)
    amount = LabeledEntry(m.body, "Payment Amount (₹) *", width=420)
    amount.pack(anchor="w", padx=20, pady=6)
    method = LabeledOption(m.body, "Payment Method", METHODS, width=420)
    method.pack(anchor="w", padx=20, pady=6)
    note = LabeledEntry(m.body, "Note (optional)", width=420)
    note.pack(anchor="w", padx=20, pady=6)

    def show_summary(*_):
        for w in summary_box.winfo_children():
            w.destroy()
        b = current_bill()
        if not b:
            return
        for k, v in [("Customer / Hotel", b["name"]), ("Bill Total", db.money(b["total"])),
                     ("Already Paid", db.money(b["paid"])), ("Pending", db.money(b["pending"]))]:
            f = ctk.CTkFrame(summary_box, fg_color="transparent")
            f.pack(fill="x", padx=12, pady=2)
            label(f, k, size=12, color=TEXT_MUTED).pack(side="left")
            label(f, v, size=12, bold=True).pack(side="right")
        ctk.CTkFrame(summary_box, fg_color="transparent", height=8).pack()
        if not amount.get():
            amount.set(str(int(b["pending"]) if b["pending"] == int(b["pending"]) else b["pending"]))

    def current_bill():
        s = sel.get()
        if not s:
            return None
        bill_no = s.split(" — ")[0]
        for b in unpaid:
            if b["bill_no"] == bill_no:
                return b
        return None

    sel.widget.configure(command=show_summary)
    show_summary()

    def save():
        b = current_bill()
        if not b:
            app.toast("Please select a bill", "error")
            return
        try:
            amt = float(amount.get() or 0)
        except ValueError:
            amt = 0
        if amt <= 0:
            app.toast("Enter a valid payment amount", "error")
            return
        if amt > b["pending"] + 0.009:
            app.toast(f"Amount exceeds pending ({db.money(b['pending'])})", "warning")
            return
        db.add_payment(b["id"], amt, method.get(), note.get(), app.role)
        m._close()
        app.toast(f"Payment of {db.money(amt)} recorded")
        if on_done:
            on_done()
        else:
            app.navigate(app.page)

    m.footer(ok_text="Save Payment", on_ok=save)


def build(app, parent):
    db = app.db
    page_header(parent, "Payments", "All received payments",
                actions=[("+ Record Payment", "primary",
                          lambda: record_payment_modal(app))])
    today = today_iso()
    pays = [dict(r) for r in db.q("SELECT * FROM payments ORDER BY date DESC, id DESC")]
    bills = db.bills()
    stats_row(parent, [
        ("Today's Collection", db.money(sum(p["amount"] for p in pays if p["date"] == today)),
         "Payments received today", "#22c55e"),
        ("Pending Payments", db.money(sum(b["pending"] for b in bills)),
         "Across all bills", "#ef4444"),
        ("Partial Payments", str(sum(1 for b in bills if b["status"] == "Partial")),
         "Partially paid bills", "#f59e0b"),
    ])

    t = table_card(parent)
    Table(t, [("Bill No", 130), ("Customer / Hotel", 220), ("Amount", 110),
              ("Method", 140), ("Date", 120), ("Recorded By", 120)],
          [[p["bill_no"], p["name"], db.money(p["amount"]), p["method"],
            fmt_date(p["date"]), p["recorded_by"]] for p in pays]).pack(fill="x")


def build_pending(app, parent):
    db = app.db
    page_header(parent, "Pending Bills", "Bills awaiting full payment")
    bills = db.bills()
    unpaid = [b for b in bills if b["status"] != "Paid"]
    stats_row(parent, [
        ("Regular Pending", db.money(sum(b["pending"] for b in unpaid if b["type"] == "Regular")),
         "Regular customer bills", "#6366f1"),
        ("Hotel Pending", db.money(sum(b["pending"] for b in unpaid if b["type"] == "Hotel")),
         "Hotel bills", "#8b5cf6"),
        ("Total Pending", db.money(sum(b["pending"] for b in unpaid)),
         f"{len(unpaid)} bills", "#ef4444"),
    ])
    t = table_card(parent)
    Table(t, [("Bill No", 115), ("Customer / Hotel", 160), ("Type", 70),
              ("Bill Total", 85), ("Paid", 85), ("Pending", 85),
              ("Date", 95), ("Actions", 95)],
          [[b["bill_no"], b["name"], ("badge", b["type"]), db.money(b["total"]),
            db.money(b["paid"]), db.money(b["pending"]), fmt_date(b["date"]),
            ("buttons", [("Pay", "primary", lambda bid=b["id"]: record_payment_modal(app, bid), 46),
                         ("👁", "ghost", lambda bid=b["id"]: app.navigate("bill-details", bill_id=bid))])]
           for b in unpaid]).pack(fill="x")
