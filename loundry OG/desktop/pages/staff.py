import calendar
import customtkinter as ctk
from datetime import date, datetime

from ui import (card, label, button, badge, entry, option, Table, Modal,
                LabeledEntry, LabeledOption, LabeledText, confirm_dialog,
                BADGE_STYLES, HScroll, progress_row,
                PRIMARY, TEXT, TEXT_MUTED, BORDER)
from database import fmt_date, today_iso, MONTHS
from pages.common import page_header, stats_row, section, table_card

STATUS_CODES = {"Present": "P", "Absent": "A", "Paid Leave": "PL", "Unpaid Leave": "UL"}
ATT_STATUSES = list(STATUS_CODES.keys())
SALARY_TYPES = ["Monthly", "Per Day"]


def _month_choices(n=12):
    out = []
    y, m = date.today().year, date.today().month
    for _ in range(n):
        out.append(f"{y}-{m:02d}  ({MONTHS[m - 1]} {y})")
        m -= 1
        if m == 0:
            m, y = 12, y - 1
    return out


def _month_value(choice):
    return choice.split("  ")[0]


# ------------------------------------------------------------------ workers
def build_workers(app, parent):
    db = app.db
    page_header(parent, "Workers", "Staff management",
                actions=[("+ Add Worker", "primary", lambda: open_worker_form(app))])
    workers = [dict(r) for r in db.q("SELECT * FROM workers ORDER BY name")]
    t = table_card(parent)
    rows = []
    for w in workers:
        rate = f"{db.money(w['salary_rate'])}" + ("/mo" if w["salary_type"] == "Monthly" else "/day")
        actions = [("Edit", "secondary", lambda wid=w["id"]: open_worker_form(app, wid), 46)]
        if w["status"] == "Active":
            actions.append(("Deactivate", "danger", lambda wid=w["id"]: deactivate(app, wid), 92))
        rows.append([w["name"], w["mobile"] or "—", w["role"] or "—",
                     ("badge", w["salary_type"]), rate,
                     fmt_date(w["joining_date"]) or "—", ("badge", w["status"]),
                     ("buttons", actions)])
    Table(t, [("Worker", 150), ("Mobile", 105), ("Role", 95), ("Salary Type", 85),
              ("Salary Rate", 90), ("Joining Date", 90), ("Status", 75),
              ("Actions", 140)], rows).pack(fill="x")


def deactivate(app, wid):
    confirm_dialog(app.root, "Deactivate Worker",
                   "Mark this worker as inactive? They will be hidden from salary.",
                   lambda: (app.db.execute("UPDATE workers SET status='Inactive' WHERE id=?", (wid,)),
                            app.toast("Worker deactivated"), app.navigate("workers")),
                   confirm_text="Deactivate")


