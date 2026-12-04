# stwcli — Say The Word CLI

Voice control for your PC. Say **"hey computer, find me downloads folder"** and it opens Downloads.
Everything runs offline: nothing you say leaves your PC.
A Dynamic Island-style pill at the top of the screen shows what it's doing:
`Recognizing...` → `Searching for ...` → `Opened Downloads`.

## Install (Windows)

1. Install Python 3.10 or newer from python.org. Tick **"Add python.exe to PATH"** during setup.
2. In the project folder:

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -e .
```

## Use

```powershell
stwcli                               # start listening (island appears at the top)
stwcli --wake "hey jarvis"           # use your own wake phrase
stwcli --model small.en              # more accurate, a bit slower
stwcli run "find me downloads folder"   # test without a mic
stwcli --no-island                   # listen without the overlay
stwcli --lang ms                     # give commands in Malay
```

Quit by saying **"exit"**, right-clicking the island, or pressing **Ctrl+C**.

## Things you can say

| Say | What happens |
|---|---|
| find me downloads folder | opens Downloads |
| open my documents / desktop / pictures / music / videos | opens that folder |
| show me the First Project folder | searches your home folder, then opens it |
| open notepad / calculator / chrome / settings / task manager | launches the app |
| exit | quits stwcli |

Say the wake phrase first (default **"hey computer"**). The island turns green and shows
`Listening...`, then say your command. You can also say it all in one go.

The first run downloads the speech models (about 200 MB) into your user cache folder.

## How it works

- `stwcli/listener.py` listens for the wake phrase with [Vosk](https://alphacephei.com/vosk/), then transcribes the command with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Both run locally.
- `stwcli/commands.py` works out what you meant and opens the folder or app.
- `stwcli/island.py` draws the black pill at the top of the screen (Tkinter).
- `stwcli/cli.py` connects them: the listener runs on a background thread, the island on the main thread.

To add your own app, add a line to `APPS` in `commands.py`, e.g. `"spotify": "spotify"`.
