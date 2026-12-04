"""Items & Rates — the owner's master list of cloth types and services.

Two lists live here:

* **Cloth Types** — what the laundry handles (Shirt, Bed Sheet, Saree ...).
  They are the choices in the "Cloth Type" dropdown on every bill line.
* **Services** — the work done (Wash & Press, Dry Clean ...) and each one's
  fixed rate, which is filled in automatically on a new bill line.

This page is owner-only (see NAV in app.py). Renaming or deleting an entry
never rewrites history: past bills and tracking records keep the text and the
rate they were saved with.
"""
import customtkinter as ctk

from ui import (card, label, button, Table, confirm_dialog, Modal,
                LabeledEntry, LabeledOption, TEXT_MUTED)
from pages.common import page_header, stats_row, open_service_form


def build(app, parent):
    db = app.db
    page_header(parent, "Items & Rates",
                "Add or edit the cloth types you wash and the services you charge for")

    stats_holder = ctk.CTkFrame(parent, fg_color="transparent")
    stats_holder.pack(fill="x")

    wrap = ctk.CTkFrame(parent, fg_color="transparent")
    wrap.pack(fill="x", padx=20, pady=(0, 20))

    def block(title, subtitle=""):
        c = card(wrap)
        c.pack(fill="x", pady=(0, 12))
        head = ctk.CTkFrame(c, fg_color="transparent")
        head.pack(fill="x", padx=16, pady=(14, 6))
        label(head, title, size=14, bold=True).pack(anchor="w")
        if subtitle:
            label(head, subtitle, size=11.5, color=TEXT_MUTED,
                  justify="left", wraplength=900).pack(anchor="w", pady=(2, 0))
        body = ctk.CTkFrame(c, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=(4, 14))
        return body

    # ── Cloth types ───────────────────────────────────────────────────────
    cloth_body = block("Cloth Types",
                       "These are the choices in the “Cloth Type” dropdown of a "
                       "new bill. Deactivate one to hide it without losing history.")
    cloth_holder = ctk.CTkFrame(cloth_body, fg_color="transparent")
    cloth_holder.pack(fill="x")

    def refresh_cloth_types():
        for w in cloth_holder.winfo_children():
            w.destroy()
        types = db.cloth_types()
        if not types:
            label(cloth_holder, "No cloth types yet — add your first one.",
                  size=12, color=TEXT_MUTED).pack(anchor="w", pady=10)
        else:
            rows = []
            for t in types:
                lines, tracked = db.cloth_type_usage(t["name"])
                rows.append([
                    t["name"],
                    f"{lines} line(s) · {tracked} tracked",
                    ("badge", t["status"]),
                    ("buttons", [
                        ("Edit", "secondary",
                         lambda tid=t["id"]: open_cloth_type_form(
                             app, tid, on_saved=refresh_all), 46),
                        ("Delete", "danger",
                         lambda tid=t["id"], nm=t["name"]: ask_delete_cloth_type(
                             app, tid, nm, on_done=refresh_all), 54),
                    ]),
                ])
            Table(cloth_holder,
                  [("Cloth Type", 190), ("Used In", 190), ("Status", 100),
                   ("Actions", 120)], rows).pack(fill="x")

    cloth_bar = ctk.CTkFrame(cloth_body, fg_color="transparent")
    cloth_bar.pack(fill="x", pady=(10, 0))
    button(cloth_bar, "+ Add Cloth Type",
           lambda: open_cloth_type_form(app, on_saved=refresh_all),
           kind="primary").pack(side="left")

    # ── Services and their fixed rates ────────────────────────────────────
    svc_body = block("Services & Fixed Rates",
                     "Each service has one fixed rate. Picking the service on a "
                     "bill line fills that rate in automatically; the line's rate "
                     "can still be adjusted for that single bill.")
    svc_holder = ctk.CTkFrame(svc_body, fg_color="transparent")
    svc_holder.pack(fill="x")

    def refresh_services():
        for w in svc_holder.winfo_children():
            w.destroy()
        services = db.services()
        if not services:
            label(svc_holder, "No services yet — add your first one.",
                  size=12, color=TEXT_MUTED).pack(anchor="w", pady=10)
        else:
            rows = []
            for s in services:
                rows.append([
                    s["name"], db.money(s["rate"]), ("badge", s["status"]),
                    ("buttons", [
                        ("Edit", "secondary",
                         lambda sid=s["id"]: open_service_form(
                             app, sid, on_saved=refresh_all), 46),
                        ("Delete", "danger",
                         lambda sid=s["id"], nm=s["name"]: ask_delete_service(
                             app, sid, nm, on_done=refresh_all), 54),
                    ]),
                ])
            Table(svc_holder,
                  [("Service", 220), ("Fixed Rate", 110), ("Status", 100),
                   ("Actions", 120)], rows).pack(fill="x")

    svc_bar = ctk.CTkFrame(svc_body, fg_color="transparent")
    svc_bar.pack(fill="x", pady=(10, 0))
    button(svc_bar, "+ Add Service",
           lambda: open_service_form(app, on_saved=refresh_all),
           kind="primary").pack(side="left")

    # ── Summary ───────────────────────────────────────────────────────────
    def refresh_stats():
        for w in stats_holder.winfo_children():
            w.destroy()
        types = db.cloth_types()
        services = db.services()
        rates = [float(s["rate"] or 0) for s in services if s["status"] == "Active"]
        avg = db.money(sum(rates) / len(rates)) if rates else "—"
        cards = [
            ("Cloth Types", str(len(types)),
             f"{sum(1 for t in types if t['status'] == 'Active')} active", "#6366f1"),
            ("Services", str(len(services)),
             f"{sum(1 for s in services if s['status'] == 'Active')} active", "#0ea5e9"),
            ("Average Rate", avg, "Across active services", "#10b981"),
        ]
        stats_row(stats_holder, cards)

    def refresh_all(*_):
        """Rebuild both tables and the summary after any add/edit/delete."""
        refresh_stats()
        refresh_cloth_types()
        refresh_services()

    refresh_all()


