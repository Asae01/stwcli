import ctypes
import difflib
import os
import re
import subprocess
import sys
import time
import webbrowser
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

HOME = Path.home()

KNOWN_FOLDERS = {
    "Downloads": (["downloads", "download"], "{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
    "Documents": (["documents", "document", "docs", "my documents"], "Personal", "Documents"),
    "Desktop":   (["desktop"], "Desktop", "Desktop"),
    "Pictures":  (["pictures", "picture", "photos", "photo", "images"], "My Pictures", "Pictures"),
    "Music":     (["music", "songs"], "My Music", "Music"),
    "Videos":    (["videos", "video", "movies"], "My Video", "Videos"),
    "Home":      (["home", "user", "user folder", "home folder"], None, ""),
}

QUIT_PHRASES = {"exit", "quit", "stop listening", "goodbye", "bye", "close stwcli"}

OPEN_RE = re.compile(
    r"\b(open|find|show|go to|take me to|launch|start|run|search for|search|look for|locate)\b\s*(.*)$"
)
CLOSE_RE = re.compile(r"\b(?:close|kill|exit|quit)\s+(.+)$")
SITE_FOR_RE = re.compile(r"\b(?:search|look up)\s+(\w+)\s+for\s+(.+)$")
FOR_ON_SITE_RE = re.compile(r"\b(?:search|look up)\s+(?:for\s+)?(.+?)\s+on\s+(\w+)$")
GOOGLE_RE = re.compile(r"\bgoogle\s+(.+)$")
LOCK_RE = re.compile(r"\block\s+(?:the\s+|my\s+)?(?:pc|computer|screen|laptop)\b")
SCREENSHOT_RE = re.compile(r"\b(?:screenshot|screen shot|screen capture)\b")
MUTE_RE = re.compile(r"\b(?:un)?mute\b")
VOLUME_RE = re.compile(r"\b(?:volume|sound)\s+(up|down)\b|\b(louder|quieter|softer)\b")

FILLER = {"me", "my", "the", "a", "an", "up", "folder", "folders", "directory", "file",
          "please", "for", "app", "application", "program", "to", "called", "named", "now"}
SKIP_DIRS = {"appdata", "node_modules", "$recycle.bin", "__pycache__", "venv", ".venv",
             "site-packages", "windows", "program files", "program files (x86)"}

PROCESS_NAMES = {"calc": "CalculatorApp.exe", "ms-settings:": "SystemSettings.exe", "explorer": None}
PROTECTED = {"explorer.exe", "dwm.exe", "winlogon.exe", "csrss.exe", "svchost.exe",
             "lsass.exe", "python.exe", "pythonw.exe"}

RISKY_EXTENSIONS = {
    ".exe", ".msi", ".msp", ".bat", ".cmd", ".com", ".scr", ".pif", ".cpl", ".msc", ".ps1", ".psm1",
    ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".reg", ".lnk", ".url", ".jar",
    ".py", ".pyw", ".appref-ms", ".application", ".gadget", ".inf", ".sys", ".dll",
    ".docm", ".xlsm", ".pptm", ".chm", ".iso", ".img", ".vhd", ".vhdx", ".diagcab",
    ".settingcontent-ms", ".library-ms", ".search-ms", ".mht", ".mhtml",
}

VK_VOLUME = {"mute": 0xAD, "down": 0xAE, "up": 0xAF}


@dataclass
class Command:
    action: str
    target: str = ""
    kind: str | None = None
    query: str = ""


def normalize(text):
    t = re.sub(r"[^\w\s']", " ", text.lower())
    return re.sub(r"\s+", " ", t).strip()


def _target(phrase):
    words = phrase.replace("file explorer", "explorer").split()
    kind = None
    if any(w in ("folder", "folders", "directory") for w in words):
        kind = "folder"
    elif "file" in words:
        kind = "file"
    elif any(w in ("app", "application", "program") for w in words):
        kind = "app"
    return " ".join(w for w in words if w not in FILLER), kind


def parse(text, search_sites=()):
    t = normalize(text)
    if not t:
        return None
    if any(t == q or t.endswith(" " + q) for q in QUIT_PHRASES):
        return Command("quit")
    if LOCK_RE.search(t):
        return Command("lock")
    if SCREENSHOT_RE.search(t):
        return Command("screenshot")
    if MUTE_RE.search(t):
        return Command("volume", "mute")
    if m := VOLUME_RE.search(t):
        return Command("volume", "up" if "up" in m.groups() or "louder" in m.groups() else "down")

    if (m := SITE_FOR_RE.search(t)) and m.group(1) in search_sites:
        return Command("web", m.group(1), query=m.group(2))
    if (m := FOR_ON_SITE_RE.search(t)) and m.group(2) in search_sites:
        return Command("web", m.group(2), query=m.group(1))
    if (m := GOOGLE_RE.search(t)) and "google" in search_sites:
        return Command("web", "google", query=m.group(1))

    for regex, action in ((CLOSE_RE, "close"), (OPEN_RE, "open")):
        if m := regex.search(t):
            target, kind = _target(m.groups()[-1])
            if target:
                return Command(action, target, kind)
    return None


def _registry_folder(value_name):
    if sys.platform != "win32" or not value_name:
        return None
    try:
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            val, _ = winreg.QueryValueEx(k, value_name)
        return Path(os.path.expandvars(val))
    except OSError:
        return None


def known_folder(target):
    for aliases, reg, fallback in KNOWN_FOLDERS.values():
        if target in aliases:
            for p in (_registry_folder(reg), HOME / fallback):
                if p and p.is_dir():
                    return p
    return None


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def find_path(target, roots=None, dirs_only=False, max_depth=4, time_limit=8.0):
    want = _norm(target)
    want_words = re.findall(r"[a-z0-9]+", target.lower())
    if not want:
        return None
    best_score, best_path = 0.0, None
    deadline = time.monotonic() + time_limit
    queue = deque((Path(r), 0) for r in (roots or [HOME]))
    while queue and time.monotonic() < deadline:
        folder, depth = queue.popleft()
        try:
            entries = list(os.scandir(folder))
        except OSError:
            continue
        for e in entries:
            name = e.name
            if name.startswith(".") or name.lower() in SKIP_DIRS:
                continue
            try:
                is_dir = e.is_dir(follow_symlinks=False)
                if not is_dir and (dirs_only or not e.is_file()):
                    continue
            except OSError:
                continue
            stem = name if is_dir else Path(name).stem
            have = _norm(stem)
            if have == want:
                return Path(e.path)
            score = difflib.SequenceMatcher(None, want, have).ratio()
            # "first project" should match "First Project v2" but not a long name that
            # merely mentions one of the words, like "Lecture 6 - Google Slides"
            name_words = re.findall(r"[a-z0-9]+", stem.lower())
            if all(w in name_words for w in want_words) and len(name_words) <= len(want_words) + 2:
                score = max(score, 0.85)
            if score > best_score:
                best_score, best_path = score, Path(e.path)
            if is_dir and depth + 1 < max_depth:
                queue.append((Path(e.path), depth + 1))
    return best_path if best_score >= 0.75 else None


def is_risky(path):
    return Path(path).suffix.lower() in RISKY_EXTENSIONS


def reveal(path):
    if sys.platform == "win32":
        subprocess.Popen(["explorer", f"/select,{path}"])
    else:
        _shell_open(Path(path).parent)


def _shell_open(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def open_path(path):
    path = Path(path)
    if path.is_file() and is_risky(path):
        reveal(path)
        return False
    _shell_open(path)
    return True


def open_url(url):
    webbrowser.open(url)


def launch(cmd):
    if sys.platform == "win32" and " " not in cmd:
        os.startfile(cmd)
    else:
        subprocess.Popen(cmd, shell=True)


def process_name(target, apps):
    cmd = apps.get(target, target.replace(" ", ""))
    if cmd in PROCESS_NAMES:
        return PROCESS_NAMES[cmd]
    name = Path(cmd.split(" --")[0].strip('"')).name
    return name if name.lower().endswith(".exe") else name + ".exe"


def close_app(name):
    if sys.platform == "win32":
        result = subprocess.run(["taskkill", "/IM", name], capture_output=True)
    else:
        result = subprocess.run(["pkill", "-x", Path(name).stem], capture_output=True)
    return result.returncode == 0


def _windows_only(what):
    if sys.platform != "win32":
        raise OSError(f"{what} only works on Windows for now")


def volume(direction, steps=5):
    _windows_only("Volume control")
    key = VK_VOLUME[direction]
    for _ in range(1 if direction == "mute" else steps):
        ctypes.windll.user32.keybd_event(key, 0, 0, 0)
        ctypes.windll.user32.keybd_event(key, 0, 2, 0)


def lock():
    _windows_only("Locking")
    ctypes.windll.user32.LockWorkStation()


def screenshot():
    from PIL import ImageGrab
    folder = (known_folder("pictures") or HOME) / "Screenshots"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"stwcli-{datetime.now():%Y%m%d-%H%M%S}.png"
    ImageGrab.grab(all_screens=True).save(path)
    return path
