import customtkinter as ctk

from ui import (card, label, button, badge, Table, Modal, LabeledEntry,
                LabeledOption, confirm_dialog, PRIMARY, TEXT, TEXT_MUTED)
from database import fmt_date, is_iso_date, today_iso, month_iso
from pages.common import page_header, stats_row, table_card

CATEGORIES = ["Electricity", "Water", "Detergent", "Cleaning Materials",
              "Petrol / Diesel", "Vehicle Maintenance", "Machine Repair",
              "Packaging", "Rent", "Salary", "Other"]


def build(app, parent):
    db = app.db
    page_header(parent, "Expenses", "Business expense records",
                actions=[("+ Add Expense", "primary", lambda: open_form(app))])
    rows = [dict(r) for r in db.q("SELECT * FROM expenses ORDER BY date DESC, id DESC")]
    today = today_iso()
    month = month_iso()
    stats_row(parent, [
        ("Today's Expenses", db.money(sum(e["amount"] for e in rows if e["date"] == today)),
         "Added today", "#ef4444"),
        ("This Month", db.money(sum(e["amount"] for e in rows if e["date"][:7] == month)),
         month, "#f59e0b"),
        ("Total Expenses", db.money(sum(e["amount"] for e in rows)), "All time", PRIMARY),
    ])
    t = table_card(parent)
    Table(t, [("Date", 100), ("Category", 150), ("Description", 220),
              ("Amount", 95), ("Added By", 90), ("Actions", 62)],
          [[fmt_date(e["date"]), ("badge", e["category"]), e["description"] or "—",
            db.money(e["amount"]), e["added_by"],
            ("buttons", [("Delete", "danger", lambda eid=e["id"]: ask_delete(app, eid), 54)])]
           for e in rows]).pack(fill="x")


def ask_delete(app, eid):
    confirm_dialog(app.root, "Delete Expense",
                   "Delete this expense record?",
                   lambda: (app.db.execute("DELETE FROM expenses WHERE id=?", (eid,)),
                            app.toast("Expense deleted"), app.navigate("expenses")))


def open_form(app):
    db = app.db
    m = Modal(app.root, "Add Expense", width=460, height=520)
    d = LabeledEntry(m.body, "Date (YYYY-MM-DD)", width=400)
    d.set(today_iso())
    d.pack(anchor="w", padx=20, pady=(14, 6))
    cat = LabeledOption(m.body, "Category", CATEGORIES, width=400)
    cat.pack(anchor="w", padx=20, pady=6)
    amt = LabeledEntry(m.body, "Amount (₹) *", width=400)
    amt.pack(anchor="w", padx=20, pady=6)
    desc = LabeledEntry(m.body, "Description", width=400)
    desc.pack(anchor="w", padx=20, pady=6)

    def save():
        try:
            amount = float(amt.get() or 0)
        except ValueError:
            amount = 0
        if amount <= 0:
            app.toast("Enter a valid amount", "error")
            return
        date_v = d.get().strip() or today_iso()
        if not is_iso_date(date_v):
            app.toast("Date must be in YYYY-MM-DD format (e.g. 2026-10-18)", "error")
            return
        db.execute("INSERT INTO expenses (date,category,description,amount,added_by) "
                   "VALUES (?,?,?,?,?)",
                   (date_v, cat.get(), desc.get(), amount,
                    "Owner" if app.role == "owner" else "Worker"))
        m._close()
        app.toast("Expense added")
        app.navigate("expenses")

    m.footer(ok_text="Save Expense", on_ok=save)


# Category badges use default style; map a few to colors via ui.BADGE_STYLES
from ui import BADGE_STYLES  # noqa: E402
BADGE_STYLES.update({
    "Electricity": ("#fef3c7", "#d97706"),
    "Water": ("#dbeafe", "#2563eb"),
    "Detergent": ("#e0e7ff", "#4f46e5"),
    "Cleaning Materials": ("#d1fae5", "#059669"),
    "Petrol / Diesel": ("#fee2e2", "#dc2626"),
    "Vehicle Maintenance": ("#fee2e2", "#dc2626"),
    "Machine Repair": ("#ffedd5", "#ea580c"),
    "Packaging": ("#f3e8ff", "#9333ea"),
    "Rent": ("#e0f2fe", "#0284c7"),
    "Salary": ("#dcfce7", "#16a34a"),
})