def open_worker_form(app, wid=None):
    db = app.db
    rec = dict(db.q("SELECT * FROM workers WHERE id=?", (wid,))[0]) if wid else None
    m = Modal(app.root, "Edit Worker" if rec else "Add Worker", width=520, height=640)
    grid = ctk.CTkFrame(m.body, fg_color="transparent")
    grid.pack(fill="x", padx=20, pady=(14, 0))
    grid.grid_columnconfigure((0, 1), weight=1)
    name = LabeledEntry(grid, "Worker Name *", width=220)
    name.grid(row=0, column=0, sticky="ew", padx=(0, 10), pady=4)
    mobile = LabeledEntry(grid, "Mobile Number", width=220)
    mobile.grid(row=0, column=1, sticky="ew", pady=4)
    role = LabeledEntry(grid, "Role (Attendant, Driver, Washer...)", width=220)
    role.grid(row=1, column=0, sticky="ew", padx=(0, 10), pady=4)
    joining = LabeledEntry(grid, "Joining Date (YYYY-MM-DD)", width=220)
    joining.grid(row=1, column=1, sticky="ew", pady=4)
    stype = LabeledOption(grid, "Salary Type *", SALARY_TYPES, width=220)
    stype.grid(row=2, column=0, sticky="ew", padx=(0, 10), pady=4)
    rate = LabeledEntry(grid, "Monthly Salary (₹)", width=220)
    rate.grid(row=2, column=1, sticky="ew", pady=4)
    status = LabeledOption(grid, "Status", ["Active", "Inactive"], width=220)
    status.grid(row=3, column=0, sticky="ew", padx=(0, 10), pady=4)
    addr = LabeledEntry(m.body, "Address", width=460)
    addr.pack(anchor="w", padx=20, pady=6)

    def sync_rate_label(t=None):
        rate.frame.winfo_children()[0].configure(
            text="Monthly Salary (₹)" if stype.get() == "Monthly" else "Daily Salary (₹)")

    stype.widget.configure(command=sync_rate_label)
    if rec:
        name.set(rec["name"]); mobile.set(rec["mobile"]); role.set(rec["role"])
        joining.set(rec["joining_date"]); stype.set(rec["salary_type"])
        rate.set(str(int(rec["salary_rate"])) if rec["salary_rate"] == int(rec["salary_rate"])
                 else str(rec["salary_rate"]))
        status.set(rec["status"]); addr.set(rec["address"])
        sync_rate_label()
    else:
        rate.set("12000")

    def save():
        if not name.get():
            app.toast("Worker name is required", "error")
            return
        try:
            r = float(rate.get() or 0)
        except ValueError:
            r = 0
        if r <= 0:
            app.toast("Enter a valid salary rate greater than zero", "error")
            return
        vals = (name.get(), role.get(), stype.get(), r, joining.get(),
                status.get(), mobile.get(), addr.get())
        if rec:
            db.execute("UPDATE workers SET name=?,role=?,salary_type=?,salary_rate=?,"
                       "joining_date=?,status=?,mobile=?,address=? WHERE id=?",
                       vals + (rec["id"],))
            app.toast("Worker updated")
        else:
            db.execute("INSERT INTO workers (name,role,salary_type,salary_rate,"
                       "joining_date,status,mobile,address) VALUES (?,?,?,?,?,?,?,?)", vals)
            app.toast("Worker added")
        m._close()
        app.navigate("workers")

    m.footer(ok_text="Save Worker", on_ok=save)


# --------------------------------------------------------------- attendance
def build_attendance(app, parent):
    db = app.db
    page_header(parent, "Attendance", "Monthly worker attendance",
                actions=[("Mark Attendance", "primary", lambda: open_mark(app, refresh))])
    workers = [dict(r) for r in db.q("SELECT * FROM workers WHERE status='Active' ORDER BY name")]

    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(0, 10))
    months = _month_choices()
    mf = option(bar, months, width=210)
    mf.pack(side="left")
    wf = option(bar, ["All Workers"] + [w["name"] for w in workers], width=200)
    wf.pack(side="left", padx=8)

    grid_holder = ctk.CTkFrame(parent, fg_color="transparent")
    grid_holder.pack(fill="x", padx=16, pady=(0, 6))
    legend = ctk.CTkFrame(parent, fg_color="transparent")
    legend.pack(fill="x", padx=16, pady=(0, 14))

    def refresh(*_):
        for w in grid_holder.winfo_children():
            w.destroy()
        for w in legend.winfo_children():
            w.destroy()
        month = _month_value(mf.get())
        y, mo = int(month[:4]), int(month[5:7])
        dim = calendar.monthrange(y, mo)[1]
        recs = db.attendance_month(month)
        sel_worker = wf.get()
        c = card(grid_holder)
        c.pack(fill="x")
        hs = HScroll(c, bg="#ffffff")
        hs.pack(fill="x", expand=True, padx=8, pady=8)
        inner = hs.inner
        headers = ["Worker"] + [str(d) for d in range(1, dim + 1)] + ["P", "A", "PL"]
        widths = [100] + [24] * dim + [30, 30, 30]
        for j, h in enumerate(headers):
            inner.grid_columnconfigure(j, weight=0, minsize=widths[j])
            lbl = ctk.CTkLabel(inner, text=h, font=("Segoe UI Semibold", 10.5),
                               text_color=TEXT_MUTED, width=widths[j] - 4)
            lbl.grid(row=0, column=j, sticky="ew", padx=1, pady=(2, 6))
        row_i = 0
        for w in workers:
            if sel_worker != "All Workers" and w["name"] != sel_worker:
                continue
            row_i += 1
            nm = ctk.CTkLabel(inner, text=w["name"], font=("Segoe UI Semibold", 11.5),
                              text_color=TEXT, anchor="w", width=widths[0] - 8)
            nm.grid(row=row_i, column=0, sticky="ew", padx=2, pady=1)
            counts = {"P": 0, "A": 0, "PL": 0}
            for d in range(1, dim + 1):
                iso = f"{month}-{d:02d}"
                rec = next((r for r in recs if r["worker_id"] == w["id"] and r["date"] == iso), None)
                code = STATUS_CODES.get(rec["status"], "") if rec else ""
                if code in counts:
                    counts[code] += 1
                bg, fg = BADGE_STYLES.get(rec["status"], ("transparent", "#cbd5e1")) if rec else ("transparent", "#cbd5e1")
                cell = ctk.CTkLabel(inner, text=code or "—", width=20, height=22,
                                    font=("Segoe UI Semibold", 10), fg_color=bg,
                                    text_color=fg, corner_radius=5)
                cell.grid(row=row_i, column=d, padx=1, pady=1)
            for k, col in [("P", dim + 1), ("A", dim + 2), ("PL", dim + 3)]:
                ctk.CTkLabel(inner, text=str(counts[k]), width=26, height=22,
                             font=("Segoe UI Bold", 11), text_color=TEXT,
                             fg_color="#f1f5f9", corner_radius=6).grid(
                    row=row_i, column=col, padx=1)
        if row_i == 0:
            label(c, "No active workers", color=TEXT_MUTED).pack(pady=30)
        for st, (bg, fg) in [("Present", BADGE_STYLES["Present"]),
                             ("Absent", BADGE_STYLES["Absent"]),
                             ("Paid Leave", BADGE_STYLES["Paid Leave"]),
                             ("Unpaid Leave", BADGE_STYLES["Unpaid Leave"])]:
            b = ctk.CTkLabel(legend, text=f"{STATUS_CODES[st]} = {st}",
                             font=("Segoe UI", 11.5), fg_color=bg, text_color=fg,
                             corner_radius=999, padx=12, pady=4)
            b.pack(side="left", padx=(0, 8))

    mf.configure(command=refresh)
    wf.configure(command=refresh)
    refresh()


