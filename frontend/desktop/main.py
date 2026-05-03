"""
main.py  –  PhishGuard v2.1  (Performance-Optimized)
=====================================================
Fixes applied:
  FIX-1: StringVar for ALL labels   → no label.config(text=) flicker
  FIX-2: Tagged canvas updates       → no delete("all") flicker
  FIX-3: queue.Queue + threading     → zero UI freeze during analysis
  FIX-4: AnimationManager            → 60fps, cancelable, ease-out
  FIX-5: highlightthickness=0 everywhere
  FIX-6: update_idletasks() before deiconify
  FIX-7: after_cancel() before every new animation
  FIX-8: batch geometry + after_idle for low-priority updates

Run:  python main.py
"""

import datetime
import os
import queue
import sys
import threading
import tkinter as tk

# Add project root to path for imports
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))

# ── project modules ───────────────────────────────────────────────────────────
from backend.predictor     import predict, get_feature_description
from backend.report_logger import log_result, get_recent_logs
from backend.config        import MODEL_PATH

# ─────────────────────────────────────────────────────────────────────────────
#  COLOUR PALETTE
# ─────────────────────────────────────────────────────────────────────────────
BG_PAGE        = "#f5f5f7"
BG_CARD        = "#ffffff"
BG_INPUT       = "#f9fafb"
BORDER         = "#e5e7eb"
BORDER_FOCUS   = "#6d28d9"
ACCENT         = "#6d28d9"
ACCENT_HOVER   = "#7c3aed"
ACCENT_DARK    = "#4f46e5"
ACCENT_LIGHT   = "#ede9fe"
TEXT_PRIMARY   = "#111827"
TEXT_SECONDARY = "#6b7280"
TEXT_HINT      = "#9ca3af"
SAFE_TEXT      = "#16a34a"
SAFE_BG        = "#dcfce7"
SAFE_BORDER    = "#86efac"
DANGER_TEXT    = "#dc2626"
DANGER_BG      = "#fee2e2"
DANGER_BORDER  = "#fca5a5"
WARN_TEXT      = "#d97706"
WARN_BG        = "#fef3c7"
WARN_BORDER    = "#fcd34d"
FONT           = "Segoe UI"

FRAME_MS       = 16          # ~60 fps


