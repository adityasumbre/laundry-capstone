"""Bill creation with PDF receipt and automatic WhatsApp delivery."""
import os
import queue
import threading

import customtkinter as ctk
from datetime import date

from ui import (card, label, button, badge, entry, option, Modal, LabeledEntry,
                LabeledOption, confirm_dialog, BG, CARD, BORDER, PRIMARY, TEXT,
                TEXT_MUTED)
from database import fmt_date, is_iso_date, is_month, today_iso
from pages.common import open_service_form, page_header
import invoice_pdf
from invoice_pdf import PdfGenerationError, build_caption, generate_invoice_pdf
import whatsapp_share
import whatsapp_web
from whatsapp_service import WhatsAppValidationError, normalize_mobile
import label_print
from label_print import LabelPrintError, generate_cloth_labels_pdf

CLOTH_TYPES = ["Shirt", "Pant", "Trouser", "Kurta", "Saree", "Blouse", "Towel",
               "Bed Sheet", "Pillow Cover", "Dupatta", "Jacket", "Coat", "Other"]
SERVICES = ["Wash & Press", "Dry Clean & Press", "Only Wash"]
METHODS = ["Cash", "UPI", "Bank Transfer", "Other"]

STEP_STYLES = {
    "pending": ("#f1f5f9", "#64748b", "•"),
    "active": ("#e0e7ff", "#4338ca", "…"),
    "done": ("#dcfce7", "#16a34a", "✓"),
    "error": ("#fee2e2", "#dc2626", "✕"),
}


# ------------------------------------------------------------ bill rules
# Kept as plain functions so the money rules can be tested without a window.
def bill_money_error(items, discount, paid):
    """Return a human-readable problem with this bill's money, or ``None``.

    Guards the three ways a bill used to corrupt the books: a negative
    discount inflating the total, a discount larger than the subtotal and a
    payment larger than the bill itself.
    """
    subtotal = sum(qty * rate for _, _, qty, rate in items)
    if discount < 0 or paid < 0:
        return "Discount and Paid cannot be negative"
    if discount > subtotal:
        return (f"Discount {discount:,.2f} is more than the subtotal "
                f"{subtotal:,.2f}")
    if paid > subtotal - discount + 0.009:
        return (f"Paid {paid:,.2f} is more than the bill total "
                f"{subtotal - discount:,.2f}. Record the extra as a separate "
                f"payment or correct the amount.")
    return None


def bill_date_error(bdate, is_hotel=False, month=""):
    """Return a problem with the bill's date/billing month, or ``None``.

    A free-text date silently drops the bill out of every monthly report, so
    only ISO ``YYYY-MM-DD`` (and ``YYYY-MM`` for the hotel billing month) is
    accepted.
    """
    if not is_iso_date(bdate):
        return "Bill date must be in YYYY-MM-DD format (e.g. 2026-10-18)"
    if is_hotel and not is_month(month):
        return "Billing month must be in YYYY-MM format (e.g. 2026-10)"
    return None


# ----------------------------------------------------------------- UI helpers
def run_async(app, job, on_step, on_done):
    """Run ``job`` (a list of zero-argument callables) off the UI thread.

    CustomTkinter is not thread-safe, so the worker only pushes messages onto a
    queue and a main-loop poller applies them. ``on_step(index, state)`` and
    ``on_done(ok, out, error)`` are always invoked on the Tk main thread.
    """
    q = queue.Queue()
    ctx = {"index": 0, "out": {}}

    def worker():
        try:
            for i, fn in enumerate(job):
                ctx["index"] = i
                q.put(("step", i, "active"))
                fn(ctx["out"])
                q.put(("step", i, "done"))
            q.put(("done", True, None))
        except BaseException as e:  # surfaced in the UI, never swallowed
            q.put(("step", ctx["index"], "error"))
            q.put(("done", False, e))

    threading.Thread(target=worker, daemon=True).start()

    def poll():
        try:
            while True:
                msg = q.get_nowait()
                if msg[0] == "step":
                    on_step(msg[1], msg[2])
                else:
                    on_step(ctx["index"], "done" if msg[1] else "error")
                    on_done(msg[1], ctx["out"], msg[2], ctx["index"])
                    return
        except queue.Empty:
            pass
        app.root.after(70, poll)

    app.root.after(70, poll)