def open_mark(app, on_done):
    db = app.db
    workers = [dict(r) for r in db.q("SELECT * FROM workers WHERE status='Active' ORDER BY name")]
    if not workers:
        app.toast("Add an active worker first", "error")
        return
    m = Modal(app.root, "Mark Attendance", width=440, height=440)
    w = LabeledOption(m.body, "Worker", [x["name"] for x in workers], width=380)
    w.pack(anchor="w", padx=20, pady=(14, 6))
    months = _month_choices(3)
    mo = LabeledOption(m.body, "Month", months, width=380)
    mo.pack(anchor="w", padx=20, pady=6)
    days = [str(d) for d in range(1, 32)]
    day = LabeledOption(m.body, "Date (day)", days, width=380)
    day.set(str(date.today().day))
    day.pack(anchor="w", padx=20, pady=6)
    st = LabeledOption(m.body, "Status", ATT_STATUSES, width=380)
    st.pack(anchor="w", padx=20, pady=6)
    note = LabeledEntry(m.body, "Note (optional)", width=380)
    note.pack(anchor="w", padx=20, pady=6)

    def set_days(_=None):
        month = _month_value(mo.get())
        y, mnum = int(month[:4]), int(month[5:7])
        dim = calendar.monthrange(y, mnum)[1]
        new_days = [str(d) for d in range(1, dim + 1)]
        day.widget.configure(values=new_days)
        if day.get() not in new_days:
            day.set(new_days[0])

    mo.widget.configure(command=set_days)
    set_days()

    def save():
        month = _month_value(mo.get())
        iso = f"{month}-{int(day.get()):02d}"
        if iso > today_iso():
            app.toast("Cannot mark attendance for a future date", "error")
            return
        wid = next(x["id"] for x in workers if x["name"] == w.get())
        db.mark_attendance(wid, iso, st.get(), note.get())
        m._close()
        app.toast(f"Attendance marked: {w.get()} — {st.get()} on {fmt_date(iso)}")
        on_done()

    m.footer(ok_text="Save Attendance", on_ok=save)


