import customtkinter as ctk
import ui
from ui import (card, label, button, badge, stat_card, Table,
                PRIMARY, TEXT, TEXT_MUTED, BORDER, BRAND_RED, BRAND_BLUE)
from database import fmt_date, today_iso, MONTHS
from pages.common import stats_row, section, table_card
from pages.clothes import STATUS_PRIORITY

# Ready → Received → Delivered keeps the dashboard consistent with the
# Cloth Tracking page.
STATUS_COLORS = {
    "Delivered": "#10b981",
    "Ready": "#f59e0b",
    "Received": "#3b82f6",
    "Washed": "#22c55e",
    "Wet": "#0ea5e9",
    "Pending": "#f59e0b",
}


def build(app, parent):
    db = app.db
    s = db.dashboard_stats()
    import datetime as _dt
    h = _dt.datetime.now().hour
    greeting = "Good Morning" if h < 12 else ("Good Afternoon" if h < 17 else "Good Evening")

    # ── Prominent Dashboard Brand Header Card ─────────────────────────────
    hdr_card = card(parent)
    hdr_card.pack(fill="x", padx=20, pady=(16, 10))

    banner_row = ctk.CTkFrame(hdr_card, fg_color="transparent")
    banner_row.pack(fill="x", padx=18, pady=16)

    # Left: Brand Logo & Title
    brand_col = ctk.CTkFrame(banner_row, fg_color="transparent")
    brand_col.pack(side="left", fill="y")

    logo_img = ui.get_logo_image(size=(64, 70))
    if logo_img:
        logo_box = ctk.CTkFrame(brand_col, fg_color="#ffffff", corner_radius=12,
                                border_width=1, border_color=BORDER)
        logo_box.pack(side="left", padx=(0, 16))
        ctk.CTkLabel(logo_box, image=logo_img, text="").pack(padx=8, pady=6)

    title_box = ctk.CTkFrame(brand_col, fg_color="transparent")
    title_box.pack(side="left")

    brand_title_row = ctk.CTkFrame(title_box, fg_color="transparent")
    brand_title_row.pack(anchor="w")

    ctk.CTkLabel(brand_title_row, text="Sai Bhakti ", font=("Segoe UI Bold", 22),
                 text_color=BRAND_RED).pack(side="left")
    ctk.CTkLabel(brand_title_row, text="Laundry Services", font=("Segoe UI Black", 20),
                 text_color=BRAND_BLUE).pack(side="left")

    sub_line = f"{greeting}, {app.role.capitalize()}  •  {fmt_date(today_iso())}  •  Operations Dashboard"
    label(title_box, sub_line, size=12, color=TEXT_MUTED).pack(anchor="w", pady=(3, 0))

    # Right: Action Buttons
    actions_box = ctk.CTkFrame(banner_row, fg_color="transparent")
    actions_box.pack(side="right")

    button(actions_box, "+ New Regular Bill",
           lambda: app.navigate("regular-billing"),
           kind="primary", height=36).pack(side="left", padx=(0, 8))
    if app.role == "owner":
        button(actions_box, "+ Hotel Bill",
               lambda: app.navigate("hotel-billing"),
               kind="secondary", height=36).pack(side="left")

    # ── Section 2: Revenue overview (owner) ───────────────────────────────
    if app.role == "owner":
        c = card(parent)
        c.pack(fill="x", padx=20, pady=(4, 6))

        header_frm = ctk.CTkFrame(c, fg_color="transparent")
        header_frm.pack(fill="x", padx=16, pady=(14, 0))
        label(header_frm, "Revenue Overview (Last 7 Days)", size=14, bold=True).pack(side="left")

        summary = f"Today: {db.money(s['today_bills_amount'])}  •  Pending: {db.money(s['pending_amount'])}  •  Month Profit: {db.money(s['month_profit'])}"
        label(header_frm, summary, size=12, color=TEXT_MUTED).pack(side="right")

        daily = db.daily_revenue(7)
        chart_data = [(d["date"].split("-")[2] + "/" + d["date"].split("-")[1], d["total"]) for d in daily]

        from ui import bar_chart
        bc = bar_chart(c, chart_data, height=140, color=PRIMARY, width=46)
        bc.pack(pady=(16, 20))
    else:
        stats_row(parent, [
            ("Today's Bills", db.money(s["today_bills_amount"]), f"{s['today_bills_count']} today", PRIMARY),
            ("Total Clothes", str(s["total_clothes"]), "All time", "#0ea5e9"),
        ])

    # ── Section 3 + 4: Recent Bills (larger) and Clothes Tracking ─────────
    row = ctk.CTkFrame(parent, fg_color="transparent")
    row.pack(fill="x", padx=20, pady=(6, 12))
    row.grid_columnconfigure(0, weight=3)      # Recent Bills — now the wider card
    row.grid_columnconfigure(1, weight=2)      # Clothes Tracking — more compact

    # Recent Bills ────────────────────────────────────────────────────────
    c2 = card(row)
    c2.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
    head2 = ctk.CTkFrame(c2, fg_color="transparent")
    head2.pack(fill="x", padx=16, pady=(14, 8))
    label(head2, "Recent Bills", size=14, bold=True).pack(side="left")
    button(head2, "View All", lambda: app.navigate("all-bills"),
           kind="ghost", height=26, width=70).pack(side="right")

    bills = db.bills()[:7]
    if bills:
        rows = []
        for b in bills:
            rows.append([
                b["bill_no"], b["name"], ("badge", b["type"]),
                str(b["clothes"]), db.money(b["total"]), ("badge", b["status"]),
                ("buttons", [("View", "ghost",
                              lambda bid=b["id"]: app.navigate("bill-details", bill_id=bid), 46)]),
            ])
        Table(c2, [("Bill No", 92), ("Customer", 155), ("Type", 78),
                   ("Qty", 55), ("Total", 90), ("Status", 85), ("", 58)],
              rows).pack(fill="x", padx=12, pady=(0, 10))
    else:
        label(c2, "No bills generated yet.", color=TEXT_MUTED).pack(pady=40)

    # Clothes Tracking ────────────────────────────────────────────────────
    c3 = card(row)
    c3.grid(row=0, column=1, sticky="nsew")
    head3 = ctk.CTkFrame(c3, fg_color="transparent")
    head3.pack(fill="x", padx=16, pady=(14, 4))
    label(head3, "Clothes Tracking", size=14, bold=True).pack(side="left")

    all_clothes = db.clothes()
    status_counts = {}
    for cl in all_clothes:
        st = cl.get("status", "Received")
        status_counts[st] = status_counts.get(st, 0) + 1

    # Show the priority statuses first, then anything else in stable order.
    ordered = [st for st in STATUS_PRIORITY if status_counts.get(st)]
    ordered += sorted(st for st in status_counts if st not in STATUS_PRIORITY)
    pie_data = [(st, status_counts[st], STATUS_COLORS.get(st, "#94a3b8"))
                for st in ordered]

    from ui import pie_chart
    if pie_data:
        pc = pie_chart(c3, pie_data, size=112)
        pc.pack(pady=(8, 6), padx=8, fill="x")
    else:
        label(c3, "No clothes data.", color=TEXT_MUTED).pack(pady=30)

    # Compact breakdown row so counts stay readable next to the small chart.
    breakdown = ctk.CTkFrame(c3, fg_color="transparent")
    breakdown.pack(fill="x", padx=14, pady=(0, 14))
    for st in STATUS_PRIORITY:
        chip = ctk.CTkFrame(breakdown, fg_color="#f8fafc", corner_radius=8,
                            border_width=1, border_color=BORDER)
        chip.pack(side="left", padx=(0, 6))
        ctk.CTkLabel(chip, text=st, font=("Segoe UI", 10.5),
                     text_color=TEXT_MUTED).pack(padx=8, pady=(5, 0))
        ctk.CTkLabel(chip, text=str(status_counts.get(st, 0)),
                     font=("Segoe UI Bold", 15),
                     text_color=STATUS_COLORS.get(st, TEXT)).pack(padx=8, pady=(0, 5))

    # ── Worker quick actions ──────────────────────────────────────────────
    if app.role != "owner":
        c = card(parent)
        c.pack(fill="x", padx=20, pady=(4, 6))
        label(c, "Quick Actions", size=14, bold=True).pack(anchor="w", padx=16, pady=(14, 8))
        qa = ctk.CTkFrame(c, fg_color="transparent")
        qa.pack(fill="x", padx=16, pady=(0, 14))
        for t, p in [("New Bill", "regular-billing"),
                     ("Record Payment", "payments"), ("Pending Bills", "pending-bills")]:
            button(qa, t, lambda pp=p: app.navigate(pp), kind="secondary").pack(side="left", padx=(0, 10))