class ProgressModal(ctk.CTkToplevel):
    """Step-by-step status dialog for Save & Print / Save & WhatsApp.

    Cannot be cancelled while work is running, which is what keeps repeated
    clicks from creating duplicate orders.
    """

    def __init__(self, master, title, steps):
        super().__init__(master)
        self.title(title)
        self.resizable(False, False)
        self.configure(fg_color=BG)
        self.transient(master)
        # X is ignored while the job runs (it prevents duplicate orders), but
        # must work once the result is shown — otherwise the window looks stuck.
        self._can_close = False
        self.protocol("WM_DELETE_WINDOW", self._noop)
        self._closed = False
        self._rows = []
        self._actions = []
        self._built = False

        head = ctk.CTkFrame(self, fg_color=CARD, height=52, corner_radius=0)
        head.pack(fill="x", side="top")
        head.pack_propagate(False)
        label(head, title, size=15, bold=True).pack(side="left", padx=18)

        body = ctk.CTkFrame(self, fg_color=BG)
        body.pack(fill="both", expand=True, padx=18, pady=(18, 8))
        for text in steps:
            row = ctk.CTkFrame(body, fg_color="transparent")
            row.pack(fill="x", pady=5)
            icon = ctk.CTkLabel(row, text="•", font=("Segoe UI Bold", 15), width=24,
                                text_color=TEXT_MUTED)
            icon.pack(side="left")
            lbl = ctk.CTkLabel(row, text=text, font=("Segoe UI", 13.5),
                               text_color=TEXT_MUTED, anchor="w")
            lbl.pack(side="left", fill="x", expand=True)
            self._rows.append((icon, lbl, row))

        self.status = label(body, "Please wait…", size=12, color=TEXT_MUTED,
                            anchor="w", justify="left", wraplength=420)
        self.status.pack(fill="x", pady=(12, 0))

        self.bar = ctk.CTkProgressBar(body, mode="indeterminate", height=6,
                                      corner_radius=999, progress_color=PRIMARY,
                                      fg_color=BORDER)
        self.bar.pack(fill="x", pady=(14, 0))

        self.footer_area = ctk.CTkFrame(self, fg_color=CARD, height=64,
                                         corner_radius=0)
        self.footer_area.pack(fill="x", side="bottom")

        self.update_idletasks()
        self.geometry(f"490x{max(self.winfo_reqheight() + 30, 300)}")
        self.after(80, lambda: (self.grab_set(), self.focus(), self.bar.start()))

    # ------------------------------------------------------------- internals
    def _noop(self):
        if self._can_close:
            self.close()

    def _set_row(self, i, state):
        if i >= len(self._rows):
            return
        bg, fg, glyph = STEP_STYLES[state]
        icon, lbl, _ = self._rows[i]
        icon.configure(text=glyph, fg_color=bg, text_color=fg, width=26, height=26,
                       corner_radius=999)
        lbl.configure(text_color=TEXT if state in ("active", "done") else TEXT_MUTED,
                      font=("Segoe UI Semibold", 13.5) if state != "pending"
                      else ("Segoe UI", 13.5))

    def set_step(self, index, state):
        if self._closed:
            return
        self._set_row(index, state)
        if state == "active":
            self.status.configure(text="Please wait…", text_color=TEXT_MUTED)

    def _actions_row(self):
        if self._built:
            return
        self._built = True
        for w in self.footer_area.winfo_children():
            w.destroy()
        for text, kind, cmd in self._actions:
            button(self.footer_area, text, cmd, kind=kind, width=140).pack(
                side="right", padx=(8, 16), pady=14)

    def finish_success(self, headline, actions=None):
        if self._closed:
            return
        self._can_close = True
        self.bar.stop()
        self.bar.configure(mode="determinate", progress_color="#22c55e")
        self.bar.set(1)
        for i in range(len(self._rows)):
            self._set_row(i, "done")
        self.status.configure(text=headline, text_color="#15803d")
        self._actions = actions or [("Close", "primary", self.close)]
        self._actions_row()

    def finish_error(self, headline, detail, actions=None):
        if self._closed:
            return
        self._can_close = True
        self.bar.stop()
        self.bar.configure(mode="determinate", progress_color="#ef4444")
        self.bar.set(1)
        self.status.configure(text=headline, text_color="#dc2626")
        detail_lbl = label(self.footer_area.master, detail, size=11.5,
                           color=TEXT_MUTED, anchor="w", justify="left",
                           wraplength=440)
        detail_lbl.pack(fill="x", padx=18, pady=(0, 8))
        self._actions = actions or [("Close", "primary", self.close)]
        self._actions_row()

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()


