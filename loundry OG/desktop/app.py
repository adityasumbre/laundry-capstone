"""Laundry Pro — Python desktop app (CustomTkinter + SQLite)."""
import customtkinter as ctk

from database import Database, fmt_date, today_iso
import ui
from ui import (PRIMARY, PRIMARY_DARK, BG, CARD, BORDER, BORDER_LIGHT,
                TEXT, TEXT_MUTED, DANGER, SIDEBAR_BG, SIDEBAR_TEXT)

ctk.set_default_color_theme("blue")

NAV = [
    ("dashboard", "Dashboard", "⌂", False, None),
    ("customers", "Customers", "👤", False, None),
    ("hotels", "Hotels", "🏨", False, None),
    ("regular-billing", "Regular Billing", "🧾", False, "Billing"),
    ("hotel-billing", "Hotel Billing", "🏷", False, "Billing"),
    ("all-bills", "All Bills", "📄", False, "Billing"),
    ("clothes", "Cloth Tracking", "🏷", False, "Tracking"),
    ("payments", "Payments", "💰", False, "Payments"),
    ("pending-bills", "Pending Bills", "📌", False, "Payments"),
    ("expenses", "Expenses", "📉", True, None),
    ("workers", "Workers", "🧑‍🔧", True, "Staff"),
    ("attendance", "Attendance", "🗓", True, "Staff"),
    ("salary", "Salary", "💵", True, "Staff"),
    ("reports", "Reports", "📊", True, None),
    ("items", "Items & Rates", "🧺", True, "Setup"),
    ("settings", "Settings", "⚙", True, "Setup"),
]

PAGE_TITLES = {key: title for key, title, *_ in NAV}


