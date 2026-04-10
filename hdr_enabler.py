#!/usr/bin/env python3
"""
HDR Enabler
-----------
Watches a configurable list of game executables and automatically enables
Windows HDR before any of them fully start.

Rules:
  - If HDR is already on when a game launches, do nothing.
  - When a game exits, HDR is restored to OFF only if *this program* turned it on.
  - Clicking the desktop/taskbar shortcut always opens the settings window,
    even if the app is already running in the tray.
"""

import ctypes
import ctypes.wintypes as wintypes
import json
import logging
import socket
import sys
import time
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from pathlib import Path

# ── Dependency checks ─────────────────────────────────────────────────────────

try:
    import psutil
except ImportError:
    import subprocess
    subprocess.run([sys.executable, "-m", "pip", "install", "psutil"], check=False)
    import psutil

try:
    import customtkinter as ctk
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")
    CTK_AVAILABLE = True
except ImportError:
    CTK_AVAILABLE = False

try:
    import pystray
    from PIL import Image, ImageDraw
    TRAY_AVAILABLE = True
except ImportError:
    TRAY_AVAILABLE = False

# ── Paths & constants ─────────────────────────────────────────────────────────

BASE_DIR       = Path(__file__).parent
CONFIG_PATH    = BASE_DIR / "config.json"
LOG_PATH       = BASE_DIR / "hdr_enabler.log"
INSTANCE_PORT  = 47291          # localhost port used for single-instance IPC
POLL_INTERVAL  = 0.5            # seconds between process scans

ACCENT      = "#FF8C00"         # orange
ACCENT_DARK = "#CC6F00"
BG_DEEP     = "#141414"
BG_CARD     = "#1E1E1E"
BG_ROW      = "#252525"
BG_ROW_SEL  = "#3A2800"
FG_MAIN     = "#F0F0F0"
FG_SUB      = "#888888"
FG_CODE     = "#E8C97A"

# ── Config ────────────────────────────────────────────────────────────────────

DEFAULT_CONFIG = {
    "games": ["bf1.exe"],
    "restore_hdr_on_exit": True,
}


def load_config() -> dict:
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            for k, v in DEFAULT_CONFIG.items():
                data.setdefault(k, v)
            return data
        except Exception as e:
            logging.warning(f"Could not read config ({e}), using defaults.")
    return dict(DEFAULT_CONFIG)


def save_config(cfg: dict):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    except Exception as e:
        logging.error(f"Could not save config: {e}")

# ── Windows API constants ─────────────────────────────────────────────────────

ERROR_SUCCESS = 0
QDC_ONLY_ACTIVE_PATHS = 0x00000002
DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO  = 9
DISPLAYCONFIG_DEVICE_INFO_SET_ADVANCED_COLOR_STATE = 10

user32 = ctypes.windll.user32
user32.DisplayConfigGetDeviceInfo.restype = ctypes.c_long
user32.DisplayConfigSetDeviceInfo.restype = ctypes.c_long

# ── Windows API structures ────────────────────────────────────────────────────

class LUID(ctypes.Structure):
    _fields_ = [("LowPart", wintypes.DWORD), ("HighPart", wintypes.LONG)]

class DISPLAYCONFIG_RATIONAL(ctypes.Structure):
    _fields_ = [("Numerator", ctypes.c_uint32), ("Denominator", ctypes.c_uint32)]

class DISPLAYCONFIG_PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID), ("id", ctypes.c_uint32),
        ("modeInfoIdx", ctypes.c_uint32), ("statusFlags", ctypes.c_uint32),
    ]

class DISPLAYCONFIG_PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID), ("id", ctypes.c_uint32),
        ("modeInfoIdx", ctypes.c_uint32), ("outputTechnology", ctypes.c_uint32),
        ("rotation", ctypes.c_uint32), ("scaling", ctypes.c_uint32),
        ("refreshRate", DISPLAYCONFIG_RATIONAL), ("scanLineOrdering", ctypes.c_uint32),
        ("targetAvailable", wintypes.BOOL), ("statusFlags", ctypes.c_uint32),
    ]

class DISPLAYCONFIG_PATH_INFO(ctypes.Structure):
    _fields_ = [
        ("sourceInfo", DISPLAYCONFIG_PATH_SOURCE_INFO),
        ("targetInfo", DISPLAYCONFIG_PATH_TARGET_INFO),
        ("flags", ctypes.c_uint32),
    ]