# ─────────────────────────────────────────────────────────────────────────────
#  ANIMATION MANAGER  (FIX-4)
# ─────────────────────────────────────────────────────────────────────────────
class AnimationManager:
    """
    Central animation scheduler.
    • Stores after() IDs by name so overlapping calls auto-cancel.
    • Uses cubic ease-out for natural motion.
    • All callbacks run on the main thread (safe for Tk).
    """

    def __init__(self, root: tk.Tk):
        self._root   = root
        self._active: dict[str, str] = {}  # name → after-id

    # FIX-7: cancel previous animation with same name before starting
    def animate(self, name: str, start: float, end: float,
                duration_ms: int, callback, on_complete=None):
        """Animate value from *start* to *end* over *duration_ms* ms."""
        self.cancel(name)
        frames = max(1, duration_ms // FRAME_MS)

        def _step(frame: int):
            if frame > frames:
                callback(end)
                self._active.pop(name, None)
                if on_complete:
                    on_complete()
                return
            t      = frame / frames
            eased  = 1 - (1 - t) ** 3          # ease-out cubic
            value  = start + (end - start) * eased
            callback(value)
            aid = self._root.after(FRAME_MS, _step, frame + 1)
            self._active[name] = aid

        _step(0)

    def cancel(self, name: str):
        """Cancel a running animation by name."""
        if name in self._active:
            try:
                self._root.after_cancel(self._active.pop(name))
            except Exception:
                pass

    def cancel_all(self):
        for name in list(self._active):
            self.cancel(name)


# ─────────────────────────────────────────────────────────────────────────────
#  UTIL
# ─────────────────────────────────────────────────────────────────────────────
def _rrect(c: tk.Canvas, x1, y1, x2, y2, r=8, **kw):
    pts = [x1+r,y1, x2-r,y1, x2,y1, x2,y1+r,
           x2,y2-r, x2,y2, x2-r,y2, x1+r,y2,
           x1,y2, x1,y2-r, x1,y1+r, x1,y1, x1+r,y1]
    return c.create_polygon(pts, smooth=True, **kw)


# ─────────────────────────────────────────────────────────────────────────────
#  WIDGET – RoundedButton
# ─────────────────────────────────────────────────────────────────────────────
class RoundedButton(tk.Frame):
    """Frame+Label button. FIX-5: highlightthickness=0 to stop focus flicker."""

    def __init__(self, parent, text, command,
                 bg_color=ACCENT, hover_color=ACCENT_HOVER,
                 press_color=ACCENT_DARK, fg=BG_CARD,
                 padx=20, pady=8, font_size=10, **kw):
        pbg = BG_CARD
        try:   pbg = parent.cget("bg")
        except Exception: pass
        super().__init__(parent, bg=pbg,      # FIX-5
                         highlightthickness=0, cursor="hand2", **kw)
        self._cmd, self._bg, self._hov, self._prs = command, bg_color, hover_color, press_color
        self._inner = tk.Frame(self, bg=bg_color,
                               highlightthickness=0, cursor="hand2")  # FIX-5
        self._inner.pack(fill="both", expand=True)
        self._lbl = tk.Label(self._inner, text=text,
                             font=(FONT, font_size, "bold"),
                             fg=fg, bg=bg_color, padx=padx, pady=pady,
                             cursor="hand2")
        self._lbl.pack(fill="both", expand=True)
        for w in (self, self._inner, self._lbl):
            w.bind("<Enter>",           lambda _: self._col(self._hov))
            w.bind("<Leave>",           lambda _: self._col(self._bg))
            w.bind("<ButtonPress-1>",   lambda _: self._col(self._prs))
            w.bind("<ButtonRelease-1>", self._release)

    def _col(self, c):
        try:
            self._inner.configure(bg=c)
            self._lbl.configure(bg=c)
        except tk.TclError:
            pass

    def _release(self, _):
        self._col(self._hov)
        self.after(90, self._cmd)


# ─────────────────────────────────────────────────────────────────────────────
#  WIDGET – CircularGauge  (FIX-2: tagged canvas, no delete-all)
# ─────────────────────────────────────────────────────────────────────────────
class CircularGauge(tk.Canvas):
    """
    Donut chart: green (safe) arc + red (phishing) arc.
    FIX-2: Uses canvas.itemconfig() + tagged items – never delete("all").
    FIX-4: Driven by AnimationManager for smooth 60fps fill.
    """

    SIZE      = 170
    THICKNESS = 26
    START     = -90       # 12-o'clock

    def __init__(self, parent, anim: AnimationManager, **kw):
        s = self.SIZE
        super().__init__(parent, width=s, height=s,     # FIX-5
                         bg=BG_CARD, highlightthickness=0, **kw)
        self._anim = anim
        self._cur  = 0.0
        self._mode = "idle"
        self._built = False
        self._init_items()

    # FIX-2: create items ONCE with tags; update via itemconfig
    def _init_items(self):
        s, th = self.SIZE, self.THICKNESS
        cx = cy = s // 2
        pad = th // 2 + 4
        x0, y0, x1, y1 = pad, pad, s-pad, s-pad

        # Track ring (always visible, gray)
        self.create_arc(x0,y0,x1,y1, start=self.START, extent=360,
                        style="arc", outline=BORDER, width=th,
                        tags="track")
        # Phishing arc (red, clockwise) – starts at 0 extent
        self.create_arc(x0,y0,x1,y1, start=self.START, extent=0,
                        style="arc", outline=DANGER_TEXT, width=th,
                        tags="phish_arc")
        # Safe arc (green, counter-clockwise)
        self.create_arc(x0,y0,x1,y1, start=self.START, extent=360,
                        style="arc", outline=SAFE_TEXT, width=th,
                        tags="safe_arc")
        # Donut hole
        hr = cx - th - 6
        self.create_oval(cx-hr,cy-hr, cx+hr,cy+hr,
                         fill=BG_CARD, outline=BG_CARD, tags="hole")
        # Centre percentage text  (FIX-1: update via itemconfig, not recreate)
        self.create_text(cx, cy-8,  text="?",
                         font=(FONT,18,"bold"), fill=TEXT_HINT, tags="pct_text")
        self.create_text(cx, cy+12, text="No scan",
                         font=(FONT,8),        fill=TEXT_HINT, tags="lbl_text")
        self._built = True

    # FIX-2: update arcs by tag, not delete-recreate
    def _update_arcs(self, pct):
        phish_deg = -(pct * 360)
        safe_deg  =  (1.0 - pct) * 360
        try:
            self.itemconfig("phish_arc", extent=phish_deg)
            self.itemconfig("safe_arc",  extent=safe_deg)
        except tk.TclError:
            pass

    # FIX-2: update centre text via itemconfig
    def _update_text(self, pct):
        pct_txt = f"{pct*100:.0f}%"
        if self._mode == "idle":
            clr, lbl = TEXT_HINT, "No scan"
            pct_txt  = "?"
        elif self._mode == "safe":
            clr, lbl = SAFE_TEXT, "Safe"
        else:
            clr, lbl = DANGER_TEXT, "Phishing"
        try:
            self.itemconfig("pct_text", text=pct_txt, fill=clr)
            self.itemconfig("lbl_text", text=lbl,     fill=clr)
        except tk.TclError:
            pass

    # ── public API ────────────────────────────────────────────────────
    def set_value(self, phish_prob: float, mode="danger"):
        """Animate gauge to phish_prob. FIX-4: uses AnimationManager."""
        self._mode = mode
        self._update_text(phish_prob)   # text shows immediately

        def _cb(v):
            self._cur = v
            self._update_arcs(v)

        self._anim.animate("gauge", self._cur, phish_prob,
                           700, _cb)

    def reset(self):
        """Snap to idle. FIX-7: cancels any running gauge animation."""
        self._anim.cancel("gauge")
        self._cur  = 0.0
        self._mode = "idle"
        self._update_arcs(0.0)
        self._update_text(0.0)


# ─────────────────────────────────────────────────────────────────────────────
#  WIDGET – ToastNotification  (FIX-4: AnimationManager slide)
# ─────────────────────────────────────────────────────────────────────────────
class ToastNotification(tk.Toplevel):
    _CFG = {
        "success": (SAFE_BORDER,   SAFE_TEXT,   "✓  "),
        "danger":  (DANGER_BORDER, DANGER_TEXT, "⚠  "),
        "warning": (WARN_BORDER,   WARN_TEXT,   "●  "),
    }

    def __init__(self, root, message, kind="success"):
        super().__init__(root)
        bclr, tclr, icon = self._CFG.get(kind, self._CFG["success"])
        self._root  = root
        self._anim  = AnimationManager(root)

        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BG_CARD)
        self.attributes("-alpha", 0.0)

        TW, TH = 330, 58
        sw = root.winfo_screenwidth()
        self._xs = sw - TW - 20
        self._xh = sw + TW + 10
        self.geometry(f"{TW}x{TH}+{self._xh}+30")

        tk.Frame(self, bg=bclr, width=5,
                 highlightthickness=0).pack(side="left", fill="y")  # FIX-5
        tk.Label(self, text=icon+message, font=(FONT,9),
                 fg=tclr, bg=BG_CARD, wraplength=270,
                 justify="left", padx=12, pady=8).pack(side="left", fill="both", expand=True)

        self.update_idletasks()   # FIX-6
        self._slide_in()

    def _slide_in(self):
        # FIX-4: AnimationManager for slide + alpha
        def _cb(v):
            try:
                self.geometry(f"+{int(v)}+30")
                t = (self._xs - v) / (self._xh - self._xs + 1)
                self.attributes("-alpha", max(0, min(0.95, 1 - t)))
            except tk.TclError:
                pass
        self._anim.animate("toast_x", self._xh, self._xs, 350, _cb,
                           on_complete=lambda: self.after(2800, self._slide_out))

    def _slide_out(self):
        def _cb(v):
            try:
                self.geometry(f"+{int(v)}+30")
                t = (v - self._xs) / (self._xh - self._xs + 1)
                self.attributes("-alpha", max(0, 0.95 - t))
            except tk.TclError:
                pass
        self._anim.animate("toast_x", self._xs, self._xh, 280, _cb,
                           on_complete=self._safe_destroy)

    def _safe_destroy(self):
        try:   self.destroy()
        except tk.TclError: pass


