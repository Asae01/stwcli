import argparse
import os
import signal
import threading
import time
import urllib.parse
from pathlib import Path

from . import commands, config


def handle(text, island, cfg):
    cmd = commands.parse(text, cfg.search)
    if cmd is None:
        print(f'  (not a command: "{text}")')
        island.set("error", f'"{text}"?', hold=2)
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
        path = Path(os.path.expandvars(cfg.folders[target])).expanduser()
        commands.open_path(path)
        return _done(island, f"Opened {path.name}")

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
        commands.open_path(path)
        _done(island, f"Opened {path.name}")
    else:
        _fail(island, f"Couldn't find {target}")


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


def listen_loop(island, cfg):
    island.set("thinking", "Loading models")
    print("Loading speech models (the first run downloads about 200 MB)...")
    try:
        from .listener import Listener
        listener = Listener(cfg.wake, cfg.model, cfg.language)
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
        island.set("idle")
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


def main():
    ap = argparse.ArgumentParser(prog="stwcli", description="Say The Word CLI - voice control for your PC")
    ap.add_argument("--no-island", action="store_true", help="don't show the top-of-screen indicator")
    ap.add_argument("--wake", help='wake phrase, e.g. "hey jarvis"')
    ap.add_argument("--model", help="whisper model: tiny.en, base.en, small.en, medium.en")
    ap.add_argument("--lang", help="command language, e.g. en, ms")
    sub = ap.add_subparsers(dest="cmd")
    run_p = sub.add_parser("run", help='run one command from text, e.g. stwcli run "open downloads"')
    run_p.add_argument("text", nargs="+")
    sub.add_parser("config", help="open the config file")
    args = ap.parse_args()

    if args.cmd == "config":
        path = config.ensure_exists()
        print(path)
        if os.name == "nt":
            commands.launch(f'notepad "{path}"')
        else:
            commands.open_path(path)
        return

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

    if args.cmd == "run":
        def once():
            time.sleep(0.4)
            handle(" ".join(args.text), island, cfg)
            time.sleep(3)
            island.quit()
        worker = threading.Thread(target=once, daemon=True)
    else:
        worker = threading.Thread(target=listen_loop, args=(island, cfg), daemon=True)

    worker.start()
    island.run()


if __name__ == "__main__":
    main()
