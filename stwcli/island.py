"""A Dynamic-Island style status pill pinned to the top-center of the screen.

Thread-safe: call `set()` / `quit()` from any thread. `run()` must be called
on the main thread (Tkinter requirement).
"""
import math
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont

KEY = "#010203"   # this colour becomes fully transparent on Windows
PILL = "#000000"

COLORS = {
    "idle": "#30d158",       # small green "mic is on" dot
    "listening": "#30d158",
    "thinking": "#0a84ff",
    "searching": "#ff9f0a",
    "success": "#30d158",
    "error": "#ff453a",
}
ANIMATED = {"listening", "thinking", "searching"}


def _enable_dpi_awareness():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


class Island:
    def __init__(self):
        _enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("stwcli")
        self.root.overrideredirect(True)          # no title bar / border
        self.root.attributes("-topmost", True)
        self.root.configure(bg=KEY)
        if sys.platform == "win32":
            self.root.attributes("-transparentcolor", KEY)

        s = self.s = self.root.winfo_fpixels("1i") / 96.0   # DPI scale
        self.max_w = int(440 * s)
        self.win_h = int(52 * s)
        self.idle_w, self.idle_h = 110 * s, 28 * s
        self.active_h = 40 * s

        sw = self.root.winfo_screenwidth()
        self.root.geometry(f"{self.max_w}x{self.win_h}+{(sw - self.max_w) // 2}+{int(6 * s)}")

        self.canvas = tk.Canvas(self.root, width=self.max_w, height=self.win_h,
                                bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack()
        self.font = tkfont.Font(family="Segoe UI Semibold", size=11)

        # right-click the island to quit
        self.canvas.bind("<Button-3>", lambda e: self.quit())

        self.q = queue.Queue()
        self.state, self.text = "idle", ""
        self.tw, self.th = self.idle_w, self.idle_h      # target size
        self.cw, self.ch = self.idle_w, self.idle_h      # current size
        self.hide_at = None
        self.t = 0
        self.root.after(16, self._tick)

    # ---------- public API (any thread) ----------
    def set(self, state, text="", hold=None):
        """state: idle | listening | thinking | searching | success | error.
        hold: seconds before falling back to idle (None = stay)."""
        self.q.put(("set", state, text, hold))

    def quit(self):
        self.q.put(("quit",))

    def run(self):
        self.root.mainloop()

    # ---------- internals (Tk thread only) ----------
    def _apply(self, state, text, hold):
        self.state, self.text = state, text
        if state == "idle" or not text:
            self.tw, self.th = self.idle_w, self.idle_h
        else:
            sample = text + ("..." if state in ANIMATED else "")
            w = self.font.measure(sample) + self.active_h + 30 * self.s
            self.tw = min(max(w, 160 * self.s), self.max_w - 4)
            self.th = self.active_h
        self.hide_at = time.monotonic() + hold if hold else None

    def _drain(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                return
            if msg[0] == "quit":
                self.root.destroy()
                raise SystemExit
            self._apply(*msg[1:])

    def _tick(self):
        try:
            self._drain()
        except SystemExit:
            return
        if self.hide_at and time.monotonic() >= self.hide_at:
            self._apply("idle", "", None)

        # smooth spring-ish resize
        self.cw += (self.tw - self.cw) * 0.22
        self.ch += (self.th - self.ch) * 0.22
        self.t += 1
        self._draw()

        if self.t % 60 == 0:       # keep it above other windows
            self.root.attributes("-topmost", True)
            self.root.lift()
        self.root.after(16, self._tick)

    def _draw(self):
        c, s = self.canvas, self.s
        c.delete("all")
        w, h = self.cw, self.ch
        x0 = (self.max_w - w) / 2
        y0 = 4 * s
        x1, y1 = x0 + w, y0 + h
        cy = (y0 + y1) / 2

        # pill = two circles + a rectangle
        c.create_oval(x0, y0, x0 + h, y1, fill=PILL, outline=PILL)
        c.create_oval(x1 - h, y0, x1, y1, fill=PILL, outline=PILL)
        c.create_rectangle(x0 + h / 2, y0, x1 - h / 2, y1, fill=PILL, outline=PILL)

        color = COLORS.get(self.state, "#ffffff")
        if self.state == "idle":
            r = (2.5 + 0.8 * math.sin(self.t / 25)) * s     # slow breathing dot
            cx = x1 - h / 2 - 2 * s
            c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="")
            return

        pulse = 1 + 0.3 * math.sin(self.t / 5) if self.state in ANIMATED else 1
        r = 4.5 * s * pulse
        cx = x0 + h / 2 + 4 * s
        c.create_oval(cx - r, cy - r, cx + r, cy + r, fill=color, outline="")

        # only show text once the pill has (almost) finished growing
        if self.text and abs(self.tw - self.cw) < 14 * s:
            txt = self.text
            if self.state in ANIMATED:
                txt += "." * (1 + (self.t // 18) % 3)
            c.create_text(cx + 14 * s, cy, text=txt, anchor="w",
                          fill="#ffffff", font=self.font)


class NullIsland:
    """Used with --no-island: same API, does nothing visible."""

    def __init__(self):
        self._done = threading.Event()

    def set(self, state, text="", hold=None):
        pass

    def quit(self):
        self._done.set()

    def run(self):
        try:
            while not self._done.wait(0.2):
                pass
        except KeyboardInterrupt:
            pass