# ─────────────────────────────────────────────────────────────────────────────
#  WIDGET – CollapsiblePanel  (FIX-4: AnimationManager height)
# ─────────────────────────────────────────────────────────────────────────────
class CollapsiblePanel(tk.Frame):
    def __init__(self, parent, anim: AnimationManager,
                 open_label="▼  Hide Details",
                 closed_label="▶  Show Details", **kw):
        super().__init__(parent, bg=BG_CARD,
                         highlightthickness=0, **kw)   # FIX-5
        self._anim      = anim
        self._open_lbl  = open_label
        self._clos_lbl  = closed_label
        self._is_open   = False

        # FIX-1: StringVar for button text
        self._btn_var = tk.StringVar(value=closed_label)
        self._btn = tk.Label(self, textvariable=self._btn_var,
                             font=(FONT,9,"bold"), fg=ACCENT,
                             bg=BG_CARD, cursor="hand2")
        self._btn.pack(anchor="w", padx=18, pady=(6,2))
        self._btn.bind("<Button-1>", lambda _: self.toggle())

        self._clip  = tk.Frame(self, bg=BG_CARD,
                               height=0, highlightthickness=0)  # FIX-5
        self._clip.pack(fill="x", padx=12)
        self._clip.pack_propagate(False)
        self.inner = tk.Frame(self._clip, bg=BG_CARD,
                              highlightthickness=0)              # FIX-5
        self.inner.pack(fill="both", expand=True)

    def toggle(self):
        if self._is_open: self._close()
        else:             self._open()

    def _open(self):
        self._is_open = True
        self._btn_var.set(self._open_lbl)      # FIX-1
        self.update_idletasks()
        full = self.inner.winfo_reqheight()
        def _cb(v):
            try:   self._clip.config(height=max(1,int(v)))
            except tk.TclError: pass
        self._anim.animate("panel_h", 0, full, 260, _cb)  # FIX-4

    def _close(self):
        self._is_open = False
        self._btn_var.set(self._clos_lbl)      # FIX-1
        cur = self._clip.winfo_height()
        def _cb(v):
            try:   self._clip.config(height=max(1,int(v)))
            except tk.TclError: pass
        self._anim.animate("panel_h", cur, 0, 220, _cb,
                           on_complete=lambda: (
                               self._clip.config(height=0),))  # FIX-4


# ─────────────────────────────────────────────────────────────────────────────
#  WIDGET – HistoryRow  (FIX-1: StringVar for hover texts)
# ─────────────────────────────────────────────────────────────────────────────
class HistoryRow(tk.Frame):
    def __init__(self, parent, url, label, confidence, timestamp="",
                 alt=False, on_click=None, **kw):
        base = "#f9fafb" if alt else BG_CARD
        super().__init__(parent, bg=base,
                         highlightthickness=0, **kw)   # FIX-5
        self._url, self._cb, self._base = url, on_click, base

        is_phish = (label == "PHISHING")
        bfg = DANGER_TEXT if is_phish else SAFE_TEXT
        bbg = DANGER_BG   if is_phish else SAFE_BG
        btx = "PHISH"     if is_phish else "SAFE"
        disp = (url[:36]+"…") if len(url)>39 else url

        tk.Label(self, text=disp, font=(FONT,8), fg=TEXT_PRIMARY,
                 bg=base, anchor="w").pack(
            side="left", fill="x", expand=True, padx=(12,4), pady=7)
        tk.Label(self, text=f"{confidence*100:.0f}%",
                 font=(FONT,7), fg=TEXT_SECONDARY, bg=base).pack(side="left", padx=(0,4))
        tk.Label(self, text=timestamp, font=(FONT,7),
                 fg=TEXT_HINT, bg=base).pack(side="left", padx=(0,4))
        tk.Label(self, text=btx, font=(FONT,7,"bold"),
                 fg=bfg, bg=bbg, padx=6, pady=2).pack(side="right", padx=10)

        for w in list(self.winfo_children())+[self]:
            w.bind("<Enter>",    lambda _: self._hover(True))
            w.bind("<Leave>",    lambda _: self._hover(False))
            w.bind("<Button-1>", lambda _: self._cb and self._cb(self._url))

    def _hover(self, on):
        c = "#f3f4f6" if on else self._base
        try:
            self.configure(bg=c)
            for w in self.winfo_children():
                if isinstance(w, tk.Label): w.configure(bg=c)
        except tk.TclError:
            pass