def build(app, parent, btype):
    db = app.db
    is_hotel = btype == "Hotel"
    page_header(parent,
                "Create Hotel Bill" if is_hotel else "Create Regular Bill",
                "Monthly hotel billing" if is_hotel else "New customer bill",
                actions=None)
    head_badge = ctk.CTkFrame(parent, fg_color="transparent")
    badge(head_badge, "Hotel Bill" if is_hotel else "Regular Bill").pack(
        side="left", padx=20)

    wrap = ctk.CTkFrame(parent, fg_color="transparent")
    wrap.pack(fill="both", expand=True, padx=20, pady=8)

    top = card(wrap)
    top.pack(fill="x")
    grid = ctk.CTkFrame(top, fg_color="transparent")
    grid.pack(fill="x", padx=16, pady=14)
    grid.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="top")

    warn_holder = ctk.CTkFrame(top, fg_color="transparent")
    warn_holder.pack(fill="x", padx=16, pady=(0, 10))
    warn_lbl = ctk.CTkLabel(warn_holder, text="", font=("Segoe UI", 12),
                            text_color="#b45309", fg_color="#fef3c7",
                            corner_radius=8, padx=12, pady=8, anchor="w", justify="left")

    fields = {}
    if not is_hotel:
        names = [r["name"] for r in db.q("SELECT name FROM customers ORDER BY name")]
        fields["name"] = LabeledOption(grid, "Customer Name *", names or [" "], width=220)
        fields["name"].grid(row=0, column=0, sticky="ew", padx=(0, 10))
        fields["mobile"] = LabeledEntry(grid, "Mobile Number", width=220)
        fields["mobile"].grid(row=0, column=1, sticky="ew", padx=(0, 10))
        fields["find_mobile"] = LabeledEntry(grid, "Find by Mobile Number", width=220,
                                             placeholder="Type & press Enter")
        fields["find_mobile"].grid(row=0, column=2, sticky="ew", padx=(0, 10))

        def find_by_mobile(_=None):
            mob = fields["find_mobile"].get()
            r = db.q("SELECT * FROM customers WHERE mobile=?", (mob,))
            if r:
                c = dict(r[0])
                fields["name"].set(c["name"])
                fields["mobile"].set(c["mobile"])
                on_name(c["name"])
                app.toast(f"Found customer {c['name']}", "info")
            else:
                app.toast("No customer with this mobile", "error")

        fields["find_mobile"].widget.bind("<Return>", find_by_mobile)

        def on_name(name):
            r = db.q("SELECT * FROM customers WHERE name=?", (name,))
            if r:
                c = dict(r[0])
                fields["mobile"].set(c["mobile"])
                pend = sum(b["pending"] for b in db.bills() if b["name"] == name)
                if pend > 0:
                    warn_lbl.configure(
                        text=f"⚠  This customer has a pending amount of {db.money(pend)} "
                             f"from previous bills.")
                    warn_lbl.pack(fill="x")
                else:
                    warn_lbl.pack_forget()
            else:
                warn_lbl.pack_forget()

        fields["name"].widget.configure(command=on_name)
    else:
        routes = db.route_names(active_only=True)
        fields["route"] = LabeledOption(grid, "Route *", routes or [" "], width=220)
        fields["route"].grid(row=0, column=0, sticky="ew", padx=(0, 10))
        fields["name"] = LabeledOption(grid, "Search Hotel *", [" "], width=220)
        fields["name"].grid(row=0, column=1, sticky="ew", padx=(0, 10))
        fields["month"] = LabeledEntry(grid, "Billing Month *", width=220)
        fields["month"].set(date.today().strftime("%Y-%m"))
        fields["month"].grid(row=0, column=2, sticky="ew", padx=(0, 10))
        info_lbl = label(grid, "", size=12, color=TEXT_MUTED)
        info_lbl.grid(row=1, column=0, columnspan=3, sticky="w", pady=(10, 0))

        def on_route(route):
            hs = [r["name"] for r in db.q(
                "SELECT name FROM hotels WHERE route=? AND status='Active' ORDER BY name",
                (route,))]
            fields["name"].widget.configure(values=hs or [" "])
            fields["name"].set(hs[0] if hs else " ")
            on_hotel(fields["name"].widget.get())

        def on_hotel(name):
            r = db.q("SELECT * FROM hotels WHERE name=?", (name,))
            if r:
                h = dict(r[0])
                info_lbl.configure(
                    text=f"Contact: {h['contact'] or '—'}   Mobile: {h['mobile']}   "
                         f"Route: {h['route']}   Pickup: {h['pickup_days'] or '—'}")
            else:
                info_lbl.configure(text="")

        fields["route"].widget.configure(command=on_route)
        fields["name"].widget.configure(command=on_hotel)
        if routes:
            on_route(routes[0])

    fields["date"] = LabeledEntry(grid, "Bill Date", width=220)
    fields["date"].set(today_iso())
    fields["date"].grid(row=0, column=3, sticky="ew")

    # ------------------------------------------------------------- items
    items_card = card(wrap)
    items_card.pack(fill="x", pady=(10, 0))
    ih = ctk.CTkFrame(items_card, fg_color="transparent")
    ih.pack(fill="x", padx=16, pady=(12, 6))
    label(ih, "Bill Items", size=14, bold=True).pack(side="left")
    button(ih, "+ Add Cloth", lambda: add_row(), kind="secondary").pack(side="right")

    # ── Services and their fixed rates ────────────────────────────────────
    # The list comes from the database (Settings → Services & Rates) and every
    # line's rate is filled from the service's own fixed rate.
    def service_names():
        return db.service_names() or list(SERVICES)

    # Cloth types are the owner's own list (Items & Rates → Cloth Types).
    def cloth_type_names():
        return db.cloth_type_names() or list(CLOTH_TYPES)

    def service_rates():
        return db.service_rates()

    cols = ctk.CTkFrame(items_card, fg_color="transparent")
    cols.pack(fill="x", padx=16)
    for i, (t, w) in enumerate([("Cloth Type", 160), ("Service", 180), ("Qty", 70),
                                ("Rate (₹)", 90), ("Amount", 100), ("", 40)]):
        label(cols, t, size=11.5, bold=True, color=TEXT_MUTED).grid(
            row=0, column=i, sticky="w", padx=(0, 8))

    rows_holder = ctk.CTkFrame(items_card, fg_color="transparent")
    rows_holder.pack(fill="x", padx=16, pady=(4, 12))
    item_rows = []

    summary = {}

    def apply_service_rate(row, name=None):
        """Fill the line's rate from the service's fixed rate."""
        name = name or row["service"].get()
        rate = service_rates().get(name)
        if rate is None:
            return
        row["rate"].delete(0, "end")
        row["rate"].insert(0, f"{float(rate):g}")
        recalc()

    def recalc():
        total_qty = 0
        subtotal = 0.0
        for r in item_rows:
            try:
                q = max(int(r["qty"].get() or 0), 0)
            except ValueError:
                q = 0
            try:
                rate = max(float(r["rate"].get() or 0), 0)
            except ValueError:
                rate = 0
            amt = q * rate
            r["amount_lbl"].configure(text=f"₹{amt:,.2f}".rstrip("0").rstrip(".")
                                      if amt != int(amt) else f"₹{int(amt):,}")
            total_qty += q
            subtotal += amt
        if "clothes_lbl" not in summary:
            return
        try:
            disc = float(summary["discount"].get() or 0)
        except ValueError:
            disc = 0
        try:
            paid = float(summary["paid"].get() or 0)
        except ValueError:
            paid = 0
        grand = max(subtotal - disc, 0)
        pending = max(grand - paid, 0)
        summary["clothes_lbl"].configure(text=str(total_qty))
        summary["subtotal_lbl"].configure(text=f"₹{subtotal:,.2f}")
        summary["grand_lbl"].configure(text=f"₹{grand:,.2f}")
        summary["pending_lbl"].configure(text=f"₹{pending:,.2f}",
                                         text_color="#dc2626" if pending > 0 else "#16a34a")

    def add_row():
        idx = len(item_rows)
        rf = ctk.CTkFrame(rows_holder, fg_color="transparent")
        rf.grid(row=idx, column=0, sticky="ew", pady=3)
        rows_holder.grid_columnconfigure(0, weight=1)
        r = {}
        r["frame"] = rf
        r["cloth"] = option(rf, cloth_type_names(), width=160)
        r["cloth"].grid(row=0, column=0, padx=(0, 8))
        r["service"] = option(rf, service_names(), width=180)
        r["service"].grid(row=0, column=1, padx=(0, 8))
        r["qty"] = entry(rf, width=70)
        r["qty"].insert(0, "1")
        r["qty"].grid(row=0, column=2, padx=(0, 8))
        r["rate"] = entry(rf, width=90)
        r["rate"].grid(row=0, column=3, padx=(0, 8))
        # Picking a service fills that line's rate with its fixed rate.
        r["service"].configure(
            command=lambda choice, row=r: apply_service_rate(row, choice))
        apply_service_rate(r)
        if not r["rate"].get().strip():
            # Only possible when every service was deleted: keep the bill
            # creatable with the previous default rate.
            r["rate"].insert(0, "20")
        r["amount_lbl"] = label(rf, "₹20", size=13, bold=True)
        r["amount_lbl"].grid(row=0, column=4, sticky="w", padx=(0, 8))
        r["del_btn"] = button(rf, "✕", None, kind="danger", width=32, height=28)
        r["del_btn"].grid(row=0, column=5)

        def remove():
            if len(item_rows) <= 1:
                return
            item_rows.remove(r)
            rf.destroy()
            for i, rr in enumerate(item_rows):
                rr["frame"].grid(row=i)
            recalc()

        r["del_btn"].configure(command=remove)
        r["qty"].bind("<KeyRelease>", lambda e: recalc())
        r["rate"].bind("<KeyRelease>", lambda e: recalc())
        item_rows.append(r)
        recalc()

    def new_service():
        """Add a service without leaving the bill (Settings has the full list)."""
        def saved(service):
            options = service_names()
            for row in item_rows:
                row["service"].configure(values=options)
            # Put it on the last line so it is usable immediately.
            if item_rows:
                last = item_rows[-1]
                last["service"].set(service["name"])
                apply_service_rate(last, service["name"])
            app.toast(f"“{service['name']}” added — it is selected on the last line")

        open_service_form(app, on_saved=saved)

    add_row()

    rate_hint = ctk.CTkFrame(items_card, fg_color="transparent")
    rate_hint.pack(fill="x", padx=16, pady=(0, 10))
    label(rate_hint, "Rates come from each service's fixed rate and cloth types "
                     "come from your own list — manage both in Items & Rates.",
          size=11, color=TEXT_MUTED).pack(side="left")
    button(rate_hint, "+ New Service", new_service, kind="ghost",
           height=26).pack(side="right")

    # ----------------------------------------------------------- summary
    sc = card(wrap)
    sc.pack(fill="x", pady=(10, 0))
    label(sc, "Bill Summary", size=14, bold=True).pack(anchor="w", padx=16, pady=(12, 6))
    sg = ctk.CTkFrame(sc, fg_color="transparent")
    sg.pack(fill="x", padx=16, pady=(0, 12))
    left = ctk.CTkFrame(sg, fg_color="transparent")
    left.grid(row=0, column=0, sticky="nw")
    right = ctk.CTkFrame(sg, fg_color="transparent")
    right.grid(row=0, column=1, sticky="ne")

    summary["discount"] = LabeledEntry(left, "Discount (₹)", width=200)
    summary["discount"].pack(anchor="w", pady=4)
    summary["discount"].set("0")
    summary["discount"].widget.bind("<KeyRelease>", lambda e: recalc())
    summary["paid"] = LabeledEntry(left, "Paid (₹)", width=200)
    summary["paid"].pack(anchor="w", pady=4)
    summary["paid"].set("0")
    summary["paid"].widget.bind("<KeyRelease>", lambda e: recalc())
    summary["method"] = LabeledOption(left, "Payment Method", METHODS, width=200)
    summary["method"].pack(anchor="w", pady=4)

    bill_no = db.next_bill_no(btype)

    def kv(k, value=None):
        f = ctk.CTkFrame(right, fg_color="transparent")
        f.pack(fill="x", pady=3)
        label(f, k, size=12.5, color=TEXT_MUTED).pack(side="left")
        lbl = label(f, value or "", size=13, bold=True)
        lbl.pack(side="right", padx=(60, 0))
        return lbl

    summary["billno_lbl"] = kv("Bill No", bill_no)
    summary["clothes_lbl"] = kv("Total Clothes", "0")
    summary["subtotal_lbl"] = kv("Subtotal", "₹0")
    summary["grand_lbl"] = kv("Grand Total", "₹0")
    summary["pending_lbl"] = kv("Pending", "₹0")
    recalc()

    def reset_form():
        """Clear the form after a successful save.

        Prevents a double-click on Save from silently creating a second bill
        with the same details and a brand new bill number.
        """
        for rr in list(item_rows):
            item_rows.remove(rr)
            rr["frame"].destroy()
        add_row()
        summary["discount"].set("0")
        summary["paid"].set("0")
        summary["method"].set(METHODS[0])
        summary["billno_lbl"].configure(text=db.next_bill_no(btype))
        recalc()

    actions = ctk.CTkFrame(sc, fg_color="transparent")
    actions.pack(fill="x", padx=16, pady=(0, 14))

    def collect_items():
        items = []
        for r in item_rows:
            try:
                q = int(r["qty"].get() or 0)
            except ValueError:
                q = 0
            try:
                rate = float(r["rate"].get() or 0)
            except ValueError:
                rate = 0
            if q > 0:
                items.append((r["cloth"].get(), r["service"].get(), q, rate))
        return items

    def validate_order():
        """Validate every required field. Returns the order dict, or None."""
        name = fields["name"].get().strip()
        if not name or name == " ":
            app.toast("Please select a hotel" if is_hotel else "Please select a customer",
                      "error")
            return None
        if is_hotel:
            r = db.q("SELECT * FROM hotels WHERE name=?", (name,))
            if not r:
                app.toast("Please select a hotel on this route", "error")
                return None
            mobile = dict(r[0])["mobile"]
        else:
            r = db.q("SELECT mobile FROM customers WHERE name=?", (name,))
            mobile = r[0]["mobile"] if r else fields["mobile"].get()
        items = collect_items()
        if not items:
            app.toast("Add at least one item with quantity", "error")
            return None
        try:
            disc = float(summary["discount"].get() or 0)
            paid = float(summary["paid"].get() or 0)
        except ValueError:
            app.toast("Discount / Paid must be numbers", "error")
            return None
        bdate = fields["date"].get().strip() or today_iso()
        month = fields["month"].get().strip() if is_hotel else bdate[:7]
        for problem in (bill_date_error(bdate, is_hotel, month),
                        bill_money_error(items, disc, paid)):
            if problem:
                app.toast(problem, "error")
                return None
        return {"name": name, "mobile": (mobile or "").strip(), "items": items,
                "discount": disc, "paid": paid, "bdate": bdate, "month": month,
                "method": summary["method"].get()}

    # ------------------------------------------------------------- workflow
    busy = {"value": False}
    action_buttons = []

    def set_actions_enabled(enabled):
        for b in action_buttons:
            b.configure(state="enabled" if enabled else "disabled")

    def stage_save(out):
        bill_no = db.next_bill_no(btype)
        bill_id = db.create_bill(bill_no, order["name"], order["mobile"], btype,
                                 order["bdate"], order["month"], order["items"],
                                 order["discount"], order["paid"],
                                 order["method"], app.role)
        out["bill_no"] = bill_no
        out["bill_id"] = bill_id
        out["bill"] = db.bill(bill_id)

    def stage_pdf(out):
        out["pdf"] = generate_invoice_pdf(db, out["bill"])

    def stage_link(out):
        """Free path: no credentials and no API call, just build the link."""
        caption = build_caption(out["bill"], db.get_setting("laundry_name", "Sai Bhakti Laundry Services"),
                                db.get_setting("invoice_footer", ""))
        out["share"] = whatsapp_share.build_share(order["mobile"], out["pdf"],
                                                  caption)

    def stage_web(out):
        """WhatsApp Web: send the PDF and confirm it in the chat.

        ``WHATSAPP_WEB_SEND=preview`` switches back to attach-only. A confirmed
        delivery is recorded on the bill so it is never sent twice by accident.
        """
        caption = build_caption(out["bill"], db.get_setting("laundry_name", "Sai Bhakti Laundry Services"),
                                db.get_setting("invoice_footer", ""))
        if whatsapp_web.auto_send():
            out["web"] = whatsapp_web.send_invoice(
                order["mobile"], out["pdf"], caption, contact_name=order["name"])
            db.mark_bill_shared(out["bill_id"], out["web"].get("to", ""),
                                out["web"].get("sent_at"))
        else:
            out["web"] = whatsapp_web.attach_invoice(
                order["mobile"], out["pdf"], caption, contact_name=order["name"])

    order = {}

    def save(mode="save"):
        """mode: 'save' | 'print' (PDF) | 'whatsapp' (share the PDF)."""
        nonlocal order
        if busy["value"]:
            app.toast("Still working on the previous bill — please wait", "warning")
            return
        order = validate_order()
        if order is None:
            return

        share_mode = whatsapp_share.share_mode() if mode == "whatsapp" else ""
        # link: pre-filled chat + manual attach (free, no key)
        # web : browser automation attaches the PDF (free, unofficial, opt-in)
        free_share = share_mode == whatsapp_share.MODE_LINK
        web_share = share_mode == whatsapp_share.MODE_WEB
        if mode == "whatsapp":
            try:
                normalize_mobile(order["mobile"])
            except WhatsAppValidationError as e:
                app.toast(f"{e} Order not saved.", "error")
                return

        busy["value"] = True
        set_actions_enabled(False)
        if web_share:
            if whatsapp_web.auto_send():
                wa_title = "Save & Send on WhatsApp"
                wa_steps = ["Saving order…", "Generating PDF…",
                            "Attaching PDF…", "Sending & confirming…"]
            else:
                wa_title = "Save & Attach on WhatsApp Web"
                wa_steps = ["Saving order…", "Generating PDF…",
                            "Opening WhatsApp Web…", "Attaching PDF…"]
            wa_job = [stage_save, stage_pdf, stage_web]
        else:
            wa_title = "Save & Share on WhatsApp"
            wa_steps = ["Saving order…", "Generating PDF…",
                        "Preparing WhatsApp link…"]
            wa_job = [stage_save, stage_pdf, stage_link]

        titles = {"save": "Saving Bill", "print": "Save & Print",
                  "whatsapp": wa_title}
        # Saving always writes the bill PDF too — the two are generated together
        # and independently of the cloth label PDF.
        steps = {"save": ["Saving order…", "Generating bill PDF…"],
                 "print": ["Saving order…", "Generating PDF…"],
                 "whatsapp": wa_steps}
        job = {"save": [stage_save, stage_pdf],
               "print": [stage_save, stage_pdf],
               "whatsapp": wa_job}[mode]
        pm = ProgressModal(app.root, titles[mode], steps[mode])

        def view_pdf():
            invoice_pdf.open_pdf(out.get("pdf") or "")

        def on_done(ok, out, error, failed_index=None):
            busy["value"] = False
            set_actions_enabled(True)
            if ok and web_share:
                finish_web_share(app, pm, out)
                reset_form()
                return
            if ok and free_share:
                open_free_share(app, pm, out)
                reset_form()
                return
            actions = []
            if out.get("pdf"):
                actions.append(("View PDF", "secondary", view_pdf))

            def print_labels():
                """Cloth labels are generated on demand — never as a side effect
                of saving the bill."""
                if not out.get("bill_id"):
                    return
                cloth_codes = app.db.cloth_codes_for_bill(out["bill_id"])
                if not cloth_codes:
                    app.toast("No cloth items to print labels for", "warning")
                    return
                try:
                    path = generate_cloth_labels_pdf(
                        cloth_codes, order["name"], out["bill_no"])
                    label_print.open_pdf(path)
                    app.toast("Cloth labels ready for printing.")
                except LabelPrintError as e:
                    app.toast(f"Label printing failed: {e}", "error")

            if out.get("bill_id"):
                actions.append(("Print Cloth Labels", "secondary", print_labels))

            actions.append(("View All Bills", "secondary",
                            lambda: (pm.close(), app.navigate("all-bills"))))
            actions.append(("Close", "primary", pm.close))
            if not ok:
                report_failure(app, pm, error, out, mode, failed_index)
                return
            if mode == "print":
                invoice_pdf.open_pdf(out["pdf"])
                pm.result = {"ok": True, "stage": "PDF generation",
                             "pdf": out["pdf"], "bill_no": out["bill_no"]}
                pm.finish_success(
                    f"Invoice PDF saved as {os.path.basename(out['pdf'])}", actions)
                app.toast(f"Bill {out['bill_no']} saved and PDF generated")
            else:
                pdf_name = os.path.basename(out.get("pdf") or "")
                pm.result = {"ok": True, "stage": "Saving order",
                             "pdf": out.get("pdf"), "bill_no": out["bill_no"]}
                pm.finish_success(
                    f"Bill {out['bill_no']} saved — invoice PDF {pdf_name}", actions)
                app.toast(f"Bill {out['bill_no']} saved — PDF {pdf_name}")
            # Successful save: start a fresh entry so re-clicking cannot create a
            # duplicate bill or a second PDF.
            reset_form()

        run_async(app, job, pm.set_step, on_done)

    action_buttons.append(button(actions, "Save Bill", lambda: save(), kind="primary"))
    action_buttons[-1].pack(side="left", padx=(0, 8))
    action_buttons.append(button(actions, "Save & Print", lambda: save("print"),
                                 kind="secondary"))
    action_buttons[-1].pack(side="left", padx=(0, 8))
    action_buttons.append(button(actions, "Save & WhatsApp", lambda: save("whatsapp"),
                                 kind="secondary"))
    action_buttons[-1].pack(side="left")

    ctk.CTkFrame(parent, fg_color="transparent", height=20).pack()


