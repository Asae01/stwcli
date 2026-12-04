# Security

stwcli turns speech into actions on your PC, so it's worth knowing what it can and can't do.

## What stays private

- Speech is processed on your PC. Audio is never saved or uploaded.
- The only network traffic is the one-time model download (Hugging Face, alphacephei.com)
  and the web pages you ask it to open.
- In background mode, what it heard is written to `%APPDATA%\stwcli\stwcli.log`.
  The log stays on your PC and is cleared once it passes 1 MB.

## What a voice command can do

Anyone who can be heard by your mic can give commands. That includes audio playing from
your own speakers, like a video that says "hey computer, close chrome". So voice can only
trigger a fixed set of actions:

| Action | Limit |
|---|---|
| Open folders and files | Programs and scripts (`.exe`, `.bat`, `.ps1`, `.lnk`, `.msi`, macro documents, and similar) are never run. stwcli shows them in File Explorer instead. |
| Open apps and websites | Only the ones listed in the built-in list or your config. What you say is never run as a command. |
| Web search | What you say is URL-encoded and only placed inside the search URL. |
| Close apps | Asks the app to close normally, so unsaved work still prompts. System processes (Explorer, svchost, lsass, and others) and stwcli itself are blocked. |
| Volume, lock, screenshot | Screenshots are saved locally to `Pictures\Screenshots`. |

stwcli has no way to run arbitrary commands, type text, move files, delete anything,
or send data anywhere.

## Recommendations

- **Don't run it as Administrator.** Anything it opens inherits the same rights. stwcli prints a warning if it is elevated.
- **Turn off actions you don't need** in `stwcli config`:
  ```toml
  disabled_actions = ["close", "lock"]
  ```
- **Pause it from the tray** when you're in a call or playing videos out loud.
- **Pick a less common wake phrase** (`wake = "hey jarvis"`) so it triggers less by accident.
- **Treat the config file like code.** Apps in `[apps]` are launched exactly as written. It lives in
  your own `%APPDATA%` folder, so only your account can change it.

## Reporting a problem

Open an issue, or for anything sensitive, contact the maintainer privately through GitHub.
