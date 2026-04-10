# HDR Enabler

A lightweight Windows tray app that automatically enables Windows HDR when a watched game launches and restores it when the game exits. Supports multiple games via a built-in settings UI.

---

## Why this exists

Windows HDR can cause washed-out colors in your desktop and other apps, so most people leave it off by default. Manually toggling it before every gaming session is tedious. HDR Enabler watches for your games in the background and handles it automatically — before the game even finishes launching.

---

## Features

- Enables Windows HDR the moment a watched game process appears
- Restores HDR to OFF when the game exits (optional, configurable)
- If HDR is already ON when a game launches, it does nothing and leaves it alone
- Supports any number of games — add them by name or browse for the `.exe`
- Runs silently in the system tray with a single tray icon
- Settings window opens on launch and when you click the desktop/taskbar shortcut
- Single-instance aware — clicking the shortcut while already running brings the window to front instead of opening a second copy
- All settings are saved to `config.json` and survive restarts

---

## Requirements

- Windows 10 (version 1803 or later) or Windows 11
- A display that supports HDR (HDR must be available in Windows display settings)
- Python 3.8 or later — [download here](https://www.python.org/downloads/)
  - During install, check **"Add Python to PATH"**

---

## Installation

**1. Clone or download this repository**

```bash
git clone https://github.com/seufferts5/hdr-enabler.git
```

Or click **Code → Download ZIP** on GitHub and extract it.

**2. Install dependencies**

Double-click `install.bat`. This installs:
- `psutil` — process detection
- `pystray` — system tray icon
- `Pillow` — icon rendering
- `customtkinter` — modern UI

**3. Create a desktop shortcut (optional but recommended)**

Double-click `create_shortcut.bat`. This places an **HDR Enabler** shortcut with the app icon on your Desktop. You can then right-click it and **Pin to taskbar**.

---

## Usage

**Start the app:** double-click `start.bat` or your Desktop/taskbar shortcut.

The settings window will open automatically. The app also places an amber icon in your system tray (bottom-right corner near the clock — you may need to click the `^` arrow to find it).

**From the settings window you can:**
- Add games by typing the `.exe` name (e.g. `Cyberpunk2077.exe`)
- Browse for a `.exe` file directly
- Remove games from the watch list
- Toggle whether HDR is restored to OFF when the game exits
- Click **Save** to apply changes immediately — no restart needed

**From the tray icon you can:**
- Right-click → **Open Settings** to reopen the settings window
- Right-click → **Quit** to stop the app

---

## Adding games

HDR Enabler matches by **process name only** — not the full path. You just need the `.exe` filename.

| Game | Executable |
|---|---|
| Battlefield 1 | `bf1.exe` |
| Cyberpunk 2077 | `Cyberpunk2077.exe` |
| Call of Duty | `cod.exe` |
| Forza Horizon 5 | `ForzaHorizon5.exe` |
| Halo Infinite | `HaloInfinite.exe` |

To find the correct `.exe` name for any game:
1. Launch the game
2. Open Task Manager (`Ctrl+Shift+Esc`) → **Details** tab
3. Look for the game process and note the exact name

---

## Nuances & edge cases

**HDR already on when the game launches**
HDR Enabler checks the current HDR state the moment the game process appears. If HDR is already enabled, it does nothing — it will not disable HDR when the game exits in this case.

**Multiple monitors**
HDR Enabler enables HDR on every display that supports it. If you have one HDR-capable monitor and one that does not support HDR, only the capable one will be affected.

**Restore on exit**
If the "Restore HDR to OFF when game exits" option is enabled (default), HDR will only be turned off if HDR Enabler was the one that turned it on. It will never turn off HDR that was already on before the game launched.

**Multiple games running simultaneously**
If two watched games are running at the same time, HDR Enabler tracks the session as a single active session. HDR will not be restored until all watched games have exited.

**Game launches faster than the poller**
HDR Enabler polls for processes every 0.5 seconds. Steam games typically show a "preparing to launch" dialog before the executable actually starts, giving HDR Enabler plenty of time to act before the game renders its first frame.

**Display does not support HDR**
If your display is not HDR-capable, or HDR is disabled at the driver/monitor level, the Windows API call will silently fail. A warning is written to `hdr_enabler.log` in this case.

**Running at Windows startup**
To have HDR Enabler start automatically with Windows:
1. Press `Win+R`, type `shell:startup`, press Enter
2. Copy your `HDR Enabler` Desktop shortcut into that folder

---

## Files

| File | Purpose |
|---|---|
| `hdr_enabler.py` | Main application |
| `config.json` | Saved settings (auto-generated) |
| `icon.ico` | App icon (auto-generated) |
| `hdr_enabler.log` | Runtime log for troubleshooting |
| `requirements.txt` | Python dependencies |
| `install.bat` | Installs dependencies |
| `start.bat` | Launches the app (no console window) |
| `start_debug.bat` | Launches with a console window for troubleshooting |
| `create_shortcut.bat` | Creates a Desktop shortcut with the app icon |

---

## Troubleshooting

**Nothing happens when I double-click `start.bat`**
Run `start_debug.bat` instead — it keeps the console open so you can see the error.

**"Python is not installed or not in PATH"**
Reinstall Python from [python.org](https://www.python.org/downloads/) and make sure to check **"Add Python to PATH"** during installation.

**"No module named psutil" or similar**
Run `install.bat` to install all dependencies.

**HDR is not enabling when my game launches**
- Check `hdr_enabler.log` for error messages
- Confirm the `.exe` name in settings matches exactly what appears in Task Manager
- Confirm your display supports HDR in Windows Settings → System → Display → HDR

**The tray icon is not visible**
Look for the `^` arrow in the bottom-right taskbar — Windows may have hidden it. You can drag the icon out of the overflow tray to always show it.

---

## License

MIT
