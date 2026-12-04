"""stwcli - Say The Word CLI.

    stwcli                       listen forever, show the island
    stwcli run "find me downloads folder"   run one command (no mic needed)
    stwcli --no-island           listen without the overlay
"""
import argparse
import signal
import threading
import time

from . import commands


def handle(text, island):
    """Run one spoken sentence. Returns False if the user asked to quit."""
    cmd = commands.parse(text)
    if cmd is None:
        print(f'  (not a command: "{text}")')
        island.set("error", f'"{text}"?', hold=2)
        return True
    if cmd.action == "quit":
        island.set("success", "Bye!", hold=1)
        time.sleep(1)
        return False

    target = cmd.target

    # apps: "open notepad", "launch chrome"
    if cmd.kind != "folder" and target in commands.APPS:
        island.set("thinking", f"Opening {target}")
        try:
            commands.open_app(target)
            print(f"  -> opened app {target}")
            island.set("success", f"Opened {target.title()}", hold=2.5)
        except OSError as e:
            print(f"  !! couldn't open {target}: {e}")
            island.set("error", f"Couldn't open {target}", hold=3)
        return True

    # folders: known ones first (instant), then search
    path = commands.known_folder(target)
    if path is None:
        island.set("searching", f"Searching for {target}")
        print(f"  searching for '{target}'...")
        path = commands.find_folder(target)

    if path:
        commands.open_path(path)
        print(f"  -> opened {path}")
        island.set("success", f"Opened {path.name}", hold=2.5)
    else:
        print(f"  !! couldn't find '{target}'")
        island.set("error", f"Couldn't find {target}", hold=3)
    return True


def listen_loop(island, language):
    try:
        from .listener import Listener, RequestError
        listener = Listener(language)
        island.set("thinking", "Calibrating mic")
        print("Calibrating microphone - stay quiet for a second...")
        listener.calibrate()
    except Exception as e:
        print(f"Microphone problem: {e}\nIs PyAudio installed and a mic plugged in?")
        island.set("error", "Mic not available", hold=4)
        time.sleep(4)
        island.quit()
        return

    island.set("idle")
    print('Listening. Try: "find me downloads folder". Say "exit" or right-click the island to quit.')
    while True:
        try:
            text = listener.listen_once(on_heard=lambda: island.set("thinking", "Recognizing"))
        except RequestError:
            print("  !! speech service unreachable (check internet)")
            island.set("error", "No internet for speech", hold=3)
            time.sleep(3)
            continue
        if not text:
            island.set("idle")
            continue
        print(f"> {text}")
        if not handle(text, island):
            island.quit()
            return


def main():
    ap = argparse.ArgumentParser(prog="stwcli", description="Say The Word CLI - voice control for your PC")
    ap.add_argument("--no-island", action="store_true", help="don't show the top-of-screen indicator")
    ap.add_argument("--lang", default="en-US", help="speech language, e.g. en-US, ms-MY")
    sub = ap.add_subparsers(dest="cmd")
    run_p = sub.add_parser("run", help='run one command from text, e.g. stwcli run "open downloads"')
    run_p.add_argument("text", nargs="+")
    args = ap.parse_args()

    if args.no_island:
        from .island import NullIsland
        island = NullIsland()
    else:
        from .island import Island
        island = Island()

    signal.signal(signal.SIGINT, lambda *_: island.quit())   # Ctrl+C

    if args.cmd == "run":
        def once():
            time.sleep(0.4)
            handle(" ".join(args.text), island)
            time.sleep(3)
            island.quit()
        worker = threading.Thread(target=once, daemon=True)
    else:
        worker = threading.Thread(target=listen_loop, args=(island, args.lang), daemon=True)

    worker.start()
    island.run()    # Tk must own the main thread


if __name__ == "__main__":
    main()