# ------------------------------------------------------------------- salary
def build_salary(app, parent):
    db = app.db
    page_header(parent, "Salary", "Monthly salary calculated from attendance")

    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=16, pady=(0, 10))
    label(bar, "Month:", size=13, bold=True).pack(side="left", padx=(0, 8))
    months = _month_choices(12)
    mf = option(bar, months, width=210)
    mf.pack(side="left")
    method_lbl = label(bar, "", size=12, color=TEXT_MUTED)
    method_lbl.pack(side="right")

    holder = ctk.CTkFrame(parent, fg_color="transparent")
    holder.pack(fill="x")

    def refresh(*_):
        for w in holder.winfo_children():
            w.destroy()
        month = _month_value(mf.get())
        method_lbl.configure(
            text=f"Method: {db.get_setting('salary_method', 'Fixed 26 Days')}"
                 f"   •   Working days: {db.get_setting('working_days', '26')}")
        rows = db.salary_rows(month)
        total_calc = sum(r["calculated"] for r in rows)
        total_paid = sum(r["paid"] for r in rows)
        total_pending = sum(r["pending"] for r in rows)

        stats_row(holder, [
            ("Total Payable", db.money(total_calc), month, PRIMARY),
            ("Total Paid", db.money(total_paid), "Recorded payments", "#22c55e"),
            ("Total Pending", db.money(total_pending), "Outstanding", "#ef4444"),
            ("Workers", str(len(rows)), "Active", "#0ea5e9"),
        ])

        t = table_card(holder)
        trows = []
        for r in rows:
            w = r["worker"]
            actions = [("View", "ghost",
                        lambda wid=w["id"], mm=month: app.navigate(
                            "salary-details", worker_id=wid, month=mm), 48)]
            if r["pending"] > 0.5:
                actions.append(("Pay", "primary",
                                lambda rec=r: open_salary_pay(app, rec, refresh), 42))
            trows.append([
                w["name"], ("badge", w["salary_type"]),
                db.money(w["salary_rate"]) + ("/mo" if w["salary_type"] == "Monthly" else "/day"),
                str(r["present"]), str(r["absent"]), str(r["pl"]), str(r["payable"]),
                db.money(r["calculated"]), db.money(r["paid"]), db.money(r["pending"]),
                ("badge", r["status"]),
                ("buttons", actions),
            ])
        Table(t, [("Worker", 130), ("Type", 72), ("Rate", 90), ("Present", 62),
                  ("Absent", 62), ("Paid Leave", 72), ("Payable", 62),
                  ("Calculated", 95), ("Paid", 85), ("Pending", 85),
                  ("Status", 78), ("Actions", 95)], trows).pack(fill="x")

        if rows:
            footer = ctk.CTkFrame(holder, fg_color="transparent")
            footer.pack(fill="x", padx=24, pady=(4, 16))
            label(footer, f"Totals for {month}", size=12.5, bold=True).pack(side="left")
            label(footer, f"Calculated {db.money(total_calc)}   •   Paid "
                          f"{db.money(total_paid)}   •   Pending {db.money(total_pending)}",
                  size=12.5, color=TEXT_MUTED).pack(side="right")
        else:
            label(holder, "No active workers to compute salary for.",
                  size=12.5, color=TEXT_MUTED).pack(padx=24, pady=(0, 20))

    mf.configure(command=refresh)
    refresh()