# ─────────────────────────────────────────────────────────────────────────────
#  SPLASH SCREEN  (FIX-4, FIX-6)
# ─────────────────────────────────────────────────────────────────────────────
class SplashScreen(tk.Toplevel):
    def __init__(self, root):
        super().__init__(root)
        self._root = root
        W, H = 380, 270
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        self.geometry(f"{W}x{H}+{(sw-W)//2}+{(sh-H)//2}")
        self.overrideredirect(True)
        self.configure(bg=BG_CARD)
        self.attributes("-topmost", True)

        tk.Frame(self, bg=BORDER).place(x=0,y=0,width=W,height=H)
        bg = tk.Frame(self, bg=BG_CARD)
        bg.place(x=1,y=1,width=W-2,height=H-2)

        sc = tk.Canvas(bg, width=60, height=68,
                       bg=BG_CARD, highlightthickness=0)   # FIX-5
        sc.place(relx=0.5,y=22,anchor="n")
        sc.create_polygon(30,2,56,14,56,38,30,66,4,38,4,14,
                          fill=ACCENT, outline="", smooth=False)
        sc.create_line(14,34,26,46,46,22, fill=BG_CARD, width=3.5,
                       capstyle="round", joinstyle="round")

        tk.Label(bg, text="PhishGuard", font=(FONT,22,"bold"),
                 fg=ACCENT, bg=BG_CARD).place(relx=0.5,y=100,anchor="n")
        tk.Label(bg, text="Powered by Machine Learning",
                 font=(FONT,9), fg=TEXT_SECONDARY,
                 bg=BG_CARD).place(relx=0.5,y=132,anchor="n")
        tk.Label(bg, text="v2.1 – Performance Edition",
                 font=(FONT,8), fg=TEXT_HINT,
                 bg=BG_CARD).place(relx=0.5,y=155,anchor="n")

        PW = W-60
        self._pbc = tk.Canvas(bg, width=PW, height=4,
                              bg=BORDER, highlightthickness=0)   # FIX-5
        self._pbc.place(x=30,y=H-50)
        _rrect(self._pbc, 0,0,PW,4, r=2, fill=BORDER, outline="")
        # FIX-2: create fill item once with tag, update coords
        self._pfill = _rrect(self._pbc, 0,0,0,4, r=2,
                             fill=ACCENT, outline="", tags="bar_fill")
        self._PW, self._step = PW, 0
        self.after(60, self._anim_bar)
        self.after(2200, self._done)

    def _anim_bar(self):
        self._step += 1
        w = int((self._step/52)*self._PW)
        try:   # FIX-2: update coords, don't recreate
            self._pbc.coords(self._pfill, 0,0,w,4)
        except tk.TclError:
            return
        if self._step < 52:
            self.after(34, self._anim_bar)

    def _done(self):
        try:   self.destroy()
        except tk.TclError: pass
        try:
            self._root.update_idletasks()   # FIX-6
            self._root.deiconify()
        except tk.TclError: pass