class DISPLAYCONFIG_MODE_INFO(ctypes.Structure):
    _fields_ = [
        ("infoType", ctypes.c_uint32), ("id", ctypes.c_uint32),
        ("adapterId", LUID), ("_data", ctypes.c_byte * 48),
    ]

class DISPLAYCONFIG_DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_uint32), ("size", ctypes.c_uint32),
        ("adapterId", LUID), ("id", ctypes.c_uint32),
    ]

class DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("value", ctypes.c_uint32),
        ("colorEncoding", ctypes.c_uint32),
        ("bitsPerColorChannel", ctypes.c_uint32),
    ]

class DISPLAYCONFIG_SET_ADVANCED_COLOR_STATE(ctypes.Structure):
    _fields_ = [
        ("header", DISPLAYCONFIG_DEVICE_INFO_HEADER),
        ("value", ctypes.c_uint32),
    ]

# ── HDR query / control ───────────────────────────────────────────────────────

def _get_active_paths():
    num_paths = ctypes.c_uint32(0)
    num_modes = ctypes.c_uint32(0)
    ret = user32.GetDisplayConfigBufferSizes(
        QDC_ONLY_ACTIVE_PATHS, ctypes.byref(num_paths), ctypes.byref(num_modes))
    if ret != ERROR_SUCCESS or num_paths.value == 0:
        return []
    paths = (DISPLAYCONFIG_PATH_INFO * num_paths.value)()
    modes  = (DISPLAYCONFIG_MODE_INFO  * num_modes.value)()
    ret = user32.QueryDisplayConfig(
        QDC_ONLY_ACTIVE_PATHS, ctypes.byref(num_paths), paths,
        ctypes.byref(num_modes), modes, None)
    if ret != ERROR_SUCCESS:
        logging.error(f"QueryDisplayConfig failed: {ret}")
        return []
    return list(paths[: num_paths.value])


def _query_color_info(path):
    info = DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO()
    info.header.type               = DISPLAYCONFIG_DEVICE_INFO_GET_ADVANCED_COLOR_INFO
    info.header.size               = ctypes.sizeof(DISPLAYCONFIG_GET_ADVANCED_COLOR_INFO)
    info.header.adapterId.LowPart  = path.targetInfo.adapterId.LowPart
    info.header.adapterId.HighPart = path.targetInfo.adapterId.HighPart
    info.header.id                 = path.targetInfo.id
    ret = user32.DisplayConfigGetDeviceInfo(ctypes.byref(info))
    if ret != ERROR_SUCCESS:
        return False, False
    return bool(info.value & 0x1), bool(info.value & 0x2)


def is_hdr_enabled() -> bool:
    for path in _get_active_paths():
        _, enabled = _query_color_info(path)
        if enabled:
            return True
    return False


def set_hdr(enable: bool) -> bool:
    any_ok = False
    for path in _get_active_paths():
        supported, _ = _query_color_info(path)
        if not supported:
            continue
        state = DISPLAYCONFIG_SET_ADVANCED_COLOR_STATE()
        state.header.type               = DISPLAYCONFIG_DEVICE_INFO_SET_ADVANCED_COLOR_STATE
        state.header.size               = ctypes.sizeof(DISPLAYCONFIG_SET_ADVANCED_COLOR_STATE)
        state.header.adapterId.LowPart  = path.targetInfo.adapterId.LowPart
        state.header.adapterId.HighPart = path.targetInfo.adapterId.HighPart
        state.header.id                 = path.targetInfo.id
        state.value                     = 1 if enable else 0
        ret = user32.DisplayConfigSetDeviceInfo(ctypes.byref(state))
        if ret == ERROR_SUCCESS:
            logging.info(f"  Display {path.targetInfo.id}: HDR {'ON' if enable else 'OFF'}")
            any_ok = True
        else:
            logging.warning(f"  SetDeviceInfo failed for display {path.targetInfo.id}: {ret}")
    return any_ok

# ── Process monitor ───────────────────────────────────────────────────────────

def _running_game_exes(watch_set: set) -> set:
    found = set()
    for proc in psutil.process_iter(["name"]):
        try:
            name = (proc.info["name"] or "").lower()
            if name in watch_set:
                found.add(name)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return found


