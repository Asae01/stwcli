import argparse
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from . import autostart, commands, config


def understand(text, cfg):
    cmd = commands.parse(text, cfg.search)
    if cmd is not None:
        return cmd
    from .semantic import get_matcher
    matcher = get_matcher()
    if matcher is None:
        return None
    cmd, score = matcher.parse(text, cfg)
    if cmd is not None:
        print(f"  (understood by meaning: {cmd.action} {cmd.target or cmd.query}, {score:.2f})")
    return cmd


def handle(text, island, cfg):
    cmd = understand(text, cfg)
    if cmd is None:
        print(f'  (not a command: "{text}")')
        island.set("error", f'"{text}"?', hold=2)
        return True
    if cmd.action in cfg.disabled_actions:
        print(f"  !! '{cmd.action}' is turned off in your config")
        island.set("error", f"{cmd.action.title()} is turned off", hold=2.5)
        return True
    if cmd.action == "quit":
        island.set("success", "Bye!", hold=1)
        time.sleep(1)
        return False
    try:
        ACTIONS[cmd.action](cmd, island, cfg)
    except OSError as e:
        print(f"  !! {e}")
        island.set("error", str(e), hold=3)
    return True


def _done(island, message):
    print(f"  -> {message}")
    island.set("success", message, hold=2.5)


def _fail(island, message):
    print(f"  !! {message}")
    island.set("error", message, hold=3)


def _open(cmd, island, cfg):
    target = cmd.target

    if target in cfg.folders:
        return _open_found(Path(os.path.expandvars(cfg.folders[target])).expanduser(), island)

    if cmd.kind not in ("folder", "file"):
        if target in cfg.apps:
            commands.launch(cfg.apps[target])
            return _done(island, f"Opened {target.title()}")
        if target in cfg.websites:
            commands.open_url(cfg.websites[target])
            return _done(island, f"Opened {target.title()}")

    path = commands.known_folder(target)
    if path is None:
        island.set("searching", f"Searching for {target}")
        print(f"  searching for '{target}'...")
        path = commands.find_path(target, dirs_only=cmd.kind == "folder")

    if path:
        _open_found(path, island)
    else:
        _fail(island, f"Couldn't find {target}")


def _open_found(path, island):
    if not path.exists():
        return _fail(island, f"{path.name} doesn't exist")
    if commands.open_path(path):
        _done(island, f"Opened {path.name}")
    else:
        _done(island, f"Showing {path.name}")


def _close(cmd, island, cfg):
    name = commands.process_name(cmd.target, cfg.apps)
    if not name or name.lower() in commands.PROTECTED:
        return _fail(island, f"Won't close {cmd.target}")
    if commands.close_app(name):
        _done(island, f"Closed {cmd.target.title()}")
    else:
        _fail(island, f"{cmd.target.title()} isn't running")


def _web(cmd, island, cfg):
    url = cfg.search[cmd.target].format(urllib.parse.quote_plus(cmd.query))
    commands.open_url(url)
    _done(island, f"{cmd.target.title()}: {cmd.query}")


def _volume(cmd, island, cfg):
    commands.volume(cmd.target)
    _done(island, {"up": "Volume up", "down": "Volume down", "mute": "Mute toggled"}[cmd.target])


def _lock(cmd, island, cfg):
    _done(island, "Locking")
    time.sleep(0.6)
    commands.lock()


def _screenshot(cmd, island, cfg):
    island.set("idle")
    time.sleep(0.5)
    path = commands.screenshot()
    _done(island, f"Saved {path.name}")


ACTIONS = {
    "open": _open,
    "close": _close,
    "web": _web,
    "volume": _volume,
    "lock": _lock,
    "screenshot": _screenshot,
}


def listen_loop(island, cfg, paused):
    island.set("thinking", "Loading models")
    print("Loading speech models (the first run downloads about 200 MB)...")
    try:
        from .listener import Listener
        listener = Listener(cfg.wake, cfg.model, cfg.language, paused)
        from .semantic import get_matcher
        get_matcher()
    except Exception as e:
        print(f"Couldn't start the listener: {e}")
        island.set("error", "Listener failed", hold=4)
        time.sleep(4)
        island.quit()
        return

    with listener:
        island.set("thinking", "Calibrating mic")
        print("Calibrating microphone - stay quiet for a second...")
        listener.calibrate()
        island.set("paused" if paused.is_set() else "idle")
        print(f'Ready. Say "{cfg.wake}", then a command like "find me downloads folder".')

        while True:
            listener.wait_for_wake()
            island.set("listening", "Listening")
            audio = listener.record_command(on_level=island.level)
            if audio is None:
                island.set("error", "Didn't hear a command", hold=2)
                continue
            island.set("thinking", "Recognizing")
            text = listener.transcribe(audio)
            if not text:
                island.set("error", "Didn't catch that", hold=2)
                continue
            print(f"> {text}")
            island.set("heard", f'"{text}"')
            time.sleep(0.7)
            if not handle(text, island, cfg):
                island.quit()
                return


