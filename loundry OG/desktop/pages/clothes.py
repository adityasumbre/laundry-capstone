"""Cloth Tracking and labels view.

Tracking statuses are always shown in the fixed business priority order:

    1. Ready
    2. Received
    3. Delivered

Moving a cloth forward is a one-way flow (Received -> Ready -> Delivered).
Once a cloth is Delivered no further tracking action is offered.
"""
import customtkinter as ctk

from ui import (card, label, button, entry, option, Table, Modal, badge,
                TEXT_MUTED)
from pages.common import page_header, stats_row, table_card

# Priority order required by the business. Also the order used for the filter,
# the summary cards and the row sorting.
STATUS_PRIORITY = ["Ready", "Received", "Delivered"]
STATUS_COLORS = {
    "Delivered": "#10b981",
    "Ready": "#f59e0b",
    "Received": "#3b82f6",
}
STATUS_SUBTEXT = {
    "Delivered": "Handed over to customer",
    "Ready": "Ready for delivery",
    "Received": "Just received, not processed",
}


def status_priority(status):
    try:
        return STATUS_PRIORITY.index(status)
    except ValueError:
        return len(STATUS_PRIORITY)


def open_update(app, cloth_id):
    """Modal to inspect a cloth tracking record and move it forward."""
    cl = app.db.q("SELECT * FROM clothes WHERE id = ?", (cloth_id,))
    item = dict(cl[0]) if cl else {}
    code = item.get("code", "Tracking")
    status = item.get("status", "Received")
    m = Modal(app.root, f"Cloth: {code}", width=460, height=300)

    label(m.body, f"Cloth Code: {code}", size=13, bold=True).pack(
        anchor="w", padx=16, pady=(12, 4))
    label(m.body, f"Customer: {item.get('customer', '')}  •  Bill: "
                  f"{item.get('bill_no', '')}", size=12, color=TEXT_MUTED).pack(
        anchor="w", padx=16, pady=2)
    status_row = ctk.CTkFrame(m.body, fg_color="transparent")
    status_row.pack(anchor="w", padx=16, pady=6)
    label(status_row, "Status:", size=12, color=TEXT_MUTED).pack(side="left",
                                                                 padx=(0, 6))
    badge(status_row, status).pack(side="left")
    label(m.body, STATUS_SUBTEXT.get(status, ""), size=11.5,
          color=TEXT_MUTED).pack(anchor="w", padx=16)

    def move(new_status):
        app.db.update_cloth_status(cloth_id, new_status)
        m._close()
        app.toast(f"{code} marked as {new_status}")
        app.navigate("clothes")

    move_row = ctk.CTkFrame(m.body, fg_color="transparent")
    move_row.pack(fill="x", padx=16, pady=(10, 0))
    if status == "Delivered":
        label(move_row, "This order is delivered — no further tracking actions.",
              size=11.5, color=TEXT_MUTED).pack(anchor="w")
    elif status == "Ready":
        button(move_row, "Mark Delivered", lambda: move("Delivered"),
               kind="primary").pack(side="left")
    else:
        button(move_row, "Mark Ready", lambda: move("Ready"),
               kind="secondary").pack(side="left", padx=(0, 8))
        button(move_row, "Mark Delivered", lambda: move("Delivered"),
               kind="primary").pack(side="left")

    m.footer(ok_text="Close", on_ok=lambda: m._close())
    return m


def build(app, parent):
    db = app.db
    page_header(parent, "Cloth Tracking", "Track received, ready and delivered clothes")

    # ── Status summary (always in Ready → Received → Delivered order) ─────
    stats_holder = ctk.CTkFrame(parent, fg_color="transparent")
    stats_holder.pack(fill="x")

    ctrl = ctk.CTkFrame(parent, fg_color="transparent")
    ctrl.pack(fill="x", padx=16, pady=(0, 12))
    se = entry(ctrl, placeholder_text="Search cloth code, bill no, or customer...", width=320)
    se.pack(side="left")

    status_opt = option(ctrl, ["All"] + STATUS_PRIORITY, width=130)
    status_opt.pack(side="left", padx=12)

    legend = ctk.CTkFrame(ctrl, fg_color="transparent")
    legend.pack(side="right")
    for st in STATUS_PRIORITY:
        item = ctk.CTkFrame(legend, fg_color="transparent")
        item.pack(side="left", padx=(0, 12))
        dot = ctk.CTkFrame(item, fg_color=STATUS_COLORS[st], width=10, height=10,
                           corner_radius=5)
        dot.pack(side="left", padx=(0, 5))
        dot.pack_propagate(False)
        ctk.CTkLabel(item, text=st, font=("Segoe UI", 11.5),
                     text_color=TEXT_MUTED).pack(side="left")

    t_wrap = table_card(parent)

    def refresh(*_):
        search_term = se.get().strip().lower()
        all_items = db.clothes(search=search_term)
        counts = {st: 0 for st in STATUS_PRIORITY}
        for c in all_items:
            st = c.get("status", "Received")
            counts[st] = counts.get(st, 0) + 1

        for w in stats_holder.winfo_children():
            w.destroy()
        cards = [(st, str(counts.get(st, 0)), STATUS_SUBTEXT[st], STATUS_COLORS[st])
                 for st in STATUS_PRIORITY]
        cards.append(("Total Tracked", str(len(all_items)), "All tracking records",
                      "#6366f1"))
        stats_row(stats_holder, cards)

        for w in t_wrap.winfo_children():
            w.destroy()
        items = db.clothes(status=status_opt.get(), search=search_term)
        items.sort(key=lambda c: (status_priority(c.get("status", "Received")),
                                  c.get("code", "")))

        def update_status(cid, new_stat, code):
            db.update_cloth_status(cid, new_stat)
            app.toast(f"{code} marked as {new_stat}")
            refresh()

        rows = []
        for c in items:
            stat = c.get("status", "Received")
            actions = []
            if c.get("bill_id"):
                actions.append(("View Bill", "ghost",
                                lambda bid=c["bill_id"]: app.navigate("bill-details",
                                                                      bill_id=bid), 64))
            if stat == "Received":
                actions.append(("Mark Ready", "secondary",
                                lambda cid=c["id"], code=c["code"]:
                                update_status(cid, "Ready", code), 74))
            if stat in ("Received", "Ready"):
                actions.append(("Mark Delivered", "primary",
                                lambda cid=c["id"], code=c["code"]:
                                update_status(cid, "Delivered", code), 94))
            # Delivered orders intentionally expose no further tracking action.

            rows.append([
                c["code"],
                c["bill_no"],
                c["customer"],
                c["cloth_type"],
                ("badge", stat),
                ("buttons", actions),
            ])

        Table(t_wrap,
              [("Cloth Code", 250), ("Bill No", 105), ("Customer", 160),
               ("Cloth Type", 120), ("Status", 100), ("Actions", 250)],
              rows).pack(fill="x")

    se.bind("<KeyRelease>", refresh)
    status_opt.configure(command=refresh)
    refresh()
