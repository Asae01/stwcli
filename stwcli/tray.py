import threading

import pystray
from PIL import Image, ImageDraw

from . import autostart


def _icon(paused):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 18, 62, 46], radius=14, fill=(0, 0, 0, 255), outline=(90, 90, 90, 255), width=2)
    d.ellipse([42, 26, 54, 38], fill=(142, 142, 147) if paused else (48, 209, 88))
    return img


class Tray:
    def __init__(self, paused, on_pause_change, on_config, on_quit):
        self.paused = paused
        self.on_pause_change = on_pause_change
        menu = pystray.Menu(
            pystray.MenuItem("Listening", self._toggle_pause, checked=lambda item: not paused.is_set(), default=True),
            pystray.MenuItem("Start with Windows", self._toggle_autostart,
                             checked=lambda item: autostart.is_enabled(), visible=autostart.supported()),
            pystray.MenuItem("Open config", lambda icon, item: on_config()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda icon, item: on_quit()),
        )
        self.icon = pystray.Icon("stwcli", _icon(False), "stwcli", menu)

    def _toggle_pause(self, icon, item):
        if self.paused.is_set():
            self.paused.clear()
        else:
            self.paused.set()
        self.icon.icon = _icon(self.paused.is_set())
        self.on_pause_change(self.paused.is_set())

    def _toggle_autostart(self, icon, item):
        if autostart.is_enabled():
            autostart.disable()
        else:
            autostart.enable()

    def start(self):
        threading.Thread(target=self.icon.run, daemon=True).start()

    def stop(self):
        self.icon.stop()
