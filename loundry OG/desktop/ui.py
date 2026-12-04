from pathlib import Path
from PIL import Image
import tkinter as tk
import tkinter.font as tkfont
import customtkinter as ctk

# Sai Bhakti Laundry Services — Brand Identity Palette
# Derived directly from the official Sai Bhakti banner (Red & Royal Blue)
PRIMARY      = "#0284c7"   # Banner royal / sky blue
PRIMARY_DARK = "#0369a1"   # Deep royal blue
BRAND_RED    = "#dc2626"   # Sai Bhakti warm red
BRAND_RED_DARK = "#b91c1c" # Crimson red
BRAND_BLUE   = "#0284c7"   # Laundry Services royal blue
BRAND_BLUE_DARK = "#0369a1"
BRAND_ORANGE = "#ea580c"   # Banner accent curve
BG           = "#f8fafc"   # slate-50
CARD         = "#ffffff"
BORDER       = "#e2e8f0"   # slate-200
BORDER_LIGHT = "#f1f5f9"   # slate-100
TEXT         = "#0f172a"   # slate-900
TEXT_MUTED   = "#64748b"   # slate-500
DANGER       = "#e11d48"   # rose-600
SUCCESS      = "#059669"   # emerald-600
SIDEBAR_BG   = "#0f172a"   # slate-900 dark sidebar
SIDEBAR_TEXT = "#cbd5e1"   # slate-300

ASSETS_DIR = Path(__file__).resolve().parent / "assets"
LOGO_PATH  = ASSETS_DIR / "logo.png"

_logo_cache = {}

def get_logo_image(size=(48, 52)):
    """Return a cached CTkImage for the Sai Bhakti Laundry Services logo."""
    key = tuple(size)
    if key not in _logo_cache:
        if LOGO_PATH.is_file():
            pil_img = Image.open(LOGO_PATH)
            _logo_cache[key] = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=size)
        else:
            return None
    return _logo_cache[key]

BADGE_STYLES = {
    "Paid":        ("#dcfce7", "#166534"),
    "Partial":     ("#fef3c7", "#92400e"),
    "Pending":     ("#fee2e2", "#9f1239"),
    "Active":      ("#dcfce7", "#166534"),
    "Inactive":    ("#f1f5f9", "#475569"),
    "Regular":     ("#e0f2fe", "#075985"),
    "Hotel":       ("#ede9fe", "#5b21b6"),
    "Received":    ("#dbeafe", "#1e40af"),
    "Ready":       ("#fef3c7", "#b45309"),
    "Washed":      ("#ccfbf1", "#115e59"),
    "Wet":         ("#e0f2fe", "#0369a1"),
    "Delivered":   ("#d1fae5", "#065f46"),
    "Present":     ("#dcfce7", "#166534"),
    "Absent":      ("#fee2e2", "#9f1239"),
    "Paid Leave":  ("#dbeafe", "#1e40af"),
    "Unpaid Leave":("#f1f5f9", "#475569"),
    "Monthly":     ("#e0f2fe", "#075985"),
    "Per Day":     ("#fef3c7", "#92400e"),
    "default":     ("#f1f5f9", "#475569"),
}


def badge_style(text):
    return BADGE_STYLES.get(text, BADGE_STYLES["default"])


_font_cache = {}


def truncate_text(text, max_width, font=("Segoe UI", 12)):
    """Clip text with ellipsis so it never renders wider than max_width px."""
    text = str(text)
    if not max_width or max_width <= 0:
        return text
    key = tuple(font)
    f = _font_cache.get(key)
    if f is None:
        try:
            f = tkfont.Font(family=font[0], size=int(font[1]))
        except Exception:
            return text
        _font_cache[key] = f
    if f.measure(text) <= max_width:
        return text
    ellipsis = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if f.measure(text[:mid] + ellipsis) <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo] + ellipsis) if lo > 0 else ellipsis


def set_mode(dark):
    ctk.set_appearance_mode("dark" if dark else "light")


# ─── Basic widgets ────────────────────────────────────────────────────────────

def card(parent, **kw):
    return ctk.CTkFrame(parent, fg_color=CARD, corner_radius=12,
                        border_width=1, border_color=BORDER, **kw)


def badge(parent, text, max_width=None, **kw):
    bg, fg = badge_style(text)
    font = ("Segoe UI Semibold", 11)
    if max_width:
        text = truncate_text(text, max_width - 20, font)
    return ctk.CTkLabel(parent, text=text, font=font,
                        fg_color=bg, text_color=fg, corner_radius=999,
                        padx=10, pady=3, **kw)