def monitor_loop(stop_event: threading.Event, config_ref: list):
    logging.info("Monitor started.")
    game_active    = False
    hdr_we_enabled = False
    active_game    = ""

    while not stop_event.is_set():
        cfg       = config_ref[0]
        watch_set = {exe.lower() for exe in cfg.get("games", [])}

        if not watch_set:
            stop_event.wait(POLL_INTERVAL)
            continue

        running = _running_game_exes(watch_set)

        if running and not game_active:
            game_active = True
            active_game = next(iter(running))
            logging.info(f"Watched game detected: {active_game}")
            if is_hdr_enabled():
                logging.info("HDR already ON — doing nothing.")
                hdr_we_enabled = False
            else:
                logging.info("HDR is OFF — enabling...")
                if set_hdr(True):
                    logging.info("HDR enabled successfully.")
                    hdr_we_enabled = True
                else:
                    logging.warning("Could not enable HDR — display may not support it.")
                    hdr_we_enabled = False

        elif not running and game_active:
            game_active = False
            logging.info(f"Game exited: {active_game}")
            if hdr_we_enabled and cfg.get("restore_hdr_on_exit", True):
                logging.info("Restoring HDR to OFF.")
                set_hdr(False)
            hdr_we_enabled = False
            active_game    = ""

        stop_event.wait(POLL_INTERVAL)

    logging.info("Monitor stopped.")

# ── Single-instance IPC ───────────────────────────────────────────────────────

def acquire_instance_lock():
    """Bind a local server socket. Returns the socket if we are the first instance."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("127.0.0.1", INSTANCE_PORT))
        srv.listen(1)
        return srv
    except OSError:
        return None


def signal_existing_instance():
    """Ask the already-running instance to show its window, then exit."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(1)
        s.connect(("127.0.0.1", INSTANCE_PORT))
        s.send(b"show")
        s.close()
    except Exception:
        pass


def instance_listener(srv_sock: socket.socket, show_cb, stop_event: threading.Event):
    """Background thread: wait for 'show' messages from new instances."""
    srv_sock.settimeout(1.0)
    while not stop_event.is_set():
        try:
            conn, _ = srv_sock.accept()
            data = conn.recv(16)
            conn.close()
            if data == b"show":
                show_cb()
        except socket.timeout:
            continue
        except Exception:
            break

# ── Settings window ───────────────────────────────────────────────────────────