STAGE_LABELS = {0: "Saving order", 1: "PDF generation", 2: "WhatsApp sending",
                3: "WhatsApp Web attachment"}


def finish_web_share(app, pm, out, close_after=False):
    """Report a delivered invoice, or an attachment waiting for Send.

    The wording follows what actually happened: a confirmed send says it was
    delivered; the attach-only mode still asks the person to press Send.
    """
    res = out.get("web") or {}
    filename = res.get("filename") or os.path.basename(out.get("pdf") or "")
    actions = []
    if out.get("pdf"):
        actions.append(("View PDF", "secondary",
                        lambda: invoice_pdf.open_pdf(out["pdf"])))
    if close_after:
        actions.append(("View All Bills", "secondary",
                        lambda: (pm.close(), app.navigate("all-bills"))))
    actions.append(("Close", "primary", pm.close))

    sent = bool(res.get("sent"))
    # Name the chat that was verified, not just the number: the owner needs to
    # see at a glance that the PDF landed on the right customer.
    who = (res.get("chat") or {}).get("header") or ""
    target = f"{who} ({res.get('to', '')})" if who else res.get("to", "")

    pm.result = {"ok": True, "stage": "WhatsApp Web delivery",
                 "to": res.get("to"), "pdf": out.get("pdf"),
                 "bill_no": out.get("bill_no"), "attached": True,
                 "sent": sent, "sent_at": res.get("sent_at")}
    if sent:
        pm.finish_success(
            f"Invoice {filename} sent to {target}\n"
            f"Delivery confirmed in the WhatsApp chat.", actions)
        app.toast(f"Invoice sent on WhatsApp to {target}", "success")
    else:
        pm.finish_success(
            f"{filename} attached for {target} — click Send in WhatsApp\n"
            f"Nothing is sent until you press Send there.", actions)
        app.toast(f"PDF attached in WhatsApp — press Send to deliver {filename}",
                  "info")