def label(parent, text, size=13, bold=False, color=TEXT, **kw):
    font = ("Segoe UI Bold" if bold else "Segoe UI", size)
    return ctk.CTkLabel(parent, text=text, font=font, text_color=color, **kw)


def entry(parent, **kw):
    opts = dict(height=34, corner_radius=8, font=("Segoe UI", 13),
                border_color=BORDER, text_color=TEXT, fg_color=CARD)
    opts.update(kw)
    return ctk.CTkEntry(parent, **opts)


def option(parent, values, **kw):
    return ctk.CTkOptionMenu(parent, values=values, height=34, corner_radius=8,
                             font=("Segoe UI", 13), fg_color=CARD,
                             button_color=BORDER, button_hover_color="#cbd5e1",
                             text_color=TEXT, dropdown_fg_color=CARD,
                             dropdown_text_color=TEXT, **kw)


def button(parent, text, command=None, kind="primary", width=None, **kw):
    styles = {
        "primary":   dict(fg_color=PRIMARY, hover_color=PRIMARY_DARK, text_color="white"),
        "secondary": dict(fg_color=CARD, hover_color="#f1f5f9", text_color=TEXT,
                          border_width=1, border_color=BORDER),
        "danger":    dict(fg_color=DANGER, hover_color="#be123c", text_color="white"),
        "ghost":     dict(fg_color="transparent", hover_color="#f1f5f9", text_color=PRIMARY),
    }
    opts = dict(text=text, command=command, font=("Segoe UI Semibold", 13),
                corner_radius=8, height=34, **styles.get(kind, styles["primary"]))
    opts.update(kw)
    b = ctk.CTkButton(parent, **opts)
    if width:
        b.configure(width=width)
    return b


# ─── Stat card ───────────────────────────────────────────────────────────────

def stat_card(parent, title, value, sub="", color=PRIMARY, width=220, height=88):
    c = card(parent, width=width, height=height)
    c.grid_propagate(False)
    bar = ctk.CTkFrame(c, fg_color=color, width=4, corner_radius=2)
    bar.grid(row=0, column=0, rowspan=3, sticky="ns", padx=(14, 0), pady=12)
    ctk.CTkLabel(c, text=title, font=("Segoe UI", 12), text_color=TEXT_MUTED,
                 anchor="w").grid(row=0, column=1, sticky="ew", padx=14, pady=(12, 0))
    ctk.CTkLabel(c, text=value, font=("Segoe UI Bold", 20), text_color=TEXT,
                 anchor="w").grid(row=1, column=1, sticky="ew", padx=14)
    if sub:
        ctk.CTkLabel(c, text=sub, font=("Segoe UI", 11), text_color=TEXT_MUTED,
                     anchor="w").grid(row=2, column=1, sticky="ew", padx=14, pady=(0, 12))
    c.grid_columnconfigure(1, weight=1)
    return c


# ─── Labeled widgets ──────────────────────────────────────────────────────────

def _field_label(parent, text):
    return ctk.CTkLabel(parent, text=text, font=("Segoe UI Semibold", 11.5),
                        text_color=TEXT_MUTED, anchor="w")


class LabeledEntry:
    def __init__(self, parent, text, placeholder="", width=220, **kw):
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        _field_label(self.frame, text).pack(anchor="w", pady=(0, 3))
        self.widget = entry(self.frame, placeholder_text=placeholder, width=width, **kw)
        self.widget.pack(fill="x")

    def get(self):  return self.widget.get().strip()
    def set(self, v):
        self.widget.delete(0, "end")
        self.widget.insert(0, v)
    def pack(self, **kw): self.frame.pack(**kw)
    def grid(self, **kw): self.frame.grid(**kw)


class LabeledOption:
    def __init__(self, parent, text, values, width=220, command=None, **kw):
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        _field_label(self.frame, text).pack(anchor="w", pady=(0, 3))
        self.values = values
        self.widget = option(self.frame, values, width=width, command=command, **kw)
        self.widget.pack(fill="x")

    def get(self):  return self.widget.get()
    def set(self, v):
        if v in self.values: self.widget.set(v)
    def configure(self, **kw): self.widget.configure(**kw)
    def pack(self, **kw): self.frame.pack(**kw)
    def grid(self, **kw): self.frame.grid(**kw)


