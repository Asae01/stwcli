import math
import queue
import sys
import threading
import time
import tkinter as tk

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageTk

SUPERSAMPLE = 3

COLORS = {
    "idle": (48, 209, 88),
    "paused": (142, 142, 147),
    "listening": (48, 209, 88),
    "thinking": (10, 132, 255),
    "searching": (255, 159, 10),
    "success": (48, 209, 88),
    "error": (255, 69, 58),
    "heard": (255, 255, 255),
}
ANIMATED = {"listening", "thinking", "searching"}


def _enable_dpi_awareness():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def _load_font(size):
    for name in ("seguisb.ttf", "segoeui.ttf", "SF-Pro-Text-Semibold.otf", "DejaVuSans-Bold.ttf", "Arial.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


class _LayeredSurface:
    """Shows an RGBA image as a per-pixel-alpha window (Windows UpdateLayeredWindow)."""

    def __init__(self, root):
        import ctypes
        from ctypes import wintypes as wt

        class BLENDFUNCTION(ctypes.Structure):
            _fields_ = [("op", ctypes.c_ubyte), ("flags", ctypes.c_ubyte),
                        ("alpha", ctypes.c_ubyte), ("format", ctypes.c_ubyte)]

        class BITMAPINFOHEADER(ctypes.Structure):
            _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
                        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
                        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
                        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]

        self.ct, self.wt = ctypes, wt
        self.BLENDFUNCTION, self.BITMAPINFOHEADER = BLENDFUNCTION, BITMAPINFOHEADER
        u, g = ctypes.windll.user32, ctypes.windll.gdi32
        self.u, self.g = u, g

        # 64-bit handles get truncated without explicit types
        u.GetParent.restype = wt.HWND
        u.GetParent.argtypes = [wt.HWND]
        u.GetWindowLongW.restype = wt.LONG
        u.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
        u.SetWindowLongW.restype = wt.LONG
        u.SetWindowLongW.argtypes = [wt.HWND, ctypes.c_int, wt.LONG]
        u.GetDC.restype = wt.HDC
        u.GetDC.argtypes = [wt.HWND]
        u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
        u.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE),
                                          wt.HDC, ctypes.POINTER(wt.POINT), wt.COLORREF,
                                          ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
        g.CreateCompatibleDC.restype = wt.HDC
        g.CreateCompatibleDC.argtypes = [wt.HDC]
        g.CreateDIBSection.restype = wt.HBITMAP
        g.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT,
                                       ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
        g.SelectObject.restype = wt.HGDIOBJ
        g.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
        g.DeleteObject.argtypes = [wt.HGDIOBJ]
        g.DeleteDC.argtypes = [wt.HDC]

        root.update_idletasks()
        self.hwnd = u.GetParent(root.winfo_id())
        GWL_EXSTYLE, WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE = -20, 0x80000, 0x80, 0x08000000
        style = u.GetWindowLongW(self.hwnd, GWL_EXSTYLE)
        u.SetWindowLongW(self.hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE)

    def show(self, img, x, y):
        ct, wt, u, g = self.ct, self.wt, self.u, self.g
        w, h = img.size
        r, gr, b, a = img.split()
        premultiplied = Image.merge("RGBA", (ImageChops.multiply(b, a), ImageChops.multiply(gr, a),
                                             ImageChops.multiply(r, a), a))
        data = premultiplied.tobytes()

        header = self.BITMAPINFOHEADER(ct.sizeof(self.BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        screen_dc = u.GetDC(None)
        mem_dc = g.CreateCompatibleDC(screen_dc)
        bits = ct.c_void_p()
        bitmap = g.CreateDIBSection(mem_dc, ct.byref(header), 0, ct.byref(bits), None, 0)
        ct.memmove(bits, data, len(data))
        old = g.SelectObject(mem_dc, bitmap)

        blend = self.BLENDFUNCTION(0, 0, 255, 1)
        u.UpdateLayeredWindow(self.hwnd, screen_dc, ct.byref(wt.POINT(x, y)), ct.byref(wt.SIZE(w, h)),
                              mem_dc, ct.byref(wt.POINT(0, 0)), 0, ct.byref(blend), 2)

        g.SelectObject(mem_dc, old)
        g.DeleteObject(bitmap)
        g.DeleteDC(mem_dc)
        u.ReleaseDC(None, screen_dc)


class _TkSurface:
    def __init__(self, root):
        self.label = tk.Label(root, bd=0, bg="black")
        self.label.pack()

    def show(self, img, x, y):
        flat = Image.new("RGBA", img.size, (0, 0, 0, 255))
        flat.alpha_composite(img)
        self.photo = ImageTk.PhotoImage(flat)
        self.label.configure(image=self.photo)


class Island:
    def __init__(self):
        _enable_dpi_awareness()
        self.root = tk.Tk()
        self.root.title("stwcli")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)

        s = self.s = self.root.winfo_fpixels("1i") / 96.0
        self.W, self.H = int(480 * s), int(56 * s)
        self.x = (self.root.winfo_screenwidth() - self.W) // 2
        self.y = int(6 * s)
        self.root.geometry(f"{self.W}x{self.H}+{self.x}+{self.y}")

        self.font = _load_font(int(14 * s))
        self.idle_w, self.idle_h = 112 * s, 30 * s
        self.active_h = 38 * s

        self.surface = _LayeredSurface(self.root) if sys.platform == "win32" else _TkSurface(self.root)
        self.root.bind("<Button-3>", lambda e: self.quit())

        self.q = queue.Queue()
        self.mic_level = 0.0
        self.state, self.text, self.hide_at = "idle", "", None
        self.rest = "idle"
        self.tw, self.th = self.idle_w, self.idle_h
        self.cw, self.ch = self.idle_w, self.idle_h
        self.vw = self.vh = 0.0
        self.t0 = self.last_lift = time.monotonic()
        self.dirty = True
        self.root.after(16, self._tick)

    def set(self, state, text="", hold=None):
        self.q.put(("set", state, text, hold))

    def level(self, value):
        self.mic_level = max(0.0, min(1.0, value))

    def quit(self):
        self.q.put(("quit",))

    def run(self):
        self.root.mainloop()

    def _layout(self, state):
        h = self.active_h
        if state == "heard":
            return h * 0.5, h * 0.5
        return h * 0.42, h * 0.42 + 30 * self.s

    def _fit(self, text, max_w):
        if self.font.getlength(text) <= max_w:
            return text
        while text and self.font.getlength(text + "…") > max_w:
            text = text[:-1]
        return text + "…"

    def _apply(self, state, text, hold):
        self.state = state
        if state in ("idle", "paused"):
            self.rest = state
        if state in ("idle", "paused") or not text:
            self.text = ""
            self.tw, self.th = self.idle_w, self.idle_h
        else:
            _, text_x = self._layout(state)
            right_pad = self.active_h * 0.5
            self.text = self._fit(text, self.W - text_x - right_pad - 4)
            w = text_x + self.font.getlength(self.text) + right_pad
            self.tw = max(w, 150 * self.s)
            self.th = self.active_h
        self.hide_at = time.monotonic() + hold if hold else None
        self.dirty = True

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

    def _spring(self):
        moving = False
        for axis in ("w", "h"):
            cur, target, vel = getattr(self, "c" + axis), getattr(self, "t" + axis), getattr(self, "v" + axis)
            vel = (vel + (target - cur) * 0.16) * 0.68
            cur += vel
            if abs(target - cur) < 0.3 and abs(vel) < 0.3:
                cur, vel = target, 0.0
            else:
                moving = True
            setattr(self, "c" + axis, cur)
            setattr(self, "v" + axis, vel)
        return moving

    def _tick(self):
        try:
            self._drain()
        except SystemExit:
            return
        now = time.monotonic()
        if self.hide_at and now >= self.hide_at:
            self._apply(self.rest, "", None)

        animating = self._spring() or self.state in ANIMATED
        if animating or self.dirty:
            self.surface.show(self._render(now - self.t0), self.x, self.y)
            self.dirty = False

        if now - self.last_lift > 2:
            self.root.attributes("-topmost", True)
            self.last_lift = now
        self.root.after(16 if animating else 50, self._tick)

    def _render(self, t):
        s, S = self.s, SUPERSAMPLE
        u = s * S
        img = Image.new("RGBA", (self.W * S, self.H * S), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        w, h = self.cw, self.ch
        x0, y0 = (self.W - w) / 2, 2 * s
        cy = y0 + h / 2
        d.rounded_rectangle([x0 * S, y0 * S, (x0 + w) * S, (y0 + h) * S], radius=h * S / 2, fill=(0, 0, 0, 255))

        icon_left, text_x = self._layout(self.state)
        self._draw_icon(d, (x0 + icon_left + 11 * s) * S, cy * S, (x0 + w - h / 2) * S, u, t)

        img = img.resize((self.W, self.H), Image.LANCZOS)

        if self.text:
            fade = max(0.0, 1 - abs(self.tw - self.cw) / (24 * s))
            if fade > 0.05:
                peak = 170 if self.state == "heard" else 255
                v = int(peak * fade)
                ImageDraw.Draw(img).text((x0 + text_x, cy), self.text, font=self.font,
                                         fill=(v, v, v, 255), anchor="lm")
        return img

    def _draw_icon(self, d, cx, cy, right_x, u, t):
        color = COLORS[self.state]
        state = self.state

        if state in ("idle", "paused"):
            r = 3.2 * u
            d.ellipse([right_x - r, cy - r, right_x + r, cy + r], fill=color)
        elif state == "listening":
            bar_w, gap, lo, hi = 2.6 * u, 2.2 * u, 3 * u, 18 * u
            left = cx - (5 * bar_w + 4 * gap) / 2
            for i in range(5):
                wobble = 0.55 + 0.45 * math.sin(t * 9 + i * 1.3)
                bar_h = lo + (hi - lo) * min(1.0, self.mic_level * 1.6 * wobble + 0.08 * wobble)
                bx = left + i * (bar_w + gap)
                d.rounded_rectangle([bx, cy - bar_h / 2, bx + bar_w, cy + bar_h / 2], radius=bar_w / 2, fill=color)
        elif state in ("thinking", "searching"):
            r = 7 * u
            start = (t * 420) % 360
            d.arc([cx - r, cy - r, cx + r, cy + r], start, start + 270, fill=color, width=int(2.4 * u))
        elif state == "success":
            pts = [(cx - 6 * u, cy), (cx - 2 * u, cy + 4.5 * u), (cx + 6.5 * u, cy - 5 * u)]
            d.line(pts, fill=color, width=int(2.6 * u), joint="curve")
        elif state == "error":
            k = 5 * u
            d.line([(cx - k, cy - k), (cx + k, cy + k)], fill=color, width=int(2.6 * u))
            d.line([(cx - k, cy + k), (cx + k, cy - k)], fill=color, width=int(2.6 * u))


class NullIsland:
    def __init__(self):
        self._done = threading.Event()

    def set(self, state, text="", hold=None):
        pass

    def level(self, value):
        pass

    def quit(self):
        self._done.set()

    def run(self):
        try:
            while not self._done.wait(0.2):
                pass
        except KeyboardInterrupt:
            pass
