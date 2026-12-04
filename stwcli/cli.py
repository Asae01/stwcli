import argparse
import signal
import threading
import time

from . import commands


def handle(text, island):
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


def listen_loop(island, args):
    island.set("thinking", "Loading models")
    print("Loading speech models (the first run downloads about 200 MB)...")
    try:
        from .listener import Listener
        listener = Listener(args.wake, args.model, args.lang)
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
        print(f'Ready. Say "{args.wake}", then a command like "find me downloads folder".')

        while True:
            listener.wait_for_wake()
            island.set("listening", "Listening")
            audio = listener.record_command()
            if audio is None:
                island.set("error", "Didn't hear a command", hold=2)
                continue
            island.set("thinking", "Recognizing")
            text = listener.transcribe(audio)
            if not text:
                island.set("error", "Didn't catch that", hold=2)
                continue
            print(f"> {text}")
            if not handle(text, island):
                island.quit()
                return


def main():
    ap = argparse.ArgumentParser(prog="stwcli", description="Say The Word CLI - voice control for your PC")
    ap.add_argument("--no-island", action="store_true", help="don't show the top-of-screen indicator")
    ap.add_argument("--wake", default="hey computer", help='wake phrase (default: "hey computer")')
    ap.add_argument("--model", default="base.en",
                    help="whisper model: tiny.en, base.en, small.en, medium.en (bigger = more accurate, slower)")
    ap.add_argument("--lang", default="en", help="command language, e.g. en, ms")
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

    signal.signal(signal.SIGINT, lambda *_: island.quit())

    if args.cmd == "run":
        def once():
            time.sleep(0.4)
            handle(" ".join(args.text), island)
            time.sleep(3)
            island.quit()
        worker = threading.Thread(target=once, daemon=True)
    else:
        worker = threading.Thread(target=listen_loop, args=(island, args), daemon=True)

    worker.start()
    island.run()


if __name__ == "__main__":
    main()
