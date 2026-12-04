# stwcli — Say The Word CLI

Voice control for your PC. Say **"find me downloads folder"** and it opens Downloads.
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
stwcli run "find me downloads folder"   # test without a mic
stwcli --no-island                   # listen without the overlay
stwcli --lang ms-MY                  # recognise Malay instead of English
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

Commands have to start with a word like *open, find, show, go to, launch, search for*,
so ordinary chatting near the mic is ignored.

## How it works

- `stwcli/listener.py` records from your mic and turns speech into text (Google's free speech API, so you need internet).
- `stwcli/commands.py` works out what you meant and opens the folder or app.
- `stwcli/island.py` draws the black pill at the top of the screen (Tkinter).
- `stwcli/cli.py` connects them: the listener runs on a background thread, the island on the main thread.

To add your own app, add a line to `APPS` in `commands.py`, e.g. `"spotify": "spotify"`.
