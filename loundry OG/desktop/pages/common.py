"""Common page helpers — shared layout primitives."""
import customtkinter as ctk
from ui import CARD, BORDER, BORDER_LIGHT, TEXT, TEXT_MUTED, PRIMARY, card, label, button


def page_header(parent, title, subtitle="", actions=None, back=None):
    """Top header with title, optional subtitle and action buttons."""
    h = ctk.CTkFrame(parent, fg_color="transparent")
    h.pack(fill="x", padx=20, pady=(18, 12))

    left = ctk.CTkFrame(h, fg_color="transparent")
    left.pack(side="left", fill="x", expand=True)

    if back:
        row = ctk.CTkFrame(left, fg_color="transparent")
        row.pack(anchor="w")
        button(row, "← Back", back[1], kind="ghost", height=26).pack(side="left")
        label(row, title, size=19, bold=True).pack(side="left", padx=(8, 0))
    else:
        label(left, title, size=19, bold=True).pack(anchor="w")

    if subtitle:
        label(left, subtitle, size=12, color=TEXT_MUTED).pack(anchor="w", pady=(2, 0))

    if actions:
        af = ctk.CTkFrame(h, fg_color="transparent")
        af.pack(side="right")
        for text, kind, cmd in actions:
            button(af, text, cmd, kind=kind).pack(side="left", padx=(8, 0))
    return h


def stats_row(parent, cards):
    """cards: list of (title, value, sub, color). Responsive equal-width columns."""
    from ui import stat_card
    row = ctk.CTkFrame(parent, fg_color="transparent")
    row.pack(fill="x", padx=20, pady=(0, 12))

    n = len(cards)
    for i, (title, value, sub, color) in enumerate(cards):
        row.grid_columnconfigure(i, weight=1, uniform="stat")
        c = card(row)
        c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))

        bar = ctk.CTkFrame(c, fg_color=color, width=4, corner_radius=2)
        bar.grid(row=0, column=0, rowspan=3, sticky="ns", padx=(14, 0), pady=12)
        ctk.CTkLabel(c, text=title, font=("Segoe UI", 11.5), text_color=TEXT_MUTED,
                     anchor="w").grid(row=0, column=1, sticky="ew", padx=12, pady=(12, 0))
        ctk.CTkLabel(c, text=value, font=("Segoe UI Bold", 19), text_color=TEXT,
                     anchor="w").grid(row=1, column=1, sticky="ew", padx=12)
        if sub:
            ctk.CTkLabel(c, text=sub, font=("Segoe UI", 10.5), text_color=TEXT_MUTED,
                         anchor="w").grid(row=2, column=1, sticky="ew", padx=12, pady=(0, 12))
        c.grid_columnconfigure(1, weight=1)

    return row


def section(parent, title, action=None):
    s = ctk.CTkFrame(parent, fg_color="transparent")
    s.pack(fill="x", padx=20, pady=(14, 6))
    label(s, title, size=14, bold=True).pack(side="left")
    if action:
        button(s, action[0], action[1], kind="ghost", height=26).pack(side="right")
    return s


def table_card(parent):
    w = ctk.CTkFrame(parent, fg_color="transparent")
    w.pack(fill="x", padx=20, pady=(0, 14))
    return w


def divider(parent):
    ctk.CTkFrame(parent, fg_color=BORDER_LIGHT, height=1).pack(fill="x", padx=20, pady=6)


def _positive_rate(text):
    """Parse a rate typed by the owner. Returns ``(rate, error)``."""
    try:
        rate = float(str(text or "").strip() or 0)
    except (TypeError, ValueError):
        return None, "Rate must be a number"
    if rate <= 0:
        return None, "Enter a rate greater than zero"
    return rate, None


def open_service_form(app, service_id=None, on_saved=None):
    """Add or edit a service and its fixed rate.

    Used by the Billing page ("+ New Service") and by Settings → Services &
    Rates. ``on_saved(service)`` receives the saved row so the caller can put
    the service straight into a bill line.
    """
    from ui import Modal, LabeledEntry, LabeledOption
    db = app.db
    rec = db.service(service_id) if service_id else None
    m = Modal(app.root, "Edit Service" if rec else "New Service",
              width=470, height=470)

    name = LabeledEntry(m.body, "Service Name *", width=400)
    name.pack(anchor="w", padx=20, pady=(16, 6))
    rate = LabeledEntry(m.body, "Fixed Rate (₹) *", width=400)
    rate.pack(anchor="w", padx=20, pady=6)
    status = LabeledOption(m.body, "Status", ["Active", "Inactive"], width=400)
    status.pack(anchor="w", padx=20, pady=6)
    label(m.body,
          "The fixed rate is filled in automatically on every new bill line. "
          "A line's rate can still be adjusted for that bill only.",
          size=11.5, color=TEXT_MUTED, anchor="w", justify="left",
          wraplength=400).pack(anchor="w", padx=20, pady=(12, 0))

    if rec:
        name.set(rec["name"])
        rate.set(f"{float(rec['rate'] or 0):g}")
        status.set(rec["status"])

    def save():
        nm = name.get().strip()
        if not nm:
            app.toast("Service name is required", "error")
            return
        value, error = _positive_rate(rate.get())
        if error:
            app.toast(error, "error")
            return
        if rec:
            if not db.update_service(rec["id"], nm, value, status.get()):
                app.toast("Another service already uses this name", "error")
                return
            saved = db.service(rec["id"])
        else:
            new_id = db.add_service(nm, value, status.get())
            if not new_id:
                app.toast(f"A service called “{nm}” already exists", "error")
                return
            saved = db.service(new_id)
        m._close()
        app.toast(f"Service “{saved['name']}” saved at {db.money(saved['rate'])}")
        if on_saved:
            on_saved(saved)

    m.footer(ok_text="Save Service", on_ok=save)
    return m
