import customtkinter as ctk

from ui import (card, label, button, LabeledEntry,
                LabeledOption, LabeledText, PRIMARY, TEXT, TEXT_MUTED)
from pages.common import page_header, section
import ui


def build(app, parent):
    db = app.db
    page_header(parent, "Settings", "Application preferences")

    wrap = ctk.CTkFrame(parent, fg_color="transparent")
    wrap.pack(fill="x", padx=20, pady=(0, 20))

    fields = {}

    def block(title):
        c = card(wrap)
        c.pack(fill="x", pady=(0, 10))
        label(c, title, size=14, bold=True).pack(anchor="w", padx=16, pady=(14, 8))
        body = ctk.CTkFrame(c, fg_color="transparent")
        body.pack(fill="x", padx=16, pady=(0, 14))
        return body

    def add(parent_f, key, text, row, col, value=None, width=300):
        f = LabeledEntry(parent_f, text, width=width)
        f.set(value if value is not None else db.get_setting(key, ""))
        f.grid(row=row, column=col, sticky="ew", padx=(0, 12), pady=4)
        parent_f.grid_columnconfigure(col, weight=1)
        fields[key] = f
        return f

    # Laundry Information
    b = block("Laundry Information")
    add(b, "laundry_name", "Laundry Name", 0, 0)
    add(b, "mobile", "Mobile", 0, 1)
    add(b, "address", "Address", 1, 0)
    add(b, "email", "Email", 1, 1)

    # Billing
    b = block("Billing")
    add(b, "bill_prefix_regular", "Regular Bill Prefix", 0, 0, width=200)
    add(b, "bill_prefix_hotel", "Hotel Bill Prefix", 0, 1, width=200)
    cur = LabeledOption(b, "Currency", ["INR (₹)", "USD ($)"], width=200)
    cur.set(db.get_setting("currency", "INR (₹)"))
    cur.grid(row=1, column=0, sticky="ew", padx=(0, 12), pady=4)
    fields["currency"] = cur
    footer_ = LabeledEntry(b, "Invoice Footer", width=200)
    footer_.set(db.get_setting("invoice_footer", ""))
    footer_.grid(row=1, column=1, sticky="ew", pady=4)
    fields["invoice_footer"] = footer_

    # Items & Rates
    b = block("Items & Rates")
    label(b, "Cloth types and the fixed rate of every service now have their own "
             "owner page, so the price list can be edited without touching these "
             "settings.", size=11.5, color=TEXT_MUTED, justify="left",
          wraplength=780).pack(anchor="w", pady=(0, 8))
    button(b, "Open Items & Rates →", lambda: app.navigate("items"),
           kind="secondary", width=190).pack(anchor="w")

    # Salary & Paid Leave
    b = block("Salary & Paid Leave")
    meth = LabeledOption(b, "Salary Calculation Method",
                         ["Calendar Days", "Working Days Only", "Fixed 26 Days"], width=240)
    meth.set(db.get_setting("salary_method", "Fixed 26 Days"))
    meth.grid(row=0, column=0, sticky="ew", padx=(0, 12), pady=4)
    fields["salary_method"] = meth
    add(b, "working_days", "Working Days Per Month", 0, 1, width=240)
    add(b, "paid_leave_days", "Default Paid Leave Allowance (days/month)", 1, 0, width=240)

    # System
    b = block("System")
    dark_var = ctk.BooleanVar(value=db.get_setting("dark_mode", "0") == "1")
    dark_sw = ctk.CTkSwitch(b, text="Dark Mode", variable=dark_var,
                            font=("Segoe UI", 13), text_color=TEXT,
                            progress_color=PRIMARY)
    dark_sw.grid(row=0, column=0, sticky="w", pady=4)
    backup_var = ctk.BooleanVar(value=db.get_setting("auto_backup", "1") == "1")
    backup_sw = ctk.CTkSwitch(b, text="Auto Backup (daily copy of laundry.db)",
                              variable=backup_var, font=("Segoe UI", 13),
                              text_color=TEXT, progress_color=PRIMARY)
    backup_sw.grid(row=1, column=0, sticky="w", pady=4)

    def on_dark():
        db.set_setting("dark_mode", "1" if dark_var.get() else "0")
        ui.set_mode(dark_var.get())
        app.toast("Appearance updated — restart app for full effect", "info")

    dark_sw.configure(command=on_dark)

    bar = ctk.CTkFrame(wrap, fg_color="transparent")
    bar.pack(fill="x")

    def save():
        for key, f in fields.items():
            db.set_setting(key, f.get())
        db.set_setting("dark_mode", "1" if dark_var.get() else "0")
        db.set_setting("auto_backup", "1" if backup_var.get() else "0")
        app.toast("Settings saved")

    button(bar, "Save Changes", save, kind="primary", width=160).pack(side="right")