class LabeledText:
    def __init__(self, parent, text, width=220, height=70):
        self.frame = ctk.CTkFrame(parent, fg_color="transparent")
        _field_label(self.frame, text).pack(anchor="w", pady=(0, 3))
        self.widget = ctk.CTkTextbox(self.frame, height=height, width=width,
                                     corner_radius=8, font=("Segoe UI", 13),
                                     border_width=1, border_color=BORDER,
                                     text_color=TEXT, fg_color=CARD)
        self.widget.pack(fill="x")

    def get(self):  return self.widget.get("1.0", "end").strip()
    def set(self, v):
        self.widget.delete("1.0", "end")
        self.widget.insert("1.0", v)
    def pack(self, **kw): self.frame.pack(**kw)
    def grid(self, **kw): self.frame.grid(**kw)


# ─── Modal ────────────────────────────────────────────────────────────────────

class Modal(ctk.CTkToplevel):
    """Simple modal dialog."""
    def __init__(self, master, title, width=520, height=480):
        super().__init__(master)
        self.title(title)
        self.geometry(f"{width}x{height}")
        self.resizable(True, True)
        self.configure(fg_color=BG)
        self.transient(master)
        self.after(80, lambda: (self.grab_set(), self.focus()))
        head = ctk.CTkFrame(self, fg_color=CARD, height=52, corner_radius=0,
                            border_width=0)
        head.pack(fill="x", side="top")
        head.pack_propagate(False)
        label(head, title, size=15, bold=True).pack(side="left", padx=18)
        button(head, "✕", self._close, kind="ghost", width=36).pack(side="right", padx=8)
        self._footer_area = ctk.CTkFrame(self, fg_color=CARD, height=60, corner_radius=0)
        self._footer_area.pack(fill="x", side="bottom")
        self._footer_area.pack_propagate(False)
        self.body = ctk.CTkScrollableFrame(self, fg_color=BG)
        self.body.pack(fill="both", expand=True, padx=4, pady=4)
        self.protocol("WM_DELETE_WINDOW", self._close)

    def _close(self):
        self.grab_release()
        self.destroy()

    def footer(self, ok_text="Save", on_ok=None, danger=False):
        f = self._footer_area
        button(f, "Cancel", self._close, kind="secondary").pack(side="right", padx=(8, 16), pady=12)
        if on_ok:
            button(f, ok_text, on_ok, kind="danger" if danger else "primary").pack(
                side="right", padx=8, pady=12)
        return f


def confirm_dialog(master, title, message, on_confirm, confirm_text="Delete"):
    m = Modal(master, title, width=420, height=210)
    label(m.body, message, size=13, color=TEXT_MUTED, wraplength=360,
          justify="left").pack(padx=16, pady=20, anchor="w")
    m.footer(ok_text=confirm_text, on_ok=lambda: (m._close(), on_confirm()), danger=True)
    return m


# ─── Horizontal scroll container (mouse-wheel aware) ─────────────────────────

class HScroll:
    """Horizontally scrollable container.
    - Mouse wheel vertical  → scrolls the parent page (CTkScrollableFrame).
    - Mouse wheel horizontal (Shift+Wheel or wide trackpad swipe) → scrolls table.
    Shows a thin scrollbar only when content overflows.
    """

    def __init__(self, parent, bg=CARD):
        self.outer  = ctk.CTkFrame(parent, fg_color="transparent")
        self.canvas = tk.Canvas(self.outer, highlightthickness=0, bg=bg, bd=0)
        self.hbar   = ctk.CTkScrollbar(self.outer, orientation="horizontal",
                                       command=self.canvas.xview, height=10)
        self.canvas.configure(xscrollcommand=self._on_scroll)
        self.canvas.pack(side="top", fill="both", expand=True)
        self.inner  = ctk.CTkFrame(self.canvas, fg_color=bg)
        self._win   = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self._hbar_shown = False

        # ── Scroll binding ──────────────────────────────────────────────────
        # Vertical (plain MouseWheel) → natively propagates to ancestor
        # Horizontal (Shift + MouseWheel) → scroll table horizontally
        def _wheel_x(event):
            if self._hbar_shown:
                self.canvas.xview_scroll(int(-1 * (event.delta / 120)), "units")

        def _enter(_):
            self.canvas.bind_all("<Shift-MouseWheel>", _wheel_x)
            
        def _leave(_):
            self.canvas.unbind_all("<Shift-MouseWheel>")
            
        self.canvas.bind("<Enter>", _enter)
        self.canvas.bind("<Leave>", _leave)

    def _on_inner_configure(self, _=None):
        bbox = self.canvas.bbox("all")
        if bbox:
            self.canvas.configure(scrollregion=bbox)
        self.canvas.configure(height=self.inner.winfo_reqheight())
        self._update_hbar()

    def _on_canvas_configure(self, _=None):
        self._update_hbar()

    def _update_hbar(self):
        need = self.inner.winfo_reqwidth() > self.canvas.winfo_width() + 2
        if need and not self._hbar_shown:
            self.hbar.pack(side="bottom", fill="x")
            self._hbar_shown = True
        elif not need and self._hbar_shown:
            self.hbar.pack_forget()
            self._hbar_shown = False

    def _on_scroll(self, *args):
        self.hbar.set(*args)

    def pack(self, **kw): self.outer.pack(**kw)