def open_cloth_type_form(app, cloth_type_id=None, on_saved=None):
    """Add or edit a cloth type.

    ``on_saved`` is called after saving so the caller can refresh its table.
    """
    db = app.db
    rec = db.cloth_type(cloth_type_id) if cloth_type_id else None
    m = Modal(app.root, "Edit Cloth Type" if rec else "New Cloth Type",
              width=450, height=380)

    name = LabeledEntry(m.body, "Cloth Type Name *", width=380)
    name.pack(anchor="w", padx=20, pady=(18, 8))
    status = LabeledOption(m.body, "Status", ["Active", "Inactive"], width=380)
    status.pack(anchor="w", padx=20, pady=8)
    label(m.body,
          "Active types appear in the billing dropdown. Past bills keep the "
          "name and rate they were saved with, even if this entry is renamed "
          "or removed.",
          size=11.5, color=TEXT_MUTED, anchor="w", justify="left",
          wraplength=380).pack(anchor="w", padx=20, pady=(10, 0))

    if rec:
        name.set(rec["name"])
        status.set(rec["status"])

    def save():
        nm = name.get().strip()
        if not nm:
            app.toast("Cloth type name is required", "error")
            return
        if rec:
            if not db.update_cloth_type(rec["id"], nm, status.get()):
                app.toast("Another cloth type already uses this name", "error")
                return
            saved = db.cloth_type(rec["id"])
        else:
            new_id = db.add_cloth_type(nm, status.get())
            if not new_id:
                app.toast(f"A cloth type called “{nm}” already exists", "error")
                return
            saved = db.cloth_type(new_id)
        m._close()
        app.toast(f"Cloth type “{saved['name']}” saved")
        if on_saved:
            on_saved(saved)

    m.footer(ok_text="Save", on_ok=save)
    return m


def ask_delete_cloth_type(app, cloth_type_id, name, on_done=None):
    """Remove a cloth type. Bills and tracking records keep their own text."""
    def do_delete():
        app.db.delete_cloth_type(cloth_type_id)
        app.toast(f"Cloth type “{name}” removed from the list")
        if on_done:
            on_done()
        else:
            app.navigate("items")

    lines, tracked = app.db.cloth_type_usage(name)
    used = f"\n\nIt is already used on {lines} bill line(s) and {tracked} " \
           f"tracking record(s); those keep the name “{name}”." if (lines or tracked) else ""
    confirm_dialog(app.root, "Delete Cloth Type",
                   f"Remove “{name}” from the cloth type list?{used}",
                   do_delete)


def ask_delete_service(app, service_id, name, on_done=None):
    """Remove a service from the list. Bills keep their own service and rate."""
    def do_delete():
        app.db.delete_service(service_id)
        app.toast(f"Service “{name}” removed from the list")
        if on_done:
            on_done()
        else:
            app.navigate("items")

    confirm_dialog(app.root, "Delete Service",
                   f"Remove “{name}” from the service list?\n\n"
                   f"Existing bills keep the service and rate they were saved "
                   f"with; it will simply stop appearing in the billing dropdown.",
                   do_delete)
