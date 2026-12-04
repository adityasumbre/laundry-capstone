"""Reports page — monthly reports, a 12-month financial chart and Excel export."""
import os
import threading
from datetime import date

import customtkinter as ctk

from ui import (card, label, button, entry, option, Table, grouped_bar_chart,
                PRIMARY, TEXT, TEXT_MUTED)
from database import fmt_date, month_iso
from pages.common import page_header, stats_row, table_card

MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

REVENUE_COLOR = "#22c55e"
EXPENSE_COLOR = "#ef4444"
PROFIT_COLOR = "#3b82f6"


def _month_label(ym):
    """Convert '2026-09' to 'September 2026'."""
    try:
        y, m = ym.split("-")
        return f"{MONTH_NAMES[int(m) - 1]} {y}"
    except Exception:
        return ym


def _generate_months(n=24):
    """Return list of (label, ym) for the last n months, newest first."""
    today = date.today()
    seen = set()
    out = []
    for i in range(n):
        y = today.year
        m = today.month - i
        while m <= 0:
            m += 12
            y -= 1
        ym = f"{y}-{m:02d}"
        if ym not in seen:
            seen.add(ym)
            out.append((_month_label(ym), ym))
    return out


def _export_excel(db, month_str, month_label_str, app):
    """Export monthly data (with a single Total Clothes column) and open it."""
    try:
        import openpyxl
        from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
        from openpyxl.utils import get_column_letter
    except ImportError:
        app.toast("openpyxl not installed. Run: pip install openpyxl", "error")
        return

    data = db.reports_month_data(month_str)
    if not data:
        app.toast("No data found for the selected month.", "warning")
        return

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = month_label_str[:31]

    hdr_fill = PatternFill(start_color="4F46E5", end_color="4F46E5", fill_type="solid")
    hdr_font = Font(bold=True, color="FFFFFF", size=11)
    thin = Side(style="thin", color="D1D5DB")
    cell_border = Border(left=thin, right=thin, top=thin, bottom=thin)
    alt_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
    num_align = Alignment(horizontal="right")
    center_align = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Only the combined Total Clothes count — individual cloth types are not
    # broken out in reports.
    headers = ["Bill No.", "Customer Name", "Date", "Bill Type",
               "Total Clothes", "Amount (Rs)"]
    for col_i, header in enumerate(headers, 1):
        cell = ws.cell(row=1, column=col_i, value=header)
        cell.font = hdr_font
        cell.fill = hdr_fill
        cell.alignment = center_align
        cell.border = cell_border
    ws.row_dimensions[1].height = 30

    for row_i, row in enumerate(data, 2):
        fill = alt_fill if row_i % 2 == 0 else None
        values = [row["bill_no"], row["name"], row["date"], row["type"],
                  row["total_qty"], round(row["total"], 2)]
        for col_i, val in enumerate(values, 1):
            cell = ws.cell(row=row_i, column=col_i, value=val)
            cell.border = cell_border
            if fill:
                cell.fill = fill
            if isinstance(val, (int, float)) and col_i > 4:
                cell.alignment = num_align

    summary_start = len(data) + 3
    ws.cell(row=summary_start, column=1, value="SUMMARY").font = Font(bold=True, size=12)
    items = [
        ("Total Bills", len(data)),
        ("Total Customers", len({r["name"] for r in data})),
        ("Total Clothes", sum(r["total_qty"] for r in data)),
        ("Total Amount (Rs)", round(sum(r["total"] for r in data), 2))]
    for i, (k, v) in enumerate(items):
        r = summary_start + 1 + i
        ws.cell(row=r, column=1, value=k).font = Font(bold=True)
        ws.cell(row=r, column=2, value=v)

    widths = [14, 24, 12, 10, 12, 14]
    for col_i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(col_i)].width = w

    ws.freeze_panes = "A2"

    try:
        export_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "reports")
        os.makedirs(export_dir, exist_ok=True)
        safe_name = month_label_str.replace(" ", "_")
        filepath = os.path.join(export_dir, f"Laundry_Report_{safe_name}.xlsx")
        wb.save(filepath)
    except Exception as e:
        app.toast(f"Failed to save Excel file: {e}", "error")
        return

    app.toast("Excel report downloaded successfully.")
    try:
        import sys
        if sys.platform.startswith("win"):
            os.startfile(filepath)
        elif sys.platform == "darwin":
            os.system(f'open "{filepath}"')
        else:
            os.system(f'xdg-open "{filepath}"')
    except Exception:
        pass