# ─── Table ────────────────────────────────────────────────────────────────────

class Table:
    """Lightweight grid table with horizontal scroll."""

    def __init__(self, parent, columns, rows, row_height=40):
        self.frame = card(parent)
        self.frame.grid_columnconfigure(0, weight=1)
        hs = HScroll(self.frame, bg=CARD)
        hs.pack(fill="x", expand=True, padx=1, pady=1)
        content = hs.inner
        inner = ctk.CTkFrame(content, fg_color="transparent")
        inner.pack(fill="x")
        for c, (head, width) in enumerate(columns):
            inner.grid_columnconfigure(c, weight=0, minsize=width)
            ctk.CTkLabel(inner, text=head, font=("Segoe UI Semibold", 11.5),
                         text_color=TEXT_MUTED, anchor="w", width=width - 16).grid(
                row=0, column=c, sticky="ew", padx=(12, 0), pady=8)
        ctk.CTkFrame(content, fg_color=BORDER_LIGHT, height=1).pack(fill="x")
        body = ctk.CTkFrame(content, fg_color="transparent")
        body.pack(fill="x")
        if not rows:
            label(body, "No records found.", size=13, color=TEXT_MUTED).grid(
                row=0, column=0, pady=28, padx=20)
        ncols = len(columns)
        for r, row in enumerate(rows):
            if r % 2 == 1:
                z = ctk.CTkFrame(body, fg_color="#f8fafc", corner_radius=0)
                z.grid(row=r, column=0, columnspan=ncols, sticky="nsew")
            for c, (head, width) in enumerate(columns):
                body.grid_columnconfigure(c, weight=0, minsize=width)
                val = row[c] if c < len(row) else ""
                cell = self._make_cell(body, val, width)
                cell.grid(row=r, column=c, sticky="ew", padx=(12, 0), pady=5)
        self.body = body

    def _make_cell(self, parent, val, width):
        if isinstance(val, tuple) and val:
            kind = val[0]
            if kind == "badge":
                return badge(parent, val[1], max_width=width - 16)
            if kind == "buttons":
                f = ctk.CTkFrame(parent, fg_color="transparent")
                for action in val[1]:
                    text, bkind, cmd, *rest = (*action, None)[:4]
                    w = rest[0] if rest and rest[0] else 34
                    button(f, text, cmd, kind=bkind, width=w, height=26,
                           font=("Segoe UI", 12)).pack(side="left", padx=(0, 4))
                return f
            if kind == "link":
                return button(parent, val[1], val[2], kind="ghost", height=26)
        font = ("Segoe UI", 12.5)
        text = truncate_text(str(val), width - 16, font)
        return ctk.CTkLabel(parent, text=text, font=font, text_color=TEXT,
                            anchor="w", width=width - 16, justify="left")

    def pack(self, **kw):  self.frame.pack(**kw)
    def grid(self, **kw):  self.frame.grid(**kw)


# ─── Toast ────────────────────────────────────────────────────────────────────

def toast(app, message, kind="success"):
    colors = {
        "success": ("#dcfce7", "#166534"),
        "error":   ("#fee2e2", "#9f1239"),
        "warning": ("#fef3c7", "#92400e"),
        "info":    ("#dbeafe", "#1e40af"),
    }
    bg, fg = colors.get(kind, colors["info"])
    t = ctk.CTkLabel(app.root, text=message, font=("Segoe UI Semibold", 13),
                     fg_color=bg, text_color=fg, corner_radius=10, padx=18, pady=10)
    t.place(relx=1.0, rely=1.0, x=-20, y=-20, anchor="se")
    t.lift()
    t.after(3200, t.destroy)


# ─── Charts ───────────────────────────────────────────────────────────────────

