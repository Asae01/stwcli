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
stwcli start                         # run in the background, no terminal window
stwcli autostart on                  # start automatically when you log in
stwcli --lang ms                     # give commands in Malay
```

Quit by saying **"exit"**, right-clicking the island, pressing **Ctrl+C**, or from the tray icon.

### Tray icon

While it runs, stwcli has a tray icon (bottom-right, near the clock). From it you can:
pause/resume listening, turn on *Start with Windows*, open the config, or quit.
The island shows a grey dot while paused.

## Things you can say

Start with the wake phrase (default **"hey computer"**), then:

| Say | What happens |
|---|---|
| find me downloads folder | opens Downloads |
| open my documents / desktop / pictures / music / videos | opens that folder |
| show me the First Project folder | searches your home folder, then opens it |
| open my resume | finds a file called resume and opens it |
| open notepad / calculator / chrome / settings | launches the app |
| open youtube / github / gmail | opens the website |
| search youtube for lofi music | YouTube search |
| google how to cook rice | Google search |
| close chrome | closes the app |
| volume up / volume down / mute | changes the volume |
| take a screenshot | saves to Pictures\Screenshots |
| lock the pc | locks Windows |
| exit | quits stwcli |

You don't have to use these exact words. If a sentence doesn't match the rules above, stwcli compares
its *meaning* to example commands with a small offline model, so these work too:

- "I want to see my downloads"
- "I'm done with Spotify"
- "play some lofi music on YouTube"
- "I can't hear anything" (volume up)

The first run downloads the speech models (about 225 MB) into your user cache folder.

## Config

Run `stwcli config` to open your config file (`%APPDATA%\stwcli\config.toml`).
Add your own folders, apps, websites and search sites there:

```toml
wake = "hey computer"
model = "base.en"

[folders]
"my project" = 'C:\Users\you\Documents\stwcli'

[apps]
spotify = "spotify"

[websites]
"my school" = "https://example.edu"

[search]
reddit = "https://www.reddit.com/search/?q={}"
```

## How it works

- `stwcli/listener.py` listens for the wake phrase with [Vosk](https://alphacephei.com/vosk/), then transcribes the command with [faster-whisper](https://github.com/SYSTRAN/faster-whisper). Both run locally.
- `stwcli/commands.py` works out what you meant and opens the folder or app.
- `stwcli/island.py` draws the pill with Pillow and shows it as a per-pixel transparent window, so the edges are smooth.
- `stwcli/config.py` loads your config file.
- `stwcli/semantic.py` understands commands by meaning, using a small offline model (all-MiniLM-L6-v2, about 23 MB).
- `stwcli/tray.py` and `stwcli/autostart.py` handle the tray icon and starting with Windows.

## Security

See [SECURITY.md](SECURITY.md). In short: everything runs offline, and voice can never run programs or arbitrary commands.
- `stwcli/cli.py` connects them: the listener runs on a background thread, the island on the main thread.

To add your own app, add a line to `APPS` in `commands.py`, e.g. `"spotify": "spotify"`.