class SettingsWindow:
    """
    Modern dark settings window built with customtkinter.
    Falls back to plain tkinter if customtkinter is unavailable.
    """

    def __init__(self, config_ref: list):
        self.config_ref = config_ref
        self._lock      = threading.Lock()
        self._win_ref   = None   # holds the open CTk/Tk root while open

    # ── Public API ────────────────────────────────────────────────────────────

    def show(self):
        """Open the window (or bring it to front if already open)."""
        with self._lock:
            if self._win_ref is not None:
                try:
                    self._win_ref.lift()
                    self._win_ref.focus_force()
                    return
                except Exception:
                    self._win_ref = None
        # Must run on main thread — schedule via after() if called from a thread
        threading.Thread(target=self._open, daemon=True).start()

    # ── Build UI ──────────────────────────────────────────────────────────────

    def _open(self):
        if CTK_AVAILABLE:
            self._open_ctk()
        else:
            self._open_tk()

    # ── customtkinter version ─────────────────────────────────────────────────

    def _open_ctk(self):
        root = ctk.CTk()
        root.title("HDR Enabler")
        root.geometry("440x560")
        root.resizable(False, False)
        root.configure(fg_color=BG_DEEP)

        with self._lock:
            self._win_ref = root

        # ── Header ────────────────────────────────────────────────────────────
        hdr = ctk.CTkFrame(root, fg_color=BG_CARD, corner_radius=0, height=80)
        hdr.pack(fill="x")
        hdr.pack_propagate(False)

        ctk.CTkLabel(
            hdr, text="HDR Enabler",
            font=ctk.CTkFont(family="Segoe UI", size=22, weight="bold"),
            text_color=ACCENT,
        ).place(relx=0.5, rely=0.38, anchor="center")

        ctk.CTkLabel(
            hdr, text="Auto-enables Windows HDR when watched games launch",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=FG_SUB,
        ).place(relx=0.5, rely=0.72, anchor="center")

        # ── Section: game list ────────────────────────────────────────────────
        ctk.CTkLabel(
            root, text="WATCHED GAMES",
            font=ctk.CTkFont(family="Segoe UI", size=10, weight="bold"),
            text_color=ACCENT,
        ).pack(anchor="w", padx=20, pady=(18, 4))

        # Styled tk.Listbox inside a CTkFrame border
        list_border = ctk.CTkFrame(root, fg_color="#2E2E2E", corner_radius=8)
        list_border.pack(fill="x", padx=20)

        sb = tk.Scrollbar(list_border, orient="vertical", bg="#2E2E2E",
                          troughcolor="#2E2E2E", highlightthickness=0)
        self._listbox = tk.Listbox(
            list_border,
            height=9,
            font=("Consolas", 11),
            bg="#252525", fg=FG_CODE,
            selectbackground=ACCENT_DARK, selectforeground="white",
            activestyle="none",
            borderwidth=0, highlightthickness=0,
            yscrollcommand=sb.set,
        )
        sb.config(command=self._listbox.yview)
        sb.pack(side="right", fill="y", pady=4, padx=(0, 4))
        self._listbox.pack(fill="x", expand=True, padx=4, pady=4)

        for exe in self.config_ref[0].get("games", []):
            self._listbox.insert("end", exe)

        # ── Buttons ───────────────────────────────────────────────────────────
        btn_row = ctk.CTkFrame(root, fg_color="transparent")
        btn_row.pack(fill="x", padx=20, pady=(8, 0))

        ctk.CTkButton(
            btn_row, text="+ Add by Name", width=130, height=32,
            fg_color=ACCENT, hover_color=ACCENT_DARK, text_color="black",
            font=ctk.CTkFont(size=12, weight="bold"),
            command=lambda: self._add_by_name(root),
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            btn_row, text="Browse .exe", width=120, height=32,
            fg_color="#2E2E2E", hover_color="#3A3A3A",
            command=self._browse_exe,
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            btn_row, text="Remove", width=90, height=32,
            fg_color="#5C1010", hover_color="#7A1515",
            command=self._remove_selected,
        ).pack(side="left")

        # ── Divider ───────────────────────────────────────────────────────────
        ctk.CTkFrame(root, height=1, fg_color="#333333").pack(fill="x", padx=20, pady=16)

        # ── Restore checkbox ──────────────────────────────────────────────────
        self._restore_var = ctk.BooleanVar(
            value=self.config_ref[0].get("restore_hdr_on_exit", True))

        ctk.CTkCheckBox(
            root,
            text="Restore HDR to OFF when game exits",
            variable=self._restore_var,
            font=ctk.CTkFont(size=12),
            checkmark_color="black",
            fg_color=ACCENT, hover_color=ACCENT_DARK,
        ).pack(anchor="w", padx=20)

        ctk.CTkLabel(
            root,
            text="Only applies if HDR was off before the game launched.",
            font=ctk.CTkFont(size=10),
            text_color=FG_SUB,
        ).pack(anchor="w", padx=42)

        # ── Save / Close ──────────────────────────────────────────────────────
        ctk.CTkFrame(root, height=1, fg_color="#333333").pack(fill="x", padx=20, pady=16)

        bottom = ctk.CTkFrame(root, fg_color="transparent")
        bottom.pack(fill="x", padx=20, pady=(0, 20))

        ctk.CTkButton(
            bottom, text="Save", width=110, height=36,
            fg_color=ACCENT, hover_color=ACCENT_DARK,
            text_color="black", font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda: self._save(root),
        ).pack(side="right", padx=(6, 0))

        ctk.CTkButton(
            bottom, text="Cancel", width=100, height=36,
            fg_color="#2E2E2E", hover_color="#3A3A3A",
            command=lambda: self._close(root),
        ).pack(side="right")

        root.protocol("WM_DELETE_WINDOW", lambda: self._close(root))
        root.mainloop()

        with self._lock:
            self._win_ref = None

    # ── Plain tkinter fallback ────────────────────────────────────────────────

    def _open_tk(self):
        root = tk.Tk()
        root.title("HDR Enabler")
        root.configure(bg=BG_DEEP)
        root.resizable(False, False)

        with self._lock:
            self._win_ref = root

        tk.Label(root, text="HDR Enabler", font=("Segoe UI", 16, "bold"),
                 bg=BG_DEEP, fg=ACCENT).pack(pady=(16, 2))
        tk.Label(root, text="Watched game executables:", font=("Segoe UI", 9),
                 bg=BG_DEEP, fg=FG_SUB).pack()

        self._listbox = tk.Listbox(root, width=40, height=9,
                                   font=("Consolas", 11),
                                   bg=BG_ROW, fg=FG_CODE,
                                   selectbackground=ACCENT_DARK,
                                   borderwidth=0, highlightthickness=1,
                                   highlightcolor=ACCENT)
        self._listbox.pack(padx=20, pady=8)
        for exe in self.config_ref[0].get("games", []):
            self._listbox.insert("end", exe)

        btn_row = tk.Frame(root, bg=BG_DEEP)
        btn_row.pack()
        tk.Button(btn_row, text="Add by Name", command=lambda: self._add_by_name(root),
                  bg=ACCENT, fg="black").pack(side="left", padx=4)
        tk.Button(btn_row, text="Browse .exe", command=self._browse_exe,
                  bg="#333", fg="white").pack(side="left", padx=4)
        tk.Button(btn_row, text="Remove", command=self._remove_selected,
                  bg="#5C1010", fg="white").pack(side="left", padx=4)

        self._restore_var = tk.BooleanVar(
            value=self.config_ref[0].get("restore_hdr_on_exit", True))
        tk.Checkbutton(root, text="Restore HDR to OFF when game exits",
                       variable=self._restore_var,
                       bg=BG_DEEP, fg=FG_MAIN, selectcolor=BG_CARD,
                       activebackground=BG_DEEP).pack(anchor="w", padx=20, pady=8)

        bot = tk.Frame(root, bg=BG_DEEP)
        bot.pack(pady=(0, 16))
        tk.Button(bot, text="Save", width=10, bg=ACCENT, fg="black",
                  command=lambda: self._save(root)).pack(side="right", padx=4)
        tk.Button(bot, text="Cancel", width=10, bg="#333", fg="white",
                  command=lambda: self._close(root)).pack(side="right")

        root.protocol("WM_DELETE_WINDOW", lambda: self._close(root))
        root.mainloop()

        with self._lock:
            self._win_ref = None

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _add_by_name(self, parent):
        dialog = ctk.CTkToplevel(parent) if CTK_AVAILABLE else tk.Toplevel(parent)
        dialog.title("Add Game")
        dialog.resizable(False, False)
        dialog.attributes("-topmost", True)
        if CTK_AVAILABLE:
            dialog.configure(fg_color=BG_DEEP)

        lbl_kw  = dict(text_color=FG_MAIN, font=ctk.CTkFont(size=12)) if CTK_AVAILABLE else {}
        entry_w = ctk.CTkEntry  if CTK_AVAILABLE else tk.Entry
        btn_w   = ctk.CTkButton if CTK_AVAILABLE else tk.Button
        lbl_w   = ctk.CTkLabel  if CTK_AVAILABLE else tk.Label

        lbl_w(dialog, text="Executable name  (e.g. Cyberpunk2077.exe)",
              **lbl_kw).pack(padx=16, pady=(14, 4))

        entry = entry_w(dialog, width=260)
        entry.pack(padx=16)
        entry.focus()

        def confirm(*_):
            name = (entry.get() if CTK_AVAILABLE else entry.get()).strip()
            if not name:
                return
            if not name.lower().endswith(".exe"):
                name += ".exe"
            self._insert(name)
            dialog.destroy()

        entry.bind("<Return>", confirm)
        btn_kw = dict(fg_color=ACCENT, hover_color=ACCENT_DARK,
                      text_color="black") if CTK_AVAILABLE else dict(bg=ACCENT, fg="black")
        btn_w(dialog, text="Add", width=100, command=confirm, **btn_kw).pack(pady=(8, 14))

    def _browse_exe(self):
        path = filedialog.askopenfilename(
            title="Select game executable",
            filetypes=[("Executable", "*.exe"), ("All files", "*.*")],
        )
        if path:
            self._insert(Path(path).name)

    def _insert(self, name: str):
        existing = [self._listbox.get(i).lower() for i in range(self._listbox.size())]
        if name.lower() not in existing:
            self._listbox.insert("end", name)
        else:
            messagebox.showinfo("Already in list", f"{name} is already being watched.")

    def _remove_selected(self):
        sel = self._listbox.curselection()
        if sel:
            self._listbox.delete(sel[0])

    def _save(self, root):
        games = [self._listbox.get(i) for i in range(self._listbox.size())]
        cfg   = dict(self.config_ref[0])
        cfg["games"]               = games
        cfg["restore_hdr_on_exit"] = bool(self._restore_var.get())
        self.config_ref[0]         = cfg
        save_config(cfg)
        logging.info(f"Config saved. Watching: {games}")
        self._close(root)

    def _close(self, root):
        root.destroy()