def bar_chart(parent, data, height=130, color=PRIMARY, width=34):
    """data: list of (label, value)."""
    f = ctk.CTkFrame(parent, fg_color="transparent")
    maxv = max([v for _, v in data] + [1])
    for i, (lbl, v) in enumerate(data):
        col = ctk.CTkFrame(f, fg_color="transparent")
        col.grid(row=0, column=i, padx=5, sticky="ns")
        col.grid_rowconfigure(0, weight=1)
        ctk.CTkLabel(col, text=f"{int(v)}" if v == int(v) else f"{v:.0f}",
                     font=("Segoe UI Semibold", 10), text_color=TEXT_MUTED).grid(
            row=0, column=0, sticky="s", pady=(0, 2))
        bh = max(int(height * v / maxv), 2)
        bar = ctk.CTkFrame(col, fg_color=color, corner_radius=4, width=width, height=bh)
        bar.grid_propagate(False)
        bar.grid(row=1, column=0)
        ctk.CTkLabel(col, text=lbl, font=("Segoe UI", 10.5),
                     text_color=TEXT_MUTED).grid(row=2, column=0, pady=(4, 0))
    return f


def _compact_money(value):
    """Short, readable axis label for a financial figure."""
    v = float(value or 0)
    a = abs(v)
    if a >= 10000000:
        return f"{v/10000000:.1f}Cr"
    if a >= 100000:
        return f"{v/100000:.1f}L"
    if a >= 1000:
        return f"{v/1000:.1f}k"
    return f"{v:.0f}"


def grouped_bar_chart(parent, labels, series, height=250,
                      value_fmt=_compact_money, legend=True, tip_fmt=None):
    """Grouped bar chart drawn on a canvas (resizes with the window).

    ``series`` is a list of ``(name, color, values)`` where ``values`` has one
    entry per label. Negative values (e.g. a loss) are drawn below the zero
    line, so profit can fall as well as rise.

    Hovering a bar shows a tooltip with the exact amount for that bar. The
    short ``value_fmt`` is only used for the axis labels; ``tip_fmt`` formats
    the tooltip value (defaults to a grouped number with two decimals).
    """
    if tip_fmt is None:
        def tip_fmt(v):
            return f"{float(v or 0):,.2f}"

    frame = ctk.CTkFrame(parent, fg_color="transparent")

    if legend:
        lg = ctk.CTkFrame(frame, fg_color="transparent")
        lg.pack(anchor="w", padx=4, pady=(0, 6))
        for name, color, _ in series:
            item = ctk.CTkFrame(lg, fg_color="transparent")
            item.pack(side="left", padx=(0, 16))
            dot = ctk.CTkFrame(item, fg_color=color, width=12, height=12,
                               corner_radius=3)
            dot.pack(side="left", padx=(0, 6))
            dot.pack_propagate(False)
            ctk.CTkLabel(item, text=name, font=("Segoe UI", 11.5),
                         text_color=TEXT_MUTED).pack(side="left")

    canvas = tk.Canvas(frame, height=height, bg=CARD, highlightthickness=0)
    canvas.pack(fill="x", expand=True)

    state = {"w": 0}

    def redraw(_=None):
        w = canvas.winfo_width()
        if w <= 1:
            w = state.get("w") or 600
        state["w"] = w
        h = int(height)
        canvas.delete("all")
        if not labels:
            return

        all_vals = [float(v or 0) for _, _, vals in series for v in vals]
        vmax = max(all_vals + [0.0])
        vmin = min(all_vals + [0.0])
        if vmax == 0 and vmin == 0:
            vmax = 1.0
        span = vmax - vmin or 1.0

        left, right, top, bottom = 62, 14, 12, 30
        plot_w = max(w - left - right, 40)
        plot_h = max(h - top - bottom, 40)

        def y_of(v):
            return top + (vmax - float(v)) / span * plot_h

        # ── gridlines + value labels ──────────────────────────────────────
        steps = 4
        for i in range(steps + 1):
            v = vmin + span * i / steps
            y = y_of(v)
            canvas.create_line(left, y, left + plot_w, y, fill=BORDER_LIGHT)
            canvas.create_text(left - 8, y, anchor="e", text=value_fmt(v),
                               fill=TEXT_MUTED, font=("Segoe UI", 8))

        zero_y = y_of(0)
        canvas.create_line(left, zero_y, left + plot_w, zero_y, fill=BORDER)

        # ── bars (each one carries a hover tooltip with its exact value) ───
        def hide_tip(_=None):
            canvas.delete("chart_tip")

        def show_tip(event, text):
            hide_tip()
            tip = canvas.create_text(event.x + 14, event.y - 34, anchor="nw",
                                     text=text, fill="#ffffff", justify="left",
                                     font=("Segoe UI", 10), tags="chart_tip")
            box = canvas.bbox(tip)
            if not box:
                return
            x0, y0, x1, y1 = box
            # keep the tooltip fully inside the chart
            dx = max(0, x1 - (w - 4)) - max(0, 4 - x0)
            dy = max(0, y1 - (h - 2)) - max(0, 2 - y0)
            if dx or dy:
                canvas.move(tip, -dx, -dy)
                x0, y0, x1, y1 = (x0 - dx, y0 - dy, x1 - dx, y1 - dy)
            bg = canvas.create_rectangle(x0 - 7, y0 - 4, x1 + 7, y1 + 4,
                                         fill="#0f172a", outline="#0f172a",
                                         tags="chart_tip")
            canvas.tag_raise(tip, bg)

        n = len(labels)
        group_w = plot_w / n
        inner = group_w * 0.76
        bar_w = max(inner / max(len(series), 1), 3)
        for i, label in enumerate(labels):
            gx = left + i * group_w + (group_w - inner) / 2
            for s_i, (s_name, color, vals) in enumerate(series):
                v = float(vals[i] or 0) if i < len(vals) else 0.0
                x0 = gx + s_i * bar_w
                y0, y1 = y_of(0), y_of(v)
                top_y, bot_y = min(y0, y1), max(y0, y1)
                if abs(y1 - y0) < 1.5:          # keep zero-value bars visible
                    bot_y = top_y + 1.5
                bar = canvas.create_rectangle(x0, top_y, x0 + bar_w - 1.5, bot_y,
                                              fill=color, outline=color)
                tip_text = f"{label}  ·  {s_name}\n{tip_fmt(v)}"
                canvas.tag_bind(bar, "<Enter>",
                                lambda e, t=tip_text: show_tip(e, t))
                canvas.tag_bind(bar, "<Leave>", hide_tip)
            canvas.create_text(left + i * group_w + group_w / 2,
                               top + plot_h + 12, text=str(label),
                               fill=TEXT_MUTED, font=("Segoe UI", 10))

    canvas.bind("<Configure>", redraw)
    canvas.bind("<Leave>", lambda _e: canvas.delete("chart_tip"))
    frame.after(60, redraw)
    return frame