def open_free_share(app, pm, out, close_after=False):
    """Open the WhatsApp chat for a prepared free share and reveal the PDF.

    Click-to-chat cannot carry a file, so this opens the chat with the bill
    summary typed and leaves the PDF selected in the file manager. It never
    claims the invoice was delivered — the owner still attaches it.
    """
    share = out.get("share")
    bill_no = out.get("bill_no")
    if not share:
        pm.close()
        app.toast(f"Bill {bill_no} saved, but the WhatsApp link could not be "
                  f"prepared", "warning")
        return

    opened = whatsapp_share.open_chat(share.url, share.to, share.message)
    revealed = whatsapp_share.reveal_file(share.pdf)

    def reopen():
        whatsapp_share.open_chat(share.url, share.to, share.message)

    def show_pdf():
        whatsapp_share.reveal_file(share.pdf)

    actions = [("Open WhatsApp again", "secondary", reopen)]
    if revealed:
        actions.append(("Show PDF folder", "secondary", show_pdf))
    if out.get("pdf"):
        actions.append(("View PDF", "secondary",
                        lambda: invoice_pdf.open_pdf(out["pdf"])))
    if close_after:
        actions.append(("View All Bills", "secondary",
                        lambda: (pm.close(), app.navigate("all-bills"))))
    actions.append(("Close", "primary", pm.close))

    headline = (f"WhatsApp opened for {share.to}" if opened
                else f"Bill {bill_no} saved — open WhatsApp manually")
    pm.result = {"ok": True, "stage": "WhatsApp link", "to": share.to,
                 "url": share.url, "pdf": share.pdf, "bill_no": bill_no,
                 "manual_attach": True}
    pm.finish_success(headline, actions)
    app.toast(whatsapp_share.attach_hint(share.pdf),
              "info" if opened else "warning")


