import customtkinter as ctk

from ui import (card, label, button, badge, entry, Table, Modal, LabeledEntry,
                LabeledOption, LabeledText, confirm_dialog,
                PRIMARY, TEXT, TEXT_MUTED)
from database import fmt_date, today_iso
from pages.common import page_header, stats_row, section, table_card


def _customers_with_stats(db):
    rows = []
    for c in db.q("SELECT * FROM customers ORDER BY name"):
        bills = [b for b in db.bills() if b["name"] == c["name"]]
        clothes = db.q1(
            "SELECT COALESCE(SUM(i.quantity),0) FROM bill_items i "
            "JOIN bills b ON b.id=i.bill_id WHERE b.name=?", (c["name"],)) or 0
        pending = sum(b["pending"] for b in bills)
        last = max([b["date"] for b in bills], default="")
        rows.append({**dict(c), "total_bills": len(bills), "total_clothes": clothes,
                     "pending": pending, "last_visit": fmt_date(last) or "—",
                     "last_visit_iso": last})
    return rows


def build(app, parent):
    db = app.db
    state = {"search": ""}

    page_header(parent, "Customers", "Manage your regular customers",
                actions=[("+ Add Customer", "primary", lambda: open_form(app))])

    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(0, 10))
    se = entry(bar, placeholder_text="Search by name or mobile...", width=300)
    se.pack(side="left")

    t = table_card(parent)

    def refresh(*_):
        state["search"] = se.get()
        for w in t.winfo_children():
            w.destroy()
        rows = []
        for c in _customers_with_stats(db):
            if state["search"] and state["search"].lower() not in (c["name"] + c["mobile"]).lower():
                continue
            rows.append([
                c["name"], c["mobile"], str(c["total_bills"]), str(c["total_clothes"]),
                db.money(c["pending"]) if c["pending"] > 0 else "—",
                c["last_visit"], ("badge", c["status"]),
                ("buttons", [("View", "ghost", lambda cid=c["id"]: app.navigate("customer-detail", customer_id=cid), 48),
                             ("Edit", "secondary", lambda cid=c["id"]: open_form(app, cid), 44),
                             ("Delete", "danger", lambda cid=c["id"]: ask_delete(app, cid), 54)]),
            ])
        Table(t, [("Customer", 170), ("Mobile", 110), ("Bills", 60),
                  ("Clothes", 70), ("Pending", 90), ("Last Visit", 100),
                  ("Status", 80), ("Actions", 115)], rows).pack(fill="x")

    se.bind("<KeyRelease>", refresh)
    refresh()


def ask_delete(app, cid):
    confirm_dialog(app.root, "Delete Customer",
                   "Are you sure you want to delete this customer? This cannot be undone.",
                   lambda: (app.db.execute("DELETE FROM customers WHERE id=?", (cid,)),
                            app.toast("Customer deleted"), app.navigate("customers")))


def open_form(app, cid=None):
    db = app.db
    rec = None
    if cid:
        r = db.q("SELECT * FROM customers WHERE id=?", (cid,))
        rec = dict(r[0]) if r else None
    m = Modal(app.root, "Edit Customer" if rec else "Add Customer", width=480, height=560)

    f = LabeledEntry(m.body, "Customer Name *", width=400)
    f.pack(anchor="w", padx=20, pady=(14, 6))
    mob = LabeledEntry(m.body, "Mobile Number *", width=400)
    mob.pack(anchor="w", padx=20, pady=6)
    addr = LabeledEntry(m.body, "Address", width=400)
    addr.pack(anchor="w", padx=20, pady=6)
    notes = LabeledText(m.body, "Notes", width=400)
    notes.pack(anchor="w", padx=20, pady=6)
    status = LabeledOption(m.body, "Status", ["Active", "Inactive"], width=400)
    status.pack(anchor="w", padx=20, pady=6)
    if rec:
        f.set(rec["name"]); mob.set(rec["mobile"]); addr.set(rec["address"])
        notes.set(rec["notes"]); status.set(rec["status"])

    def save():
        name_v = f.get().strip()
        if not name_v or not mob.get().strip():
            app.toast("Name and mobile are required", "error")
            return
        if rec:
            # Bills keep the customer name as text; without this the renamed
            # customer's history and pending amount would vanish from view.
            if name_v != rec["name"]:
                db.rename_customer(rec["name"], rec["mobile"], name_v)
            db.execute("UPDATE customers SET name=?, mobile=?, address=?, notes=?, status=? WHERE id=?",
                       (name_v, mob.get().strip(), addr.get(), notes.get(), status.get(), rec["id"]))
            app.toast("Customer updated")
        else:
            db.execute("INSERT INTO customers (name,mobile,address,notes,status) VALUES (?,?,?,?,?)",
                       (name_v, mob.get().strip(), addr.get(), notes.get(), status.get()))
            app.toast("Customer added")
        m._close()
        app.navigate("customers")

    m.footer(ok_text="Save Customer", on_ok=save)


def build_detail(app, parent, cid):
    db = app.db
    r = db.q("SELECT * FROM customers WHERE id=?", (cid,))
    if not r:
        label(parent, "Customer not found").pack(pady=40)
        return
    c = _customers_with_stats(db)
    c = next(x for x in c if x["id"] == cid)

    page_header(parent, c["name"], f"Customer since record began",
                back=("back", lambda: app.navigate("customers")))

    prof = card(parent)
    prof.pack(fill="x", padx=20, pady=(0, 10))
    row = ctk.CTkFrame(prof, fg_color="transparent")
    row.pack(fill="x", padx=16, pady=14)
    av = ctk.CTkFrame(row, fg_color=PRIMARY, width=54, height=54, corner_radius=999)
    av.pack(side="left")
    av.grid_propagate(False)
    ctk.CTkLabel(av, text=c["name"][0].upper(), font=("Segoe UI Bold", 22),
                 text_color="white").place(relx=.5, rely=.5, anchor="center")
    info = ctk.CTkFrame(row, fg_color="transparent")
    info.pack(side="left", padx=16)
    label(info, c["name"], size=17, bold=True).pack(anchor="w")
    label(info, f"📱 {c['mobile']}", size=12.5, color=TEXT_MUTED).pack(anchor="w")
    label(info, f"📍 {c['address'] or 'No address'}", size=12.5, color=TEXT_MUTED).pack(anchor="w")
    badge(row, c["status"]).pack(side="right")

    stats_row(parent, [
        ("Total Bills", str(c["total_bills"]), "", PRIMARY),
        ("Total Clothes", str(c["total_clothes"]), "", "#0ea5e9"),
        ("Total Paid", db.money(sum(b["paid"] for b in db.bills() if b["name"] == c["name"])),
         "From bill payments", "#22c55e"),
        ("Pending Amount", db.money(c["pending"]), "", "#ef4444"),
    ])

    section(parent, "Bill History")
    bills = [b for b in db.bills() if b["name"] == c["name"]]
    t = table_card(parent)
    Table(t, [("Bill No", 160), ("Clothes", 90), ("Total", 110), ("Paid", 110),
              ("Pending", 110), ("Status", 110), ("Date", 120)],
          [[b["bill_no"], str(b["clothes"]), db.money(b["total"]), db.money(b["paid"]),
            db.money(b["pending"]), ("badge", b["status"]), fmt_date(b["date"])]
           for b in bills]).pack(fill="x")
