import customtkinter as ctk

from ui import (card, label, button, badge, entry, option, Table, Modal,
                LabeledEntry, LabeledOption, LabeledText, confirm_dialog,
                PRIMARY, TEXT, TEXT_MUTED)
from pages.common import page_header, section, stats_row, table_card


def _hotels_with_stats(db):
    rows = []
    for h in db.q("SELECT * FROM hotels ORDER BY name"):
        bills = [b for b in db.bills() if b["name"] == h["name"]]
        rows.append({**dict(h), "total_bills": len(bills),
                     "pending": sum(b["pending"] for b in bills)})
    return rows


def build(app, parent):
    db = app.db
    page_header(parent, "Hotels", "Hotel & bulk clients",
                actions=[("Routes", "secondary", lambda: app.navigate("hotel-routes")),
                         ("+ Add Hotel", "primary", lambda: open_form(app))])

    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(0, 10))
    se = entry(bar, placeholder_text="Search by hotel or contact...", width=300)
    se.pack(side="left")
    route_values = ["All Routes"] + db.route_names()
    rf = option(bar, route_values, width=160)
    rf.pack(side="left", padx=8)

    t = table_card(parent)

    def refresh(*_):
        for w in t.winfo_children():
            w.destroy()
        rows = []
        for h in _hotels_with_stats(db):
            if se.get() and se.get().lower() not in (h["name"] + h["contact"]).lower():
                continue
            if rf.get() != "All Routes" and h["route"] != rf.get():
                continue
            rows.append([
                h["name"], h["contact"] or "—", h["mobile"], h["route"],
                str(h["total_bills"]),
                db.money(h["pending"]) if h["pending"] > 0 else "—",
                ("badge", h["status"]),
                ("buttons", [("Edit", "secondary", lambda hid=h["id"]: open_form(app, hid), 44),
                             ("Delete", "danger", lambda hid=h["id"]: ask_delete(app, hid), 54)]),
            ])
        Table(t, [("Hotel", 170), ("Contact", 120), ("Mobile", 105), ("Route", 85),
                  ("Bills", 55), ("Pending", 90), ("Status", 78),
                  ("Actions", 80)], rows).pack(fill="x")

    se.bind("<KeyRelease>", refresh)
    rf.configure(command=refresh)
    refresh()


def ask_delete(app, hid):
    confirm_dialog(app.root, "Delete Hotel",
                   "Are you sure you want to delete this hotel?",
                   lambda: (app.db.execute("DELETE FROM hotels WHERE id=?", (hid,)),
                            app.toast("Hotel deleted"), app.navigate("hotels")))


def open_form(app, hid=None):
    db = app.db
    rec = None
    if hid:
        r = db.q("SELECT * FROM hotels WHERE id=?", (hid,))
        rec = dict(r[0]) if r else None
    m = Modal(app.root, "Edit Hotel" if rec else "Add Hotel", width=540, height=640)
    grid = ctk.CTkFrame(m.body, fg_color="transparent")
    grid.pack(fill="x", padx=20, pady=(14, 0))
    routes = db.route_names(active_only=True) or db.route_names()
    name = LabeledEntry(grid, "Hotel Name *", width=230)
    name.grid(row=0, column=0, sticky="ew", padx=(0, 10), pady=4)
    contact = LabeledEntry(grid, "Contact Person", width=230)
    contact.grid(row=0, column=1, sticky="ew", pady=4)
    mob = LabeledEntry(grid, "Mobile Number *", width=230)
    mob.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=4)
    route = LabeledOption(grid, "Route", routes or [" "], width=230)
    route.grid(row=1, column=1, sticky="ew", pady=4)
    pickup = LabeledEntry(grid, "Pickup Days (e.g. Mon, Wed, Fri)", width=230)
    pickup.grid(row=2, column=0, sticky="ew", padx=(0, 10), pady=4)
    delivery = LabeledEntry(grid, "Delivery Days", width=230)
    delivery.grid(row=2, column=1, sticky="ew", pady=4)
    grid.grid_columnconfigure((0, 1), weight=1)
    addr = LabeledEntry(m.body, "Address", width=480)
    addr.pack(anchor="w", padx=20, pady=6)
    notes = LabeledText(m.body, "Notes", width=480)
    notes.pack(anchor="w", padx=20, pady=6)
    status = LabeledOption(m.body, "Status", ["Active", "Inactive"], width=480)
    status.pack(anchor="w", padx=20, pady=6)
    if rec:
        name.set(rec["name"]); contact.set(rec["contact"]); mob.set(rec["mobile"])
        route.set(rec["route"]); pickup.set(rec["pickup_days"]); delivery.set(rec["delivery_days"])
        addr.set(rec["address"]); notes.set(rec["notes"]); status.set(rec["status"])

    def save():
        name_v = name.get().strip()
        if not name_v or not mob.get().strip():
            app.toast("Hotel name and mobile are required", "error")
            return
        vals = (name_v, contact.get(), mob.get().strip(), addr.get(), route.get(),
                pickup.get(), delivery.get(), notes.get(), status.get())
        if rec:
            # Keep existing hotel bills attached to the renamed hotel.
            if name_v != rec["name"]:
                db.rename_hotel(rec["name"], rec["mobile"], name_v)
            db.execute("UPDATE hotels SET name=?,contact=?,mobile=?,address=?,route=?,"
                       "pickup_days=?,delivery_days=?,notes=?,status=? WHERE id=?",
                       vals + (rec["id"],))
            app.toast("Hotel updated")
        else:
            db.execute("INSERT INTO hotels (name,contact,mobile,address,route,pickup_days,"
                       "delivery_days,notes,status) VALUES (?,?,?,?,?,?,?,?,?)", vals)
            app.toast("Hotel added")
        m._close()
        app.navigate("hotels")

    m.footer(ok_text="Save Hotel", on_ok=save)