def report_failure(app, pm, error, out, mode, failed_index=None):
    """Explain exactly which stage failed. The saved order is never removed."""
    bill_no = out.get("bill_no")
    saved = bool(bill_no) and bool(out.get("bill"))
    stage = STAGE_LABELS.get(failed_index, "Saving order")
    if isinstance(error, PdfGenerationError):
        stage = "PDF generation"
    elif isinstance(error, whatsapp_web.WhatsAppWebError):
        stage = error.stage          # e.g. WhatsApp Web login / verification
    elif error is not None:
        stage = f"{stage} ({type(error).__name__})"
    detail = str(error) or type(error).__name__
    headline = f"Failed during: {stage}"
    if saved:
        headline += f"\nBill {bill_no} is saved and was NOT deleted."

    def retry_pdf():
        pm.close()
        try:
            path = generate_invoice_pdf(app.db, out["bill"])
        except Exception as e:
            app.toast(f"PDF generation failed: {e}", "error")
            return
        app.toast(f"Invoice PDF saved: {os.path.basename(path)}")

    def retry_whatsapp():
        pm.close()
        send_bill_to_customer(app, out["bill_id"], silent=True)

    maybe_sent = bool(getattr(error, "maybe_sent", False))
    actions = []
    if saved and out.get("bill"):
        if isinstance(error, PdfGenerationError):
            actions.append(("Retry PDF", "secondary", retry_pdf))
        # Never offer a one-click resend when Send was already pressed and only
        # the confirmation is missing: that is how a customer gets two copies.
        if mode == "whatsapp" and out.get("pdf") and not maybe_sent:
            actions.append(("Retry WhatsApp", "secondary", retry_whatsapp))
        if out.get("pdf"):
            actions.append(("View PDF", "secondary",
                            lambda: invoice_pdf.open_pdf(out["pdf"])))
    actions.append(("Close", "primary", pm.close))

    if maybe_sent:
        headline = (f"Delivery not confirmed — check the chat before retrying\n"
                    f"{headline}")

    pm.result = {"ok": False, "stage": stage, "error": detail, "bill_no": bill_no,
                 "maybe_sent": maybe_sent}
    pm.finish_error(headline, detail, actions)
    app.toast(f"{stage} failed — see details", "error")