# ── Icon helpers ──────────────────────────────────────────────────────────────

def _draw_icon_frame(size: int) -> "Image.Image":
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d   = ImageDraw.Draw(img)
    m   = size - 1
    pad = max(1, size // 32)
    d.ellipse([pad, pad, m - pad, m - pad], fill=(255, 140, 0, 230))
    inner = max(2, size // 8)
    d.ellipse([inner, inner, m - inner, m - inner], fill=(22, 22, 22, 255))
    centre = max(4, size // 4)
    d.ellipse([centre, centre, m - centre, m - centre], fill=(255, 220, 60, 255))
    if size >= 32:
        spot = size // 3
        d.ellipse([spot, spot, m - spot, m - spot], fill=(255, 255, 220, 220))
    return img


def _build_tray_icon() -> "Image.Image":
    return _draw_icon_frame(64)


def save_icon_file() -> Path:
    ico_path = BASE_DIR / "icon.ico"
    sizes    = [16, 24, 32, 48, 64, 128, 256]
    frames   = [_draw_icon_frame(s).convert("RGBA") for s in sizes]
    frames[-1].save(ico_path, format="ICO",
                    sizes=[(s, s) for s in sizes],
                    append_images=frames[:-1])
    return ico_path

# ── Tray ──────────────────────────────────────────────────────────────────────

def run_tray(stop_event: threading.Event, config_ref: list, settings: SettingsWindow):
    def on_open(_icon, _item):
        settings.show()

    def on_quit(_icon, _item):
        logging.info("Quit from tray.")
        stop_event.set()
        _icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("HDR Enabler", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Open Settings", on_open),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit", on_quit),
    )
    icon = pystray.Icon("HDR Enabler", _build_tray_icon(), "HDR Enabler", menu)
    icon.run()

# ── Logging ───────────────────────────────────────────────────────────────────

def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(LOG_PATH, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    logging.info("=" * 60)
    logging.info("HDR Enabler starting")
    logging.info("=" * 60)

# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    setup_logging()

    if sys.platform != "win32":
        logging.error("Windows only.")
        sys.exit(1)

    # ── Single-instance check ─────────────────────────────────────────────────
    srv_sock = acquire_instance_lock()
    if srv_sock is None:
        logging.info("Another instance is already running — signalling it to open.")
        signal_existing_instance()
        sys.exit(0)

    cfg        = load_config()
    config_ref = [cfg]
    settings   = SettingsWindow(config_ref)

    logging.info(f"Watching: {cfg.get('games', [])}")

    stop_event = threading.Event()

    # ── Monitor thread ────────────────────────────────────────────────────────
    threading.Thread(
        target=monitor_loop, args=(stop_event, config_ref), daemon=True
    ).start()

    # ── IPC listener (shows window when a second instance is launched) ────────
    threading.Thread(
        target=instance_listener,
        args=(srv_sock, settings.show, stop_event),
        daemon=True,
    ).start()

    # ── Always open the settings window on launch ─────────────────────────────
    if TRAY_AVAILABLE:
        save_icon_file()

    # Open settings window in a background thread so tray can start immediately
    threading.Thread(target=settings.show, daemon=True).start()

    if TRAY_AVAILABLE:
        logging.info("Tray icon active.")
        run_tray(stop_event, config_ref, settings)   # blocks until quit
    else:
        logging.warning("pystray/Pillow not found — running console mode. Ctrl+C to quit.")
        try:
            while not stop_event.is_set():
                time.sleep(1)
        except KeyboardInterrupt:
            stop_event.set()

    srv_sock.close()
    logging.info("Shut down.")


if __name__ == "__main__":
    if "--generate-icon" in sys.argv:
        try:
            from PIL import Image, ImageDraw
            p = save_icon_file()
            print(f"Icon saved: {p}")
        except Exception as e:
            print(f"Could not generate icon: {e}")
        sys.exit(0)
    main()