class App:
    def __init__(self):
        self.db = Database()
        ui.set_mode(self.db.get_setting("dark_mode", "0") == "1")
        self.root = ctk.CTk()
        self.root.title("Sai Bhakti Laundry Services — Management System")
        self._fit_to_screen()
        self.root.configure(fg_color=BG)
        self.role = None
        self.page = "dashboard"
        self.ctx = {}
        self._nav_buttons = {}
        self._closing = False
        # Close cleanly from the window's X button. Without this, a modal that
        # holds a grab (the WhatsApp progress dialog) leaves the X dead.
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self._show_login()

    def _fit_to_screen(self):
        self.root.update_idletasks()
        try:
            # Try to maximize window on Windows
            self.root.state('zoomed')
        except:
            # Fallback for other OS
            screen_w = self.root.winfo_screenwidth()
            screen_h = self.root.winfo_screenheight()
            self.root.geometry(f"{screen_w}x{screen_h}+0+0")
        
        self.root.minsize(1024, 720)

    def run(self):
        try:
            self.root.mainloop()
        except KeyboardInterrupt:
            # Ctrl+C in the console must exit, not dump a traceback.
            self.close()

    def close(self):
        """Shut down from any path: X button, Ctrl+C, or an internal call."""
        if getattr(self, "_closing", False):
            return
        self._closing = True

        # A modal grabs all input; release it or the root cannot be destroyed
        # while a background job (e.g. WhatsApp Web) is still running.
        for w in [self.root] + list(self.root.winfo_children()):
            try:
                w.grab_release()
            except Exception:
                pass

        # Close the automation browser now instead of leaving Chromium behind.
        try:
            import whatsapp_web
            whatsapp_web.reset_session()
        except Exception:
            pass

        for action in (self.root.quit, self.root.destroy):
            try:
                action()
            except Exception:
                pass

    # ---------------------------------------------------------------- login
    def _show_login(self):
        for w in self.root.winfo_children():
            w.destroy()
            
        wrap = ctk.CTkFrame(self.root, fg_color=BG)
        wrap.pack(fill="both", expand=True)
        
        center = ctk.CTkFrame(wrap, fg_color="transparent")
        center.place(relx=0.5, rely=0.5, anchor="center")
        
        logo_area = ctk.CTkFrame(center, fg_color="transparent")
        logo_area.pack(pady=(0, 20))
        
        logo_img = ui.get_logo_image(size=(80, 88))
        if logo_img:
            logo_badge = ctk.CTkFrame(logo_area, fg_color="#ffffff", corner_radius=16,
                                      border_width=1, border_color=BORDER)
            logo_badge.pack(side="left", padx=(0, 18))
            ctk.CTkLabel(logo_badge, image=logo_img, text="").pack(padx=10, pady=8)
        else:
            logo_icon = ctk.CTkFrame(logo_area, fg_color=PRIMARY, width=54, height=54, corner_radius=14)
            logo_icon.pack(side="left", padx=(0, 18))
            logo_icon.grid_propagate(False)
            ctk.CTkLabel(logo_icon, text="🧺", font=("Segoe UI Emoji", 26)).place(relx=.5, rely=.5, anchor="center")
        
        brand_text = ctk.CTkFrame(logo_area, fg_color="transparent")
        brand_text.pack(side="left")
        ctk.CTkLabel(brand_text, text="Sai Bhakti", font=("Segoe UI Bold", 26),
                     text_color=ui.BRAND_RED).pack(anchor="w")
        ctk.CTkLabel(brand_text, text="LAUNDRY SERVICES", font=("Segoe UI Black", 12),
                     text_color=ui.BRAND_BLUE).pack(anchor="w", pady=(1, 2))
        ctk.CTkLabel(brand_text, text="Management System", font=("Segoe UI", 12),
                     text_color=TEXT_MUTED).pack(anchor="w")
        
        card = ui.card(center)
        card.pack()
        
        inner = ctk.CTkFrame(card, fg_color="transparent")
        inner.pack(padx=40, pady=40, fill="both", expand=True)
        
        ctk.CTkLabel(inner, text="Welcome Back", font=("Segoe UI Bold", 22), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(inner, text="Please enter your details to sign in.", font=("Segoe UI", 14), text_color=TEXT_MUTED).pack(anchor="w", pady=(4, 24))
                     
        self._login_error = ctk.CTkLabel(inner, text="", font=("Segoe UI", 13), text_color=DANGER)
        
        self._user_entry = ui.LabeledEntry(inner, "Username or Email", width=320)
        self._user_entry.pack(pady=(0, 16))
        
        self._pw_entry = ui.LabeledEntry(inner, "Password", width=320, show="•")
        self._pw_entry.pack(pady=(0, 4))
        
        self._login_error.pack(pady=(4, 8), anchor="w")
        
        ui.button(inner, "Sign In", self._do_login, width=320, height=42).pack(pady=(8, 24))
        
        hint = ctk.CTkFrame(inner, fg_color="#f8fafc", corner_radius=8, border_width=1, border_color=BORDER)
        hint.pack(fill="x")
        
        hint_inner = ctk.CTkFrame(hint, fg_color="transparent")
        hint_inner.pack(padx=16, pady=12, fill="x")
        
        ctk.CTkLabel(hint_inner, text="Demo Access", font=("Segoe UI Semibold", 12), text_color=TEXT).pack(anchor="w", pady=(0, 4))
        
        row1 = ctk.CTkFrame(hint_inner, fg_color="transparent")
        row1.pack(fill="x", pady=2)
        ctk.CTkLabel(row1, text="Owner:", font=("Segoe UI", 12), text_color=TEXT_MUTED, width=60, anchor="w").pack(side="left")
        ctk.CTkLabel(row1, text="password ", font=("Segoe UI", 12), text_color=TEXT_MUTED).pack(side="left")
        ctk.CTkLabel(row1, text="owner123", font=("Segoe UI Bold", 12), text_color=TEXT).pack(side="left")

        row2 = ctk.CTkFrame(hint_inner, fg_color="transparent")
        row2.pack(fill="x", pady=2)
        ctk.CTkLabel(row2, text="Worker:", font=("Segoe UI", 12), text_color=TEXT_MUTED, width=60, anchor="w").pack(side="left")
        ctk.CTkLabel(row2, text="password ", font=("Segoe UI", 12), text_color=TEXT_MUTED).pack(side="left")
        ctk.CTkLabel(row2, text="worker123", font=("Segoe UI Bold", 12), text_color=TEXT).pack(side="left")
        
        self._pw_entry.widget.bind("<Return>", lambda e: self._do_login())

    def _do_login(self):
        user = self._user_entry.get()
        pw = self._pw_entry.get()
        if not user:
            self._login_error.configure(text="Username is required.")
            return
        if pw == "owner123":
            role = "owner"
        elif pw == "worker123":
            role = "worker"
        else:
            self._login_error.configure(text="Invalid credentials. Try owner123 or worker123.")
            return
        self.role = role
        self.page = "dashboard"
        self._show_main()

    # ----------------------------------------------------------------- main
    def _show_main(self):
        for w in self.root.winfo_children():
            w.destroy()
        shell = ctk.CTkFrame(self.root, fg_color="transparent")
        shell.pack(fill="both", expand=True)
        shell.grid_columnconfigure(1, weight=1)
        shell.grid_rowconfigure(0, weight=1)
        self._build_sidebar(shell)
        right = ctk.CTkFrame(shell, fg_color=BG, corner_radius=0)
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        header = ctk.CTkFrame(right, fg_color=CARD, corner_radius=0, height=54,
                              border_width=1, border_color=BORDER_LIGHT)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        self._crumb = ui.label(header, "", size=13, bold=True)
        self._crumb.pack(side="left", padx=20)
        ui.label(header, fmt_date(today_iso()), size=11.5,
                 color=TEXT_MUTED).pack(side="left", padx=(0, 12))
        chip_bg = "#ccfbf1" if self.role == "owner" else "#e0f2fe"
        chip_fg = PRIMARY_DARK if self.role == "owner" else "#0369a1"
        chip = ctk.CTkFrame(header, fg_color=chip_bg, corner_radius=999)
        chip.pack(side="right", padx=16)
        ctk.CTkLabel(chip, text=("👑 Owner" if self.role == "owner" else "🧑 Worker"),
                     font=("Segoe UI Semibold", 12), text_color=chip_fg,
                     padx=12, pady=4).pack()
        self.content = ctk.CTkScrollableFrame(right, fg_color=BG)
        self.content.grid(row=1, column=0, sticky="nsew", padx=0, pady=0)
        self.navigate(self.page)

    def _build_sidebar(self, parent):
        sb = ctk.CTkFrame(parent, fg_color=SIDEBAR_BG, width=220, corner_radius=0)
        sb.grid(row=0, column=0, sticky="ns")
        sb.grid_propagate(False)

        # ── Brand ─────────────────────────────────────────────────────────
        brand = ctk.CTkFrame(sb, fg_color="transparent")
        brand.pack(fill="x", padx=14, pady=(16, 8))
        logo_img = ui.get_logo_image(size=(34, 38))
        if logo_img:
            logo_frame = ctk.CTkFrame(brand, fg_color="#ffffff", width=42, height=44,
                                      corner_radius=10, border_width=1, border_color="#334155")
            logo_frame.pack(side="left")
            logo_frame.grid_propagate(False)
            ctk.CTkLabel(logo_frame, image=logo_img, text="").place(relx=.5, rely=.5, anchor="center")
        else:
            logo = ctk.CTkFrame(brand, fg_color=PRIMARY, width=38, height=38, corner_radius=10)
            logo.pack(side="left")
            logo.grid_propagate(False)
            ctk.CTkLabel(logo, text="🧺", font=("Segoe UI Emoji", 18)).place(relx=.5, rely=.5, anchor="center")
        txt = ctk.CTkFrame(brand, fg_color="transparent")
        txt.pack(side="left", padx=8)
        ctk.CTkLabel(txt, text="SAI BHAKTI", font=("Segoe UI Black", 12.5),
                     text_color="#f87171", anchor="w").pack(anchor="w")
        ctk.CTkLabel(txt, text="Laundry Services", font=("Segoe UI Semibold", 10),
                     text_color="#38bdf8", anchor="w").pack(anchor="w")

        # Divider
        ctk.CTkFrame(sb, fg_color="#1e293b", height=1).pack(fill="x", pady=(4, 0))

        # ── Navigation ────────────────────────────────────────────────────
        nav_wrap = ctk.CTkScrollableFrame(sb, fg_color="transparent")
        nav_wrap.pack(fill="both", expand=True, padx=8, pady=6)
        self._nav_buttons = {}
        current_group = None
        self._group_frames = {}
        for key, title, icon, owner_only, group in NAV:
            if owner_only and self.role != "owner":
                continue
            if group != current_group:
                current_group = group
                if group:
                    gh = ctk.CTkFrame(nav_wrap, fg_color="transparent")
                    gh.pack(fill="x", pady=(12, 2), padx=4)
                    ctk.CTkLabel(gh, text=group.upper(), font=("Segoe UI Semibold", 9.5),
                                 text_color="#475569", anchor="w").pack(side="left")
                    self._group_frames[group] = ctk.CTkFrame(nav_wrap, fg_color="transparent")
                    self._group_frames[group].pack(fill="x")
            target = self._group_frames.get(group, nav_wrap)
            b = ctk.CTkButton(target, text=f" {icon}  {title}", anchor="w",
                              font=("Segoe UI", 12.5), height=34, corner_radius=8,
                              fg_color="transparent", hover_color="#1e293b",
                              text_color=SIDEBAR_TEXT,
                              command=lambda k=key: self.navigate(k))
            b.pack(fill="x", pady=1)
            self._nav_buttons[key] = b

        # ── Bottom user section ───────────────────────────────────────────
        ctk.CTkFrame(sb, fg_color="#1e293b", height=1).pack(fill="x")
        bottom = ctk.CTkFrame(sb, fg_color="transparent")
        bottom.pack(fill="x", side="bottom", padx=10, pady=10)
        user_row = ctk.CTkFrame(bottom, fg_color="#1e293b", corner_radius=10)
        user_row.pack(fill="x", pady=(0, 8))
        av = ctk.CTkFrame(user_row, fg_color=PRIMARY, width=32, height=32, corner_radius=999)
        av.pack(side="left", padx=10, pady=8)
        av.grid_propagate(False)
        ctk.CTkLabel(av, text=self.role[0].upper(), font=("Segoe UI Bold", 13),
                     text_color="white").place(relx=.5, rely=.5, anchor="center")
        ut = ctk.CTkFrame(user_row, fg_color="transparent")
        ut.pack(side="left", padx=6)
        ctk.CTkLabel(ut, text=self.role.capitalize(), font=("Segoe UI Semibold", 12),
                     text_color="white", anchor="w").pack(anchor="w")
        ctk.CTkLabel(ut, text="Logged in", font=("Segoe UI", 10),
                     text_color=SIDEBAR_TEXT, anchor="w").pack(anchor="w")
        ctk.CTkButton(bottom, text="Logout", command=self._logout,
                      font=("Segoe UI Semibold", 12), height=32, corner_radius=8,
                      fg_color="#1e293b", hover_color="#be123c", text_color="#f87171").pack(fill="x")

    def _logout(self):
        self.role = None
        self._show_login()

    # ------------------------------------------------------------- navigate
    def navigate(self, page, **ctx):
        owner_only = {k for k, t, i, o, g in NAV if o}
        self.page = page
        self.ctx = ctx
        for w in self.content.winfo_children():
            w.destroy()
        for k, b in self._nav_buttons.items():
            if k == page:
                b.configure(fg_color="#0369a1", text_color="#ffffff",
                            font=("Segoe UI Semibold", 12.5))
            else:
                b.configure(fg_color="transparent", text_color=SIDEBAR_TEXT,
                            font=("Segoe UI", 12.5))
        if page in owner_only and self.role != "owner":
            self._crumb.configure(text=f"Sai Bhakti  /  Access Denied")
            self._access_denied()
            return
        title = PAGE_TITLES.get(page, "Dashboard")
        if page == "customer-detail":
            title = "Customer Details"
        elif page == "bill-details":
            title = "Bill Details"
        elif page == "hotel-routes":
            title = "Routes"
        elif page == "salary-details":
            title = "Salary Details"
        self._crumb.configure(text=f"Sai Bhakti  /  {title}")
        from pages import build_page
        build_page(self, page)

    def _access_denied(self):
        wrap = ctk.CTkFrame(self.content, fg_color="transparent")
        wrap.pack(pady=120)
        circle = ctk.CTkFrame(wrap, fg_color="#fee2e2", width=64, height=64, corner_radius=999)
        circle.pack(pady=(0, 14))
        circle.grid_propagate(False)
        ctk.CTkLabel(circle, text="✕", font=("Segoe UI Bold", 24),
                     text_color="#ef4444").place(relx=.5, rely=.5, anchor="center")
        ui.label(wrap, "Access Denied", size=17, bold=True).pack()
        ui.label(wrap, "You do not have permission to view this section.",
                 size=13, color=TEXT_MUTED).pack(pady=4)

    def toast(self, msg, kind="success"):
        ui.toast(self, msg, kind)


if __name__ == "__main__":
    App().run()