def build(app, parent):
    db = app.db
    page_header(parent, "Reports", "Monthly business reports & data export")

    # ── Month selection controls ──────────────────────────────────────────
    months = _generate_months(24)
    db_months = db.available_months()
    seen_yms = {ym for _, ym in months}
    for ym in db_months:
        if ym not in seen_yms:
            months.append((_month_label(ym), ym))
            seen_yms.add(ym)
    months.sort(key=lambda x: x[1], reverse=True)

    month_labels = [lbl for lbl, _ in months]
    month_map = {lbl: ym for lbl, ym in months}

    current_ym = month_iso()
    current_label = _month_label(current_ym)
    if current_label not in month_labels:
        month_labels.insert(0, current_label)
        month_map[current_label] = current_ym

    state = {"month": current_ym, "search": "", "year": date.today().year}

    ctrl = ctk.CTkFrame(parent, fg_color="transparent")
    ctrl.pack(fill="x", padx=16, pady=(0, 12))

    label(ctrl, "Select Month:", size=13, bold=True).pack(side="left", padx=(0, 8))
    month_opt = option(ctrl, month_labels, width=210)
    month_opt.set(current_label)
    month_opt.pack(side="left", padx=(0, 12))

    se = entry(ctrl, placeholder_text="Search customer name or bill no...", width=260)
    se.pack(side="left", padx=(0, 12))

    def on_export():
        lbl_str = month_opt.get()
        ym = month_map.get(lbl_str, state["month"])
        threading.Thread(
            target=_export_excel,
            args=(db, ym, lbl_str, app),
            daemon=True,
        ).start()

    button(ctrl, "⬇ Download Excel", on_export, kind="secondary").pack(side="right")

    holder = ctk.CTkFrame(parent, fg_color="transparent")
    holder.pack(fill="both", expand=True)

    def refresh(*_):
        lbl_str = month_opt.get()
        state["month"] = month_map.get(lbl_str, state["month"])
        state["search"] = se.get().strip().lower()
        for w in holder.winfo_children():
            w.destroy()
        _render(app, holder, db, state, refresh)

    month_opt.configure(command=refresh)
    se.bind("<KeyRelease>", refresh)
    _render(app, holder, db, state, refresh)