# ------------------------------------------------------------------- routes
def open_route_form(app, route_id=None):
    """Add or edit a route. Saved to the database so it survives a restart."""
    db = app.db
    rec = None
    if route_id:
        rows = db.q("SELECT * FROM routes WHERE id=?", (route_id,))
        rec = dict(rows[0]) if rows else None
    m = Modal(app.root, "Edit Route" if rec else "Add Route", width=520, height=500)
    name = LabeledEntry(m.body, "Route Name *", width=440)
    name.pack(anchor="w", padx=24, pady=(16, 6))
    desc = LabeledText(m.body, "Description / Areas Covered", width=440, height=90)
    desc.pack(anchor="w", padx=24, pady=6)
    status = LabeledOption(m.body, "Status", ["Active", "Inactive"], width=440)
    status.pack(anchor="w", padx=24, pady=6)
    if rec:
        name.set(rec["name"])
        desc.set(rec["description"])
        status.set(rec["status"])
    else:
        name.set(f"Route {len(db.routes()) + 1}")

    def save():
        new_name = name.get().strip()
        if not new_name:
            app.toast("Route name is required", "error")
            return
        if len(new_name) > 60:
            app.toast("Route name must be 60 characters or fewer", "error")
            return
        others = [r for r in db.routes()
                  if r["id"] != (rec["id"] if rec else -1)]
        if any(r["name"].strip().lower() == new_name.lower() for r in others):
            app.toast("A route with this name already exists", "error")
            return
        if rec:
            ok = db.update_route(rec["id"], new_name, desc.get(), status.get())
            app.toast("Route updated" if ok else "Route could not be updated",
                      "success" if ok else "error")
        else:
            new_id = db.add_route(new_name, desc.get(), status.get())
            app.toast("Route added" if new_id else "Route already exists",
                      "success" if new_id else "error")
        m._close()
        app.navigate("hotel-routes")

    m.footer(ok_text="Save Route", on_ok=save)


def build_routes(app, parent):
    db = app.db
    page_header(parent, "Routes", "Create and manage pickup & delivery routes",
                back=("back", lambda: app.navigate("hotels")),
                actions=[("+ Add Route", "primary", lambda: open_route_form(app))])

    routes = db.routes()
    hotels = _hotels_with_stats(db)
    active = sum(1 for r in routes if r["status"] == "Active")
    assigned = sum(1 for h in hotels if h["route"])

    stats_row(parent, [
        ("Total Routes", str(len(routes)), "Configured routes", PRIMARY),
        ("Active Routes", str(active), "In service", "#22c55e"),
        ("Inactive Routes", str(len(routes) - active), "Paused", "#ef4444"),
        ("Hotels Assigned", str(assigned), "Across all routes", "#0ea5e9"),
    ])

    section(parent, "Available Routes")
    t = table_card(parent)
    rows = []
    for r in routes:
        count = db.route_hotel_count(r["name"])
        rows.append([
            r["name"],
            r["description"] or "—",
            str(count),
            ("badge", r["status"]),
            ("buttons", [("Edit", "secondary",
                          lambda rid=r["id"]: open_route_form(app, rid), 46)]),
        ])
    Table(t, [("Route", 190), ("Description", 320), ("Hotels", 70),
              ("Status", 90), ("Actions", 70)], rows).pack(fill="x")

    section(parent, "Hotels by Route")
    grid = ctk.CTkFrame(parent, fg_color="transparent")
    grid.pack(fill="x", padx=20, pady=(0, 18))
    cols = 3
    for i in range(cols):
        grid.grid_columnconfigure(i, weight=1, uniform="route")
    if not routes:
        label(grid, "No routes yet — add your first route.", color=TEXT_MUTED).grid(
            row=0, column=0, sticky="w", pady=10)
    for i, route in enumerate(routes):
        subset = [h for h in hotels if h["route"] == route["name"]]
        c = card(grid)
        c.grid(row=i // cols, column=i % cols, sticky="nsew",
               padx=(0 if i % cols == 0 else 10, 0), pady=(0, 10))
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(14, 8))
        label(head, route["name"], size=15, bold=True).pack(side="left")
        badge(head, f"{len(subset)} hotels").pack(side="right")
        for h in subset:
            hf = ctk.CTkFrame(c, fg_color="#f8fafc", corner_radius=8)
            hf.pack(fill="x", padx=14, pady=4)
            av = ctk.CTkFrame(hf, fg_color=PRIMARY, width=32, height=32, corner_radius=999)
            av.pack(side="left", padx=10, pady=8)
            av.grid_propagate(False)
            ctk.CTkLabel(av, text=h["name"][0], font=("Segoe UI Bold", 13),
                         text_color="white").place(relx=.5, rely=.5, anchor="center")
            txt = ctk.CTkFrame(hf, fg_color="transparent")
            txt.pack(side="left", padx=8)
            label(txt, h["name"], size=12.5, bold=True).pack(anchor="w")
            label(txt, f"Pickup: {h['pickup_days'] or '—'}", size=11,
                  color=TEXT_MUTED).pack(anchor="w")
            badge(hf, h["status"]).pack(side="right", padx=10)
        if not subset:
            label(c, "No hotels on this route", size=12,
                  color=TEXT_MUTED).pack(padx=16, pady=14)
        ctk.CTkFrame(c, fg_color="transparent", height=8).pack()