def progress_row(parent, lbl_text, amount, pct, color=PRIMARY):
    row = ctk.CTkFrame(parent, fg_color="transparent")
    head = ctk.CTkFrame(row, fg_color="transparent")
    head.pack(fill="x")
    label(head, lbl_text, size=12).pack(side="left")
    label(head, amount, size=12, bold=True).pack(side="right")
    track = ctk.CTkFrame(row, fg_color=BORDER, corner_radius=999, height=7)
    track.pack(fill="x", pady=(4, 8))
    track.grid_propagate(False)
    fill = ctk.CTkFrame(track, fg_color=color, corner_radius=999, height=7)
    fill.place(relx=0, rely=0.5, anchor="w", relheight=1, relwidth=max(pct / 100, 0.01))
    return row


def pie_chart(parent, data, size=130):
    """data: list of (label, value, color)."""
    f = ctk.CTkFrame(parent, fg_color="transparent")
    total = sum(v for _, v, _ in data)
    if total == 0:
        ctk.CTkLabel(f, text="No Data", text_color=TEXT_MUTED).pack()
        return f
    canvas = tk.Canvas(f, width=size, height=size, bg=CARD, highlightthickness=0)
    canvas.pack(side="left", padx=8)
    start = 0
    for lbl, v, clr in data:
        extent = 360 * (v / total)
        canvas.create_arc(4, 4, size - 4, size - 4, start=start, extent=extent,
                          fill=clr, outline=CARD, width=2)
        start += extent
    legend = ctk.CTkFrame(f, fg_color="transparent")
    legend.pack(side="left", padx=(8, 0), pady=8)
    for lbl, v, clr in data:
        row = ctk.CTkFrame(legend, fg_color="transparent")
        row.pack(anchor="w", pady=2)
        dot = ctk.CTkFrame(row, fg_color=clr, width=10, height=10, corner_radius=5)
        dot.pack(side="left", padx=(0, 6))
        dot.pack_propagate(False)
        ctk.CTkLabel(row, text=f"{lbl} ({int(v)})", font=("Segoe UI", 11.5),
                     text_color=TEXT_MUTED).pack(side="left")
    return f