def _financial_chart(app, holder, db, state, refresh):
    """12-month Revenue / Expenses / Profit chart for the selected year."""
    section_head = ctk.CTkFrame(holder, fg_color="transparent")
    section_head.pack(fill="x", padx=16, pady=(0, 6))
    label(section_head, "Monthly Financial Performance", size=15, bold=True).pack(side="left")
    label(section_head, "Revenue, expenses and profit across all 12 months",
          size=12, color=TEXT_MUTED).pack(side="left", padx=8)

    years = db.financial_years()
    if state["year"] not in years:
        years = [state["year"]] + years
    yopt = option(section_head, [str(y) for y in years], width=110)
    yopt.set(str(state["year"]))
    yopt.pack(side="right")

    def on_year(choice):
        try:
            state["year"] = int(choice)
        except (TypeError, ValueError):
            return
        refresh()

    yopt.configure(command=on_year)

    fin = db.monthly_financials(state["year"])
    total_rev = sum(m["revenue"] for m in fin)
    total_exp = sum(m["expenses"] for m in fin)
    total_profit = sum(m["profit"] for m in fin)

    c = card(holder)
    c.pack(fill="x", padx=16, pady=(0, 14))

    totals = ctk.CTkFrame(c, fg_color="transparent")
    totals.pack(fill="x", padx=16, pady=(12, 0))
    for title, value, color in [
            (f"Revenue {state['year']}", db.money(total_rev), REVENUE_COLOR),
            (f"Expenses {state['year']}", db.money(total_exp), EXPENSE_COLOR),
            (f"Profit {state['year']}", db.money(total_profit),
             REVENUE_COLOR if total_profit >= 0 else EXPENSE_COLOR)]:
        chip = ctk.CTkFrame(totals, fg_color="#f8fafc", corner_radius=8,
                            border_width=1, border_color="#e2e8f0")
        chip.pack(side="left", padx=(0, 8))
        label(chip, title, size=11, color=TEXT_MUTED).pack(anchor="w", padx=12, pady=(6, 0))
        label(chip, value, size=14, bold=True, color=color).pack(anchor="w", padx=12,
                                                                pady=(0, 6))

    chart = grouped_bar_chart(
        c,
        [m["label"] for m in fin],
        [("Revenue", REVENUE_COLOR, [m["revenue"] for m in fin]),
         ("Expenses", EXPENSE_COLOR, [m["expenses"] for m in fin]),
         ("Profit", PROFIT_COLOR, [m["profit"] for m in fin])],
        height=250, tip_fmt=lambda v: db.money(v))
    chart.pack(fill="x", padx=12, pady=(10, 4))

    label(c, "Hover any bar to see its exact amount   •   Revenue = total value "
             "of orders billed   •   Expenses = recorded business expenses   •   "
             "Profit = Revenue − Expenses",
          size=10.5, color=TEXT_MUTED).pack(anchor="w", padx=16, pady=(0, 12))


def _render(app, holder, db, state, refresh):
    month_str = state["month"]
    month_lbl = _month_label(month_str)
    data = db.reports_month_data(month_str)

    search = state.get("search", "")
    if search:
        data = [r for r in data
                if search in r["name"].lower() or search in r["bill_no"].lower()]

    # ── Summary cards (responsive: every card stays fully visible) ────────
    total_bills = len(data)
    total_customers = len({r["name"] for r in data})
    total_clothes = sum(r["total_qty"] for r in data)
    total_amount = sum(r["total"] for r in data)

    stats_row(holder, [
        ("Total Bills", str(total_bills), month_lbl, "#6366f1"),
        ("Total Customers", str(total_customers), "Unique customers", "#0ea5e9"),
        ("Total Clothes", str(total_clothes), "All items combined", "#f59e0b"),
        ("Total Amount", db.money(total_amount), "Total billed", "#22c55e"),
    ])

    # ── 12-month financial chart ──────────────────────────────────────────
    _financial_chart(app, holder, db, state, refresh)

    # ── Section heading ───────────────────────────────────────────────────
    sec_f = ctk.CTkFrame(holder, fg_color="transparent")
    sec_f.pack(fill="x", padx=16, pady=(4, 4))
    label(sec_f, f"Bills — {month_lbl}", size=15, bold=True).pack(side="left")
    label(sec_f, f"({total_bills} bills)", size=12, color=TEXT_MUTED).pack(
        side="left", padx=8)

    # ── Bills table (Total Clothes only, no per-type columns) ─────────────
    t_wrap = ctk.CTkFrame(holder, fg_color="transparent")
    t_wrap.pack(fill="x", padx=16, pady=(0, 14))

    if not data:
        no_c = card(t_wrap)
        no_c.pack(fill="x")
        label(no_c, f"No bills found for {month_lbl}.",
              size=13, color=TEXT_MUTED).pack(pady=30)
        return

    columns = [("Bill No.", 130), ("Customer", 210), ("Date", 120), ("Type", 90),
               ("Total Clothes", 120), ("Amount", 120)]
    rows = []
    for r in data:
        rows.append([
            r["bill_no"], r["name"], fmt_date(r["date"]), r["type"],
            str(r["total_qty"]), db.money(r["total"]),
        ])

    Table(t_wrap, columns, rows).pack(fill="x")