def send_bill_to_customer(app, bill_id, bill_no=None, silent=False):
    """Generate (or reuse) the invoice PDF for a saved bill and share it.

    Used by the Save & WhatsApp button and by All Bills / Bill Details. The
    order already exists in the database at this point, so a failure here never
    discards it.
    """
    db = app.db
    bill = db.bill(bill_id)
    if not bill:
        app.toast("Bill not found", "error")
        return
    label = bill_no or bill["bill_no"]

    share_mode = whatsapp_share.share_mode()
    # WhatsApp Web automation attaches the PDF; link mode opens the chat with
    # the summary and reveals the PDF. There is no API path any more.
    if share_mode == whatsapp_share.MODE_WEB:
        return send_bill_via_web(app, bill, bill_id, label)
    return send_bill_via_link(app, bill, bill_id, label)


def send_bill_via_link(app, bill, bill_id, label):
    """Free share path for a saved bill — click-to-chat + manual attach.

    Only that customer's own bill is shared this way. The business-wide monthly
    report must never be sent to a customer: it lists every other customer's
    name, mobile and amount.
    """
    db = app.db
    sending = getattr(app, "_sending_bills", None)
    if sending is None:
        sending = app._sending_bills = set()
    if bill_id in sending:
        app.toast("This invoice is already being shared — please wait", "warning")
        return

    try:
        normalize_mobile(bill["mobile"])
    except WhatsAppValidationError as e:
        app.toast(str(e), "error")
        return

    sending.add(bill_id)
    pm = ProgressModal(app.root, "Share Invoice on WhatsApp (free)",
                       ["Preparing PDF…", "Opening WhatsApp…"])

    def stage_pdf(out):
        try:
            out["pdf"] = generate_invoice_pdf(db, bill)
        except PdfGenerationError:
            out["pdf"] = str(invoice_pdf.INVOICE_DIR /
                             invoice_pdf.safe_filename(bill["bill_no"]))
            if not os.path.isfile(out["pdf"]):
                raise

    def stage_link(out):
        caption = build_caption(bill, db.get_setting("laundry_name", "Sai Bhakti Laundry Services"),
                                db.get_setting("invoice_footer", ""))
        out["share"] = whatsapp_share.build_share(bill["mobile"], out["pdf"],
                                                  caption)

    def on_done(ok, out, error, failed_index=None):
        sending.discard(bill_id)
        if not ok:
            report_failure(app, pm, error,
                           {"bill_no": label, "bill_id": bill_id, **out},
                           "whatsapp", failed_index)
            return
        open_free_share(app, pm, out, close_after=True)

    run_async(app, [stage_pdf, stage_link], pm.set_step, on_done)


