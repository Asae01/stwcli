"""Turn a spoken sentence into an action, and carry it out."""
import difflib
import os
import re
import subprocess
import sys
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()

# name -> (spoken aliases, Windows registry value, fallback folder under home)
KNOWN_FOLDERS = {
    "Downloads": (["downloads", "download"], "{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
    "Documents": (["documents", "document", "docs", "my documents"], "Personal", "Documents"),
    "Desktop":   (["desktop"], "Desktop", "Desktop"),
    "Pictures":  (["pictures", "picture", "photos", "photo", "images"], "My Pictures", "Pictures"),
    "Music":     (["music", "songs"], "My Music", "Music"),
    "Videos":    (["videos", "video", "movies"], "My Video", "Videos"),
    "Home":      (["home", "user", "user folder", "home folder"], None, ""),
}

# spoken name -> what to launch (Windows ShellExecute names)
APPS = {
    "notepad": "notepad",
    "calculator": "calc",
    "paint": "mspaint",
    "file explorer": "explorer",
    "explorer": "explorer",
    "settings": "ms-settings:",
    "task manager": "taskmgr",
    "command prompt": "cmd",
    "cmd": "cmd",
    "powershell": "powershell",
    "chrome": "chrome",
    "edge": "msedge",
    "vs code": "code",
    "vscode": "code",
}

QUIT_PHRASES = {"exit", "quit", "stop listening", "goodbye", "bye", "close stwcli"}

TRIGGER_RE = re.compile(
    r"^(?:(?:hey|ok|okay|please|can you|could you|would you|kindly)\s+)*"
    r"(open|find|show|go to|take me to|launch|start|run|search for|search|look for|locate)\b\s*(.*)$"
)
FILLER = {"me", "my", "the", "a", "an", "up", "folder", "folders", "directory",
          "please", "for", "app", "application", "program", "to", "called", "named", "now"}
SKIP_DIRS = {"appdata", "node_modules", "$recycle.bin", "__pycache__", "venv",
             "site-packages", "windows", "program files", "program files (x86)"}


@dataclass
class Command:
    action: str               # "open" | "quit"
    target: str = ""
    kind: str | None = None   # "folder" | "app" | None (unspecified)


def parse(text):
    """'find me downloads folder' -> Command('open', 'downloads', 'folder').
    Returns None if the sentence isn't a command."""
    t = re.sub(r"[^\w\s']", " ", text.lower())
    t = re.sub(r"\s+", " ", t).strip()
    if t in QUIT_PHRASES:
        return Command("quit")
    m = TRIGGER_RE.match(t)
    if not m:
        return None
    words = m.group(2).split()
    kind = None
    if any(w in ("folder", "folders", "directory") for w in words):
        kind = "folder"
    elif any(w in ("app", "application", "program") for w in words):
        kind = "app"
    target = " ".join(w for w in words if w not in FILLER)
    return Command("open", target, kind) if target else None


# ---------------- folders ----------------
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
    """Resolve 'downloads', 'my documents', etc. Handles OneDrive-redirected folders."""
    for _name, (aliases, reg, fallback) in KNOWN_FOLDERS.items():
        if target in aliases:
            for p in (_registry_folder(reg), HOME / fallback):
                if p and p.is_dir():
                    return p
    return None


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def find_folder(target, roots=None, max_depth=4, time_limit=8.0):
    """Breadth-first search under your home folder for a folder whose name
    matches what you said (fuzzy, so 'first project' finds 'First Project')."""
    want = _norm(target)
    if not want:
        return None
    best_score, best_path = 0.0, None
    deadline = time.monotonic() + time_limit
    dq = deque((Path(r), 0) for r in (roots or [HOME]))
    while dq and time.monotonic() < deadline:
        d, depth = dq.popleft()
        try:
            entries = list(os.scandir(d))
        except OSError:
            continue
        for e in entries:
            try:
                if not e.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            name = e.name
            if name.startswith(".") or name.lower() in SKIP_DIRS:
                continue
            have = _norm(name)
            if have == want:
                return Path(e.path)
            score = difflib.SequenceMatcher(None, want, have).ratio()
            if len(want) >= 4 and want in have:
                score = max(score, 0.85)
            if score > best_score:
                best_score, best_path = score, Path(e.path)
            if depth + 1 < max_depth:
                dq.append((Path(e.path), depth + 1))
    return best_path if best_score >= 0.75 else None


# ---------------- opening things ----------------
def open_path(path):
    if sys.platform == "win32":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def open_app(name):
    cmd = APPS[name]
    if sys.platform == "win32":
        os.startfile(cmd)
    else:
        subprocess.Popen([cmd])
