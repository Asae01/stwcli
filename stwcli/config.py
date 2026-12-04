import os
import sys
import tomllib
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from pathlib import Path

BUILTIN_APPS = {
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

BUILTIN_WEBSITES = {
    "youtube": "https://www.youtube.com",
    "github": "https://github.com",
    "gmail": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai",
}

BUILTIN_SEARCH = {
    "google": "https://www.google.com/search?q={}",
    "youtube": "https://www.youtube.com/results?search_query={}",
    "github": "https://github.com/search?q={}",
    "spotify": "https://open.spotify.com/search/{}",
}

DEFAULT_TOML = """\
# stwcli config. Restart stwcli after editing.

wake = "hey computer"
model = "base.en"     # tiny.en, base.en, small.en, medium.en
language = "en"

# turn off actions you don't want voice to trigger:
# open, close, web, volume, lock, screenshot
disabled_actions = []

# "what you say" = 'path'   (single quotes so backslashes work)
[folders]
# "my project" = 'C:\\Users\\you\\Documents\\stwcli'

# "what you say" = "program to run"
[apps]
# spotify = "spotify"
# discord = 'C:\\Users\\you\\AppData\\Local\\Discord\\Update.exe --processStart Discord.exe'

# "what you say" = "url"
[websites]
# "my school" = "https://example.edu"

# "site" = "search url, {} is replaced by what you say"
[search]
# reddit = "https://www.reddit.com/search/?q={}"
"""


def config_path():
    if sys.platform == "win32" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "stwcli" / "config.toml"
    return Path.home() / ".config" / "stwcli" / "config.toml"


@dataclass
class Config:
    wake: str = "hey computer"
    model: str = "base.en"
    language: str = "en"
    folders: dict = field(default_factory=dict)
    apps: dict = field(default_factory=lambda: dict(BUILTIN_APPS))
    websites: dict = field(default_factory=lambda: dict(BUILTIN_WEBSITES))
    search: dict = field(default_factory=lambda: dict(BUILTIN_SEARCH))
    disabled_actions: set = field(default_factory=set)


def _lower_keys(d):
    return {str(k).lower().strip(): str(v) for k, v in d.items()}


def ensure_exists():
    path = config_path()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(DEFAULT_TOML, encoding="utf-8")
    return path


def load():
    cfg = Config()
    _add_search_homepages(cfg)
    path = ensure_exists()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        print(f"Config error in {path}: {e}\nUsing defaults.")
        return cfg

    cfg.wake = str(data.get("wake", cfg.wake)).lower()
    cfg.model = str(data.get("model", cfg.model))
    cfg.language = str(data.get("language", cfg.language))
    cfg.disabled_actions = {str(a).lower() for a in data.get("disabled_actions", [])}
    cfg.folders.update(_lower_keys(data.get("folders", {})))
    cfg.apps.update(_lower_keys(data.get("apps", {})))
    cfg.websites.update(_lower_keys(data.get("websites", {})))
    cfg.search.update(_lower_keys(data.get("search", {})))
    _add_search_homepages(cfg)
    return cfg


def _add_search_homepages(cfg):
    for site, url in cfg.search.items():
        if site not in cfg.websites:
            parts = urlsplit(url)
            cfg.websites[site] = f"{parts.scheme}://{parts.netloc}"