def send_bill_via_web(app, bill, bill_id, label):
    """Attach a saved bill's PDF in WhatsApp Web (unofficial, opt-in).

    Uses the same invoice PDF the app already generated and stops at the
    attachment preview so the owner can review and press Send.
    """
    db = app.db
    sending = getattr(app, "_sending_bills", None)
    if sending is None:
        sending = app._sending_bills = set()
    if bill_id in sending:
        app.toast("This invoice is already being shared — please wait", "warning")
        return

    try:
        normalize_mobile(bill["mobile"])
    except WhatsAppValidationError as e:
        app.toast(str(e), "error")
        return

    def start():
        sending.add(bill_id)
        will_send = whatsapp_web.auto_send()
        title = ("Send Invoice on WhatsApp" if will_send
                 else "Attach Invoice on WhatsApp Web")
        steps = (["Preparing PDF…", "Attaching & sending…"] if will_send
                 else ["Preparing PDF…", "Attaching in WhatsApp Web…"])
        pm = ProgressModal(app.root, title, steps)

        def stage_pdf(out):
            try:
                out["pdf"] = generate_invoice_pdf(db, bill)
            except PdfGenerationError:
                out["pdf"] = str(invoice_pdf.INVOICE_DIR /
                                 invoice_pdf.safe_filename(bill["bill_no"]))
                if not os.path.isfile(out["pdf"]):
                    raise

        def stage_web(out):
            caption = build_caption(bill, db.get_setting("laundry_name", "Sai Bhakti Laundry Services"),
                                    db.get_setting("invoice_footer", ""))
            if will_send:
                out["web"] = whatsapp_web.send_invoice(
                    bill["mobile"], out["pdf"], caption,
                    contact_name=bill.get("name"))
                db.mark_bill_shared(bill_id, out["web"].get("to", ""),
                                    out["web"].get("sent_at"))
            else:
                out["web"] = whatsapp_web.attach_invoice(
                    bill["mobile"], out["pdf"], caption,
                    contact_name=bill.get("name"))

        def on_done(ok, out, error, failed_index=None):
            sending.discard(bill_id)
            if not ok:
                report_failure(app, pm, error,
                               {"bill_no": label, "bill_id": bill_id, **out},
                               "whatsapp", failed_index)
                return
            finish_web_share(app, pm, out, close_after=True)

        run_async(app, [stage_pdf, stage_web], pm.set_step, on_done)

    # Sending the same invoice twice is a real bookkeeping problem, so a second
    # attempt on an already-delivered bill asks first.
    if bill.get("whatsapp_sent_at"):
        where = bill.get("whatsapp_sent_to") or bill.get("mobile")
        confirm_dialog(
            app.root, "Invoice already sent",
            f"Bill {label} was already sent on WhatsApp to {where} on "
            f"{bill['whatsapp_sent_at']}.\n\nSend it again?",
            start, confirm_text="Send again")
        return
    start()