def _log_to_file_if_no_console():
    if sys.stdout is not None:
        return
    log = config.config_path().parent / "stwcli.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    mode = "w" if log.exists() and log.stat().st_size > 1_000_000 else "a"
    sys.stdout = sys.stderr = open(log, mode, encoding="utf-8", buffering=1)


_instance_lock = None


def _already_running():
    global _instance_lock
    if sys.platform != "win32":
        return False
    import ctypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    _instance_lock = kernel32.CreateMutexW(None, False, "Local\\stwcli")
    return ctypes.get_last_error() == 183


def _warn_if_admin():
    if sys.platform != "win32":
        return
    import ctypes
    try:
        if ctypes.windll.shell32.IsUserAnAdmin():
            print("Warning: stwcli is running as Administrator. Anything it opens will also run as "
                  "Administrator. Run it from a normal terminal instead.")
    except OSError:
        pass


def _open_config():
    path = config.ensure_exists()
    if os.name == "nt":
        subprocess.Popen(["notepad", str(path)])
    else:
        commands.open_path(path)
    return path


def _start_in_background():
    flags = 0x00000008 | 0x00000200 if sys.platform == "win32" else 0
    subprocess.Popen([str(autostart.pythonw()), "-m", "stwcli"], creationflags=flags,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     close_fds=True)
    print("stwcli is running in the background. Use the tray icon to pause or quit.")


def main():
    _log_to_file_if_no_console()

    ap = argparse.ArgumentParser(prog="stwcli", description="Say The Word CLI - voice control for your PC")
    ap.add_argument("--no-island", action="store_true", help="don't show the top-of-screen indicator")
    ap.add_argument("--no-tray", action="store_true", help="don't show the tray icon")
    ap.add_argument("--wake", help='wake phrase, e.g. "hey jarvis"')
    ap.add_argument("--model", help="whisper model: tiny.en, base.en, small.en, medium.en")
    ap.add_argument("--lang", help="command language, e.g. en, ms")
    sub = ap.add_subparsers(dest="cmd")
    run_p = sub.add_parser("run", help='run one command from text, e.g. stwcli run "open downloads"')
    run_p.add_argument("text", nargs="+")
    sub.add_parser("config", help="open the config file")
    sub.add_parser("start", help="run in the background with no terminal window")
    auto_p = sub.add_parser("autostart", help="start stwcli when you log in to Windows")
    auto_p.add_argument("state", choices=["on", "off", "status"])
    args = ap.parse_args()

    if args.cmd == "config":
        print(_open_config())
        return
    if args.cmd == "start":
        _start_in_background()
        return
    if args.cmd == "autostart":
        if not autostart.supported():
            print("Autostart only works on Windows for now.")
        elif args.state == "on":
            autostart.enable()
            print(f"stwcli will start when you log in.\n  {autostart.command()}")
        elif args.state == "off":
            autostart.disable()
            print("Autostart turned off.")
        else:
            print("on" if autostart.is_enabled() else "off")
        return

    if args.cmd != "run" and _already_running():
        print("stwcli is already running (check the tray).")
        return

    _warn_if_admin()
    cfg = config.load()
    cfg.wake = (args.wake or cfg.wake).lower()
    cfg.model = args.model or cfg.model
    cfg.language = args.lang or cfg.language

    if args.no_island:
        from .island import NullIsland
        island = NullIsland()
    else:
        from .island import Island
        island = Island()

    signal.signal(signal.SIGINT, lambda *_: island.quit())

    tray = None
    paused = threading.Event()
    if args.cmd == "run":
        def once():
            time.sleep(0.4)
            handle(" ".join(args.text), island, cfg)
            time.sleep(3)
            island.quit()
        worker = threading.Thread(target=once, daemon=True)
    else:
        worker = threading.Thread(target=listen_loop, args=(island, cfg, paused), daemon=True)
        if not args.no_tray:
            from .tray import Tray
            tray = Tray(
                paused,
                on_pause_change=lambda is_paused: island.set("paused" if is_paused else "idle"),
                on_config=_open_config,
                on_quit=island.quit,
            )
            tray.start()

    worker.start()
    island.run()
    if tray:
        tray.stop()


if __name__ == "__main__":
    main()