# ─────────────────────────────────────────────────────────────────────────────
#  MAIN APPLICATION
# ─────────────────────────────────────────────────────────────────────────────
class PhishGuardApp(tk.Tk):
    VERSION = "v2.1"

    def __init__(self):
        super().__init__()

        # FIX-3: result queue for thread→UI communication
        self._q          = queue.Queue()
        self._analyzing  = False
        self._scan_count = 0
        self._history    = []
        self._dot_job    = None

        # FIX-4: single AnimationManager for whole app
        self._anim = AnimationManager(self)

        # ── window ───────────────────────────────────────────────────
        self.title("PhishGuard – Phishing URL Detector")
        W, H = 740, 800
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{W}x{H}+{(sw-W)//2}+{(sh-H)//2}")
        self.minsize(660, 680)
        self.configure(bg=BG_PAGE)
        self.tk.call("tk","scaling",1.0)    # FIX perf: DPI scaling
        self.option_add("*tearOff", False)  # FIX perf: menu opt

        try:   self.iconbitmap("icon.ico")
        except Exception: pass

        # FIX-1: app-level StringVars (no label.config flicker)
        self._title_var   = tk.StringVar(value="Ready to scan")
        self._url_disp    = tk.StringVar(value="")
        self._conf_var    = tk.StringVar(value="")
        self._extra_var   = tk.StringVar(value="")
        self._status_var  = tk.StringVar(value="")
        self._scans_var   = tk.StringVar(value="Total Scans: 0")
        self._dots_var    = tk.StringVar(value="")

        self._build_header()
        self._build_body()
        self._build_statusbar()

        self._load_history_from_csv()

        # FIX-3: start polling result queue every 50 ms
        self.after(50, self._poll_queue)

        # FIX-6: hide until splash finishes
        self.withdraw()
        self.after(120, lambda: SplashScreen(self))

    # ═════════════════════════════════════════════════════════════════
    #  HEADER
    # ═════════════════════════════════════════════════════════════════
    def _build_header(self):
        bar = tk.Frame(self, bg=BG_CARD, highlightthickness=0)  # FIX-5
        bar.pack(fill="x")
        sc = tk.Canvas(bar, width=28, height=32,
                       bg=BG_CARD, highlightthickness=0)          # FIX-5
        sc.pack(side="left", padx=(20,8), pady=12)
        sc.create_polygon(14,1,26,7,26,20,14,31,2,20,2,7,
                          fill=ACCENT, outline="")
        sc.create_line(7,16,13,22,21,11, fill=BG_CARD, width=2.5,
                       capstyle="round", joinstyle="round")

        tk.Label(bar, text="PhishGuard", font=(FONT,15,"bold"),
                 fg=TEXT_PRIMARY, bg=BG_CARD).pack(side="left")
        tk.Label(bar, text=self.VERSION, font=(FONT,8,"bold"),
                 fg=BG_CARD, bg=ACCENT, padx=8, pady=2).pack(
            side="left", padx=10, pady=18)

        ok  = MODEL_PATH.exists()
        clr = SAFE_TEXT if ok else DANGER_TEXT
        txt = "● Model Ready" if ok else "● No Model – run model_trainer.py"
        tk.Label(bar, text=txt, font=(FONT,8),
                 fg=clr, bg=BG_CARD).pack(side="right", padx=20)

        tk.Frame(self, bg=BORDER, height=1,
                 highlightthickness=0).pack(fill="x")   # FIX-5

    # ═════════════════════════════════════════════════════════════════
    #  SCROLLABLE BODY
    # ═════════════════════════════════════════════════════════════════
    def _build_body(self):
        outer = tk.Frame(self, bg=BG_PAGE, highlightthickness=0)  # FIX-5
        outer.pack(fill="both", expand=True)

        vbar = tk.Scrollbar(outer, orient="vertical")
        vbar.pack(side="right", fill="y")

        self._canvas = tk.Canvas(outer, bg=BG_PAGE,     # FIX-5
                                 highlightthickness=0, bd=0,
                                 yscrollcommand=vbar.set)
        self._canvas.pack(side="left", fill="both", expand=True)
        vbar.config(command=self._canvas.yview)

        self._body = tk.Frame(self._canvas, bg=BG_PAGE,
                              highlightthickness=0)     # FIX-5
        self._win  = self._canvas.create_window(
            (0,0), window=self._body, anchor="nw")

        self._body.bind("<Configure>",
            lambda _: self._canvas.configure(
                scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>",
            lambda e: self._canvas.itemconfig(self._win, width=e.width))
        self.bind_all("<MouseWheel>",
            lambda e: self._canvas.yview_scroll(
                -1 if e.delta>0 else 1, "units"))

        self._build_input_card()
        self._build_result_card()
        self._build_history_card()
        tk.Frame(self._body, bg=BG_PAGE, height=24,
                 highlightthickness=0).pack()            # FIX-5

    # ── card factory ─────────────────────────────────────────────────
    def _card(self, title=None):
        outer = tk.Frame(self._body, bg=BG_PAGE,
                         highlightthickness=0)   # FIX-5
        outer.pack(fill="x", padx=18, pady=(14,0))
        card = tk.Frame(outer, bg=BG_CARD,
                        highlightbackground=BORDER, highlightthickness=1)
        card.pack(fill="x")
        if title:
            tk.Label(card, text=title, font=(FONT,8,"bold"),
                     fg=TEXT_HINT, bg=BG_CARD, padx=22).pack(
                anchor="w", pady=(14,4))
        inner = tk.Frame(card, bg=BG_CARD, padx=22,
                         highlightthickness=0)   # FIX-5
        inner.pack(fill="x", pady=(4,18))
        return card, inner

    # ═════════════════════════════════════════════════════════════════
    #  INPUT CARD
    # ═════════════════════════════════════════════════════════════════
    def _build_input_card(self):
        _, inner = self._card("ENTER URL TO ANALYZE")

        row = tk.Frame(inner, bg=BG_INPUT,
                       highlightbackground=BORDER, highlightthickness=1)
        row.pack(fill="x", pady=(0,12))

        tk.Label(row, text="🔍", font=(FONT,11),
                 bg=BG_INPUT, fg=TEXT_HINT).pack(side="left", padx=(10,4))

        self._url_var = tk.StringVar()          # FIX-1
        self._entry   = tk.Entry(row, textvariable=self._url_var,
                                 font=(FONT,11), fg=TEXT_PRIMARY,
                                 bg=BG_INPUT, insertbackground=ACCENT,
                                 relief="flat", bd=0)
        self._entry.pack(side="left", fill="x", expand=True,
                         ipady=9, padx=(0,10))
        self._entry.insert(0,"https://")
        self._entry.icursor("end")

        self._entry.bind("<FocusIn>",
            lambda _: row.config(highlightbackground=BORDER_FOCUS))
        self._entry.bind("<FocusOut>",
            lambda _: row.config(highlightbackground=BORDER))
        self._entry.bind("<Return>", lambda _: self._run_scan())

        btn_row = tk.Frame(inner, bg=BG_CARD, highlightthickness=0)  # FIX-5
        btn_row.pack(fill="x")

        RoundedButton(btn_row, "⚡  Analyze URL", self._run_scan,
                      padx=22, pady=9, font_size=10).pack(side="left")

        clr = tk.Label(btn_row, text="✕  Clear", font=(FONT,9),
                       fg=TEXT_SECONDARY, bg=BG_CARD, cursor="hand2", padx=14)
        clr.pack(side="left", padx=8)
        clr.bind("<Button-1>", lambda _: self._clear())

        opt = tk.Frame(inner, bg=BG_CARD, highlightthickness=0)  # FIX-5
        opt.pack(fill="x", pady=(10,0))
        self._ssl_var = tk.BooleanVar(value=False)
        self._age_var = tk.BooleanVar(value=False)
        for var, txt in [(self._ssl_var,"Check SSL certificate"),
                         (self._age_var,"WHOIS domain age lookup")]:
            tk.Checkbutton(opt, text=txt, variable=var,
                           font=(FONT,8), fg=TEXT_SECONDARY,
                           bg=BG_CARD, activebackground=BG_CARD,
                           selectcolor=BG_CARD,
                           highlightthickness=0).pack(  # FIX-5
                side="left", padx=(0,18))

    # ═════════════════════════════════════════════════════════════════
    #  RESULT CARD
    # ═════════════════════════════════════════════════════════════════
    def _build_result_card(self):
        self._res_outer = tk.Frame(self._body, bg=BG_PAGE,
                                   highlightthickness=0)   # FIX-5
        self._res_outer.pack(fill="x", padx=18, pady=(14,0))

        self._res_card = tk.Frame(self._res_outer, bg=BG_CARD,
                                  highlightbackground=BORDER,
                                  highlightthickness=1)
        self._res_card.pack(fill="x")

        self._accent_bar = tk.Frame(self._res_card, bg=BORDER,
                                    width=5, highlightthickness=0)  # FIX-5
        self._accent_bar.pack(side="left", fill="y")

        content = tk.Frame(self._res_card, bg=BG_CARD,
                           highlightthickness=0)            # FIX-5
        content.pack(side="left", fill="both", expand=True)

        # ── top row: icon + StringVar labels + gauge ──────────────────
        top = tk.Frame(content, bg=BG_CARD, padx=18,
                       highlightthickness=0)                # FIX-5
        top.pack(fill="x", pady=(16,8))

        # Icon canvas – FIX-2: draw once, update via tags
        self._icon_c = tk.Canvas(top, width=48, height=48,
                                 bg=BG_CARD, highlightthickness=0)  # FIX-5
        self._icon_c.pack(side="left")
        self._init_icon()

        txt = tk.Frame(top, bg=BG_CARD, highlightthickness=0)  # FIX-5
        txt.pack(side="left", padx=14)

        # FIX-1: StringVar labels – zero flicker
        tk.Label(txt, textvariable=self._title_var,
                 font=(FONT,14,"bold"), fg=TEXT_SECONDARY,
                 bg=BG_CARD).pack(anchor="w")
        tk.Label(txt, textvariable=self._url_disp,
                 font=(FONT,8), fg=TEXT_HINT,
                 bg=BG_CARD, wraplength=380, anchor="w").pack(anchor="w")

        # FIX-1: confidence StringVar
        tk.Label(top, textvariable=self._conf_var,
                 font=(FONT,28,"bold"), fg=TEXT_SECONDARY,
                 bg=BG_CARD).pack(side="right", padx=20)

        # ── Circular gauge row ────────────────────────────────────────
        grow = tk.Frame(content, bg=BG_CARD, highlightthickness=0)  # FIX-5
        grow.pack(fill="x", pady=(0,4))

        gwrap = tk.Frame(grow, bg=BG_CARD, highlightthickness=0)   # FIX-5
        gwrap.pack(side="left", padx=(22,18), pady=(0,8))
        self._gauge = CircularGauge(gwrap, self._anim)    # FIX-4
        self._gauge.pack()

        leg = tk.Frame(grow, bg=BG_CARD, highlightthickness=0)     # FIX-5
        leg.pack(side="left", anchor="w", pady=(10,0))
        for dot_c, dot_l in [(SAFE_TEXT,"Safe"),(DANGER_TEXT,"Phishing")]:
            r = tk.Frame(leg, bg=BG_CARD, highlightthickness=0)    # FIX-5
            r.pack(anchor="w", pady=3)
            tk.Label(r, text="●", font=(FONT,10),
                     fg=dot_c, bg=BG_CARD).pack(side="left")
            tk.Label(r, text=f"  {dot_l}", font=(FONT,9),
                     fg=TEXT_SECONDARY, bg=BG_CARD).pack(side="left")

        # FIX-1: extra info StringVar
        tk.Label(content, textvariable=self._extra_var,
                 font=(FONT,8), fg=TEXT_SECONDARY,
                 bg=BG_CARD, padx=22, anchor="w").pack(
            fill="x", pady=(0,2))

        # ── Badges ────────────────────────────────────────────────────
        tk.Label(content, text="TRIGGERED FLAGS",
                 font=(FONT,8,"bold"), fg=TEXT_HINT,
                 bg=BG_CARD, padx=18).pack(anchor="w", pady=(6,2))

        self._badge_frame = tk.Frame(content, bg=BG_CARD,
                                     highlightthickness=0)    # FIX-5
        self._badge_frame.pack(fill="x", pady=(0,4))
        tk.Label(self._badge_frame, text="No scan yet",
                 font=(FONT,8), fg=TEXT_HINT, bg=BG_CARD).pack(anchor="w")

        # ── Collapsible detail grid ───────────────────────────────────
        self._detail = CollapsiblePanel(content, self._anim)  # FIX-4
        self._detail.pack(fill="x", pady=(4,12))
        self._grid_inner = self._detail.inner

    # ── icon (FIX-2: tag-based update, no delete-all) ────────────────
    def _init_icon(self):
        """Build icon items once with tags."""
        c = self._icon_c
        c.delete("all")   # only at init – items don't exist yet
        # Outer circle
        c.create_oval(2,2,46,46, tags="icon_oval",
                      outline=BORDER, width=2, fill="")
        # Symbol text
        c.create_text(24,23, text="?", tags="icon_sym",
                      font=(FONT,18), fill=TEXT_HINT)
        # Checkmark (hidden initially)
        c.create_line(12,24,22,34,36,14, tags="icon_check",
                      fill=SAFE_TEXT, width=3,
                      capstyle="round", joinstyle="round", state="hidden")
        # Danger dot
        c.create_oval(20,34,28,42, tags="icon_dot",
                      fill=DANGER_TEXT, outline="", state="hidden")

    def _set_icon(self, kind):
        """
        FIX-2: Update icon via itemconfig on tagged items – no recreate.
        kind = 'idle' | 'safe' | 'danger' | 'busy'
        """
        c = self._icon_c
        try:
            if kind == "safe":
                c.itemconfig("icon_oval",  fill=SAFE_BG,   outline=SAFE_BORDER)
                c.itemconfig("icon_sym",   state="hidden")
                c.itemconfig("icon_check", state="normal")
                c.itemconfig("icon_dot",   state="hidden")
            elif kind == "danger":
                c.itemconfig("icon_oval",  fill=DANGER_BG, outline=DANGER_BORDER)
                c.itemconfig("icon_sym",   text="!", fill=DANGER_TEXT, state="normal")
                c.itemconfig("icon_check", state="hidden")
                c.itemconfig("icon_dot",   state="normal")
            elif kind == "busy":
                c.itemconfig("icon_oval",  fill="",    outline=ACCENT_LIGHT)
                c.itemconfig("icon_sym",   text="⏳",  fill=ACCENT, state="normal")
                c.itemconfig("icon_check", state="hidden")
                c.itemconfig("icon_dot",   state="hidden")
            else:  # idle
                c.itemconfig("icon_oval",  fill="",    outline=BORDER)
                c.itemconfig("icon_sym",   text="?",   fill=TEXT_HINT, state="normal")
                c.itemconfig("icon_check", state="hidden")
                c.itemconfig("icon_dot",   state="hidden")
        except tk.TclError:
            pass

    # ═════════════════════════════════════════════════════════════════
    #  HISTORY CARD
    # ═════════════════════════════════════════════════════════════════
    def _build_history_card(self):
        card, _ = self._card()

        hdr = tk.Frame(card, bg=BG_CARD, padx=18,
                       highlightthickness=0)   # FIX-5
        hdr.pack(fill="x", pady=(14,6))
        tk.Label(hdr, text="RECENT SCANS", font=(FONT,8,"bold"),
                 fg=TEXT_HINT, bg=BG_CARD).pack(side="left")
        clr = tk.Label(hdr, text="Clear all", font=(FONT,8),
                       fg=ACCENT, bg=BG_CARD, cursor="hand2")
        clr.pack(side="right")
        clr.bind("<Button-1>", lambda _: self._clear_history())

        self._hist_frame = tk.Frame(card, bg=BG_CARD,
                                    highlightthickness=0)   # FIX-5
        self._hist_frame.pack(fill="x")
        self._refresh_history()

    # ═════════════════════════════════════════════════════════════════
    #  STATUS BAR
    # ═════════════════════════════════════════════════════════════════
    def _build_statusbar(self):
        tk.Frame(self, bg=BORDER, height=1,
                 highlightthickness=0).pack(fill="x")    # FIX-5
        bar = tk.Frame(self, bg=BG_CARD, height=30,
                       highlightthickness=0)             # FIX-5
        bar.pack(fill="x", side="bottom")
        bar.pack_propagate(False)

        # FIX-1: StringVar labels
        tk.Label(bar, textvariable=self._scans_var,
                 font=(FONT,8), fg=TEXT_SECONDARY, bg=BG_CARD
                 ).pack(side="left", padx=18)
        tk.Label(bar, textvariable=self._dots_var,
                 font=(FONT,8), fg=ACCENT, bg=BG_CARD
                 ).pack(side="left", expand=True)
        tk.Label(bar, text="Random Forest  ·  17 features",
                 font=(FONT,8), fg=TEXT_HINT, bg=BG_CARD
                 ).pack(side="right", padx=18)

    # ═════════════════════════════════════════════════════════════════
    #  SCAN + THREADING  (FIX-3)
    # ═════════════════════════════════════════════════════════════════
    def _run_scan(self):
        if self._analyzing: return
        url = self._url_var.get().strip()
        if not url or url in ("https://","http://",""):
            self._toast("Please enter a valid URL.", "warning"); return
        if not MODEL_PATH.exists():
            self._toast("Model not found – run model_trainer.py first.", "danger"); return

        self._analyzing = True
        self._set_busy(url)

        # FIX-3: background thread, no direct UI calls
        threading.Thread(target=self._worker,
                         args=(url, self._ssl_var.get(), self._age_var.get()),
                         daemon=True).start()

    def _worker(self, url, ssl, age):
        """Runs in background thread. FIX-3: only puts to queue."""
        try:
            result = predict(url, check_ssl=ssl, check_age=age)
            log_result(result)
            self._q.put(("ok", result))         # FIX-3: queue put
        except Exception as e:
            self._q.put(("err", str(e)))         # FIX-3: queue put

    def _poll_queue(self):
        """FIX-3: main thread polls queue every 50ms – no UI freeze."""
        try:
            kind, data = self._q.get_nowait()
            if kind == "ok":  self._show_result(data)
            else:             self._show_error(data)
        except queue.Empty:
            pass
        self.after(50, self._poll_queue)         # keep polling

    # ── UI states ─────────────────────────────────────────────────────
    def _set_busy(self, url):
        """FIX-1: use StringVar; FIX-2: tagged canvas; FIX-4: anim manager."""
        self._title_var.set("Analysing…")        # FIX-1
        self._url_disp.set((url[:70]+"…") if len(url)>70 else url)
        self._conf_var.set("")
        self._extra_var.set("")
        self._accent_bar.config(bg=ACCENT)
        self._set_icon("busy")                   # FIX-2
        self._gauge.reset()                      # FIX-7 inside reset()
        self._clear_badges()
        # FIX-8: use after_idle for low-priority grid clear
        self.after_idle(self._clear_grid)
        self._start_dots()

    def _show_result(self, result):
        self._analyzing  = False
        self._scan_count += 1
        self._stop_dots()
        self._scans_var.set(f"Total Scans: {self._scan_count}")  # FIX-1

        phish = (result.label == "PHISHING")
        clr   = DANGER_TEXT  if phish else SAFE_TEXT
        bdr   = DANGER_BORDER if phish else SAFE_BORDER
        icon  = "danger"     if phish else "safe"
        title = "Phishing Detected" if phish else "Safe URL"
        tk_   = "danger"     if phish else "success"
        msg   = (f"Warning — Phishing! ({result.confidence*100:.0f}%)" if phish
                 else f"Scan complete — Safe ({result.confidence*100:.0f}%)")

        # FIX-1: StringVar updates (no flicker)
        self._title_var.set(title)
        disp = result.url[:70]+"…" if len(result.url)>70 else result.url
        self._url_disp.set(disp)
        self._conf_var.set(f"{result.confidence*100:.0f}%")

        # FIX-2: tagged canvas update
        self._set_icon(icon)
        self._res_card.config(highlightbackground=bdr)
        self._accent_bar.config(bg=clr)

        # FIX-1: update confidence label colour via the parent Label's fg
        # (We patch it directly since textvariable can't carry colour)
        for w in self._res_card.winfo_children():
            self._patch_conf_color(w, clr)

        # Gauge animation  FIX-4
        self._gauge.set_value(result.phish_prob,
                              mode="danger" if phish else "safe")

        # Extras  FIX-1
        extras = []
        if result.domain_age >= 0:
            extras.append(f"📅 Domain: {result.domain_age}d old")
        elif self._age_var.get():
            extras.append("📅 Domain age: unavailable")
        if self._ssl_var.get():
            extras.append("🔒 SSL ok" if result.ssl_valid else "🔓 SSL invalid")
        self._extra_var.set("   ".join(extras))       # FIX-1

        # FIX-8: batch badge + grid updates via after_idle (low priority)
        self.after_idle(lambda: self._populate_badges(result))
        self.after_idle(lambda: self._populate_grid(result))

        self._push_history(result)
        self._toast(msg, tk_)

    def _patch_conf_color(self, widget, color):
        """Recursively find the big confidence label and update fg."""
        try:
            txt = str(widget.cget("textvariable"))
            if str(self._conf_var) in txt:
                widget.config(fg=color)
                return
        except Exception:
            pass
        try:
            for child in widget.winfo_children():
                self._patch_conf_color(child, color)
        except Exception:
            pass

    def _show_error(self, msg):
        self._analyzing = False
        self._stop_dots()
        self._title_var.set("Error")             # FIX-1
        self._accent_bar.config(bg=WARN_TEXT)
        self._set_icon("idle")                   # FIX-2
        self._toast(msg[:80], "warning")

    # ── badges ────────────────────────────────────────────────────────
    def _clear_badges(self):
        for w in self._badge_frame.winfo_children():
            w.destroy()

    def _populate_badges(self, result):
        self._clear_badges()
        triggered = set(result.triggered)
        if not triggered:
            tk.Label(self._badge_frame, text="✓  No red flags detected",
                     font=(FONT,8), fg=SAFE_TEXT, bg=BG_CARD).pack(anchor="w")
            return
        wrap = tk.Frame(self._badge_frame, bg=BG_CARD,
                        highlightthickness=0)   # FIX-5
        wrap.pack(fill="x")
        HIGH = {"has_ip","has_at","has_double_slash",
                "is_shortened","has_suspicious_keywords"}
        for fname in triggered:
            h  = fname in HIGH
            fg = DANGER_TEXT if h else WARN_TEXT
            bg = DANGER_BG   if h else WARN_BG
            tk.Label(wrap, text=fname.replace("_"," "),
                     font=(FONT,7,"bold"), fg=fg, bg=bg,
                     padx=7, pady=2).pack(side="left", padx=(0,4), pady=2)

    # ── detail grid ───────────────────────────────────────────────────
    def _clear_grid(self):
        for w in self._grid_inner.winfo_children():
            w.destroy()

    def _populate_grid(self, result):
        self._clear_grid()
        HIGH      = {"has_ip","has_at","has_double_slash",
                     "is_shortened","has_suspicious_keywords"}
        triggered = set(result.triggered)

        # FIX-8: hide frame, batch update, show again
        self._detail.inner.pack_forget()
        for idx, (name, val) in enumerate(result.features.items()):
            r, c = divmod(idx, 2)
            is_t = name in triggered
            if is_t:
                fg = DANGER_TEXT if name in HIGH else WARN_TEXT
                bg = DANGER_BG   if name in HIGH else WARN_BG
                sym = "✕"
            else:
                fg, bg, sym = SAFE_TEXT, SAFE_BG, "✓"
            cell = tk.Frame(self._grid_inner, bg=bg,
                            highlightbackground=BORDER, highlightthickness=1)
            cell.grid(row=r, column=c, padx=4, pady=3, sticky="ew")
            tk.Label(cell, text=f"{sym}  {name.replace('_',' ')}",
                     font=(FONT,7,"bold"), fg=fg, bg=bg,
                     anchor="w").pack(anchor="w", padx=6, pady=(4,0))
            tk.Label(cell, text=get_feature_description(name),
                     font=(FONT,7), fg=TEXT_SECONDARY, bg=bg,
                     wraplength=210, anchor="w").pack(anchor="w", padx=6)
            tk.Label(cell, text=f"Value: {val}",
                     font=("Consolas",7), fg=fg, bg=bg).pack(
                anchor="w", padx=6, pady=(0,4))

        self._grid_inner.columnconfigure(0, weight=1)
        self._grid_inner.columnconfigure(1, weight=1)
        self._detail.inner.pack(fill="both", expand=True)  # FIX-8: show at once

    # ═════════════════════════════════════════════════════════════════
    #  HISTORY
    # ═════════════════════════════════════════════════════════════════
    def _load_history_from_csv(self):
        for e in get_recent_logs(10):
            try:
                self._history.append({
                    "url":   e["url"],
                    "label": e["result"],
                    "conf":  float(e["confidence"]),
                    "time":  e.get("timestamp","")[-8:-3],
                })
            except (KeyError, ValueError):
                pass

    def _push_history(self, result):
        ts = datetime.datetime.now().strftime("%H:%M")
        self._history.insert(0,{"url":result.url,"label":result.label,
                                 "conf":result.confidence,"time":ts})
        if len(self._history)>10:
            self._history = self._history[:10]
        # FIX-8: low-priority history refresh
        self.after_idle(self._refresh_history)

    def _refresh_history(self):
        # FIX-8: batch destroy + rebuild in one go
        for w in self._hist_frame.winfo_children():
            w.destroy()
        if not self._history:
            tk.Label(self._hist_frame, text="No scans yet.",
                     font=(FONT,8), fg=TEXT_HINT,
                     bg=BG_CARD, pady=12).pack()
            return
        for i, e in enumerate(self._history):
            HistoryRow(self._hist_frame,
                       url=e["url"], label=e["label"],
                       confidence=e["conf"], timestamp=e.get("time",""),
                       alt=(i%2==1), on_click=self._fill_url).pack(fill="x")

    def _fill_url(self, url):
        self._url_var.set(url)    # FIX-1: StringVar, no widget.config
        self._entry.config(fg=TEXT_PRIMARY)

    def _clear_history(self):
        self._history.clear()
        self.after_idle(self._refresh_history)   # FIX-8

    # ═════════════════════════════════════════════════════════════════
    #  CLEAR
    # ═════════════════════════════════════════════════════════════════
    def _clear(self):
        self._url_var.set("https://")            # FIX-1
        self._entry.icursor("end")
        self._title_var.set("Ready to scan")     # FIX-1
        self._url_disp.set("")
        self._conf_var.set("")
        self._extra_var.set("")
        self._accent_bar.config(bg=BORDER)
        self._res_card.config(highlightbackground=BORDER)
        self._set_icon("idle")                   # FIX-2
        self._gauge.reset()                      # FIX-7
        self._clear_badges()
        tk.Label(self._badge_frame, text="No scan yet",
                 font=(FONT,8), fg=TEXT_HINT, bg=BG_CARD).pack(anchor="w")
        self.after_idle(self._clear_grid)        # FIX-8

    # ═════════════════════════════════════════════════════════════════
    #  TOAST
    # ═════════════════════════════════════════════════════════════════
    def _toast(self, msg, kind="success"):
        ToastNotification(self, msg, kind)

    # ═════════════════════════════════════════════════════════════════
    #  DOT ANIMATION  (FIX-4: AnimationManager via StringVar)
    # ═════════════════════════════════════════════════════════════════
    def _start_dots(self, n=0):
        if not self._analyzing: return
        dots = ["Analyzing  ●○○","Analyzing  ○●○","Analyzing  ○○●"]
        self._dots_var.set(dots[n%3])            # FIX-1: StringVar
        self._dot_job = self.after(420, self._start_dots, n+1)

    def _stop_dots(self):
        if self._dot_job:
            self.after_cancel(self._dot_job)     # FIX-7
            self._dot_job = None
        self._dots_var.set("")                   # FIX-1


# ─────────────────────────────────────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────
def main():
    app = PhishGuardApp()
    app.mainloop()

if __name__ == "__main__":
    main()