def build_salary_detail(app, parent, worker_id, month):
    db = app.db
    rows = {r["worker"]["id"]: r for r in db.salary_rows(month)}
    r = rows.get(worker_id)
    if not r:
        label(parent, "No salary record for this worker", color=TEXT_MUTED).pack(pady=60)
        return
    w = r["worker"]

    def reload():
        app.navigate("salary-details", worker_id=worker_id, month=month)

    page_header(parent, f"Salary — {w['name']}",
                f"{w['role'] or 'Worker'}  •  {month}",
                back=("back", lambda: app.navigate("salary")),
                actions=[("Record Salary Payment", "primary",
                          lambda: open_salary_pay(app, r, reload))])

    prof = card(parent)
    prof.pack(fill="x", padx=20, pady=(0, 10))
    row = ctk.CTkFrame(prof, fg_color="transparent")
    row.pack(fill="x", padx=16, pady=14)
    label(row, f"Salary Type: {w['salary_type']}", size=13).pack(side="left")
    label(row, f"Rate: {db.money(w['salary_rate'])}"
               + ("/month" if w["salary_type"] == "Monthly" else "/day"),
          size=13).pack(side="left", padx=24)
    label(row, f"Mobile: {w['mobile'] or '—'}", size=13, color=TEXT_MUTED).pack(side="left")
    badge(row, r["status"]).pack(side="right")

    stats_row(parent, [
        ("Present", str(r["present"]), "days", "#22c55e"),
        ("Absent", str(r["absent"]), "days", "#ef4444"),
        ("Paid Leave", str(r["pl"]), "days", "#3b82f6"),
        ("Payable Days", str(r["payable"]), "present + paid leave", PRIMARY),
    ])

    pay_ratio = (r["paid"] / r["calculated"] * 100) if r["calculated"] else 0
    calc = card(parent)
    calc.pack(fill="x", padx=20, pady=(0, 12))
    label(calc, "Salary Calculation", size=14, bold=True).pack(anchor="w", padx=16, pady=(12, 6))
    for k, v, col in [("Calculated Salary", db.money(r["calculated"]), TEXT),
                      ("Already Paid", db.money(r["paid"]), "#16a34a"),
                      ("Pending", db.money(r["pending"]),
                       "#dc2626" if r["pending"] > 0 else "#16a34a")]:
        f = ctk.CTkFrame(calc, fg_color="transparent")
        f.pack(fill="x", padx=16, pady=4)
        label(f, k, size=12.5, color=TEXT_MUTED).pack(side="left")
        label(f, v, size=14, bold=True, color=col).pack(side="right")
    prog = progress_row(calc, "Paid vs Calculated",
                        f"{db.money(r['paid'])} / {db.money(r['calculated'])}",
                        min(max(pay_ratio, 0), 100),
                        color="#22c55e" if pay_ratio >= 99.5 else PRIMARY)
    prog.pack(fill="x", padx=16, pady=(6, 12))

    section(parent, "Payment History")
    pays = db.salary_payments_for(worker_id, month)
    t = table_card(parent)
    Table(t, [("Date", 150), ("Amount", 150), ("Reference", 150)],
          [[fmt_date(p["date"]), db.money(p["amount"]), f"Payment #{p['id']}"]
           for p in pays]).pack(fill="x")
    if not pays:
        label(parent, "No salary payments recorded for this month yet.",
              size=12, color=TEXT_MUTED).pack(anchor="w", padx=24, pady=(0, 18))


def open_salary_pay(app, r, on_done):
    db = app.db
    w = r["worker"]
    if r["pending"] <= 0.5:
        app.toast(f"{w['name']}'s salary for {r['month']} is already fully paid", "info")
        return
    m = Modal(app.root, "Record Salary Payment", width=460, height=470)
    box = ctk.CTkFrame(m.body, fg_color="#f8fafc", corner_radius=10)
    box.pack(fill="x", padx=20, pady=(14, 8))
    for k, v in [("Worker", w["name"]), ("Month", r["month"]),
                 ("Calculated", db.money(r["calculated"])),
                 ("Already Paid", db.money(r["paid"])),
                 ("Pending", db.money(r["pending"]))]:
        f = ctk.CTkFrame(box, fg_color="transparent")
        f.pack(fill="x", padx=12, pady=2)
        label(f, k, size=12, color=TEXT_MUTED).pack(side="left")
        label(f, v, size=12, bold=True).pack(side="right")
    ctk.CTkFrame(box, fg_color="transparent", height=8).pack()
    amt = LabeledEntry(m.body, "Amount (₹) *", width=400)
    amt.set(str(int(r["pending"]) if r["pending"] == int(r["pending"]) else r["pending"]))
    amt.pack(anchor="w", padx=20, pady=6)
    d = LabeledEntry(m.body, "Payment Date (YYYY-MM-DD)", width=400)
    d.set(today_iso())
    d.pack(anchor="w", padx=20, pady=6)

    def save():
        try:
            amount = float(amt.get() or 0)
        except ValueError:
            app.toast("Amount must be a number", "error")
            return
        if amount <= 0:
            app.toast("Enter a valid amount greater than zero", "error")
            return
        if amount > r["pending"] + 0.5:
            app.toast(f"Amount exceeds the pending salary of {db.money(r['pending'])}",
                      "error")
            return
        pay_date = d.get().strip() or today_iso()
        try:
            datetime.strptime(pay_date, "%Y-%m-%d")
        except ValueError:
            app.toast("Payment date must be in YYYY-MM-DD format", "error")
            return
        db.record_salary_payment(w["id"], r["month"], amount, pay_date)
        m._close()
        app.toast(f"Salary payment of {db.money(amount)} recorded for {w['name']}")
        on_done()

    m.footer(ok_text="Save Payment", on_ok=save)
