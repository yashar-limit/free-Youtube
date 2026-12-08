"""Application configuration, paths, defaults and theming."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

APP_NAME = "red-enhanced"  # kept for backwards compatible config/data folders
APP_DISPLAY_NAME = "YouTube-free"

# XDG directories (fall back to sensible defaults when the variable is empty).
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
XDG_CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")

CONFIG_DIR = XDG_CONFIG_HOME / APP_NAME
DATA_DIR = XDG_DATA_HOME / APP_NAME
CACHE_DIR = XDG_CACHE_HOME / APP_NAME
DOWNLOADS_DIR = Path.home() / "Downloads" / APP_NAME

CONFIG_FILE = CONFIG_DIR / "settings.json"
QUEUE_FILE = DATA_DIR / "queue.json"
HISTORY_FILE = DATA_DIR / "history.json"
COOKIES_FILE = CONFIG_DIR / "cookies.txt"
ENGINE_DIR = DATA_DIR / "engine"

THEMES = ("light", "dark", "system")
DEFAULT_THEME = "system"
DEFAULT_FORMAT = "bestvideo*+bestaudio/best"
DEFAULT_AUDIO_FORMAT = "mp3"
DEFAULT_AUDIO_QUALITY = "0"  # best

DEFAULT_SETTINGS = {
    "theme": DEFAULT_THEME,
    "download_path": str(DOWNLOADS_DIR),
    "default_format": DEFAULT_FORMAT,
    "default_audio_format": DEFAULT_AUDIO_FORMAT,
    "default_audio_quality": DEFAULT_AUDIO_QUALITY,
    "embed_metadata": True,
    "embed_thumbnail": True,
    "embed_subtitles": False,
    "subtitle_langs": ["en"],
    "max_concurrent_downloads": 3,
    "fragment_concurrency": 8,
    "notifications": True,
    "minimize_to_tray": True,
    "window_geometry": None,
}

DESKTOP_ENTRY = """[Desktop Entry]
Name=YouTube-free
GenericName=Audio/Video Downloader
Comment=Download audio and video from YouTube and 1500+ websites
Exec=youtube-free
Icon=youtube-free
Terminal=false
Type=Application
Categories=AudioVideo;Network;Downloader;
Keywords=youtube;downloader;mp3;mp4;video;audio;
"""

PALETTES = {
    "light": {
        "bg": "#f8fafc",
        "card": "#ffffff",
        "border": "#e5e7eb",
        "text": "#111827",
        "muted": "#6b7280",
        "input": "#ffffff",
        "selection": "#eff6ff",
        "soft": "#f1f5f9",
        "chip": "#dbeafe",
        "accent_text": "#2563eb",
        "thumb": "#cbd5e1",
    },
    "dark": {
        "bg": "#0f172a",
        "card": "#1e293b",
        "border": "#334155",
        "text": "#e2e8f0",
        "muted": "#94a3b8",
        "input": "#0b1424",
        "selection": "#1d4ed8",
        "soft": "#172033",
        "chip": "#1e3a8a",
        "accent_text": "#93c5fd",
        "thumb": "#334155",
    },
}

_STYLESHEET = """
QWidget#page {{ background: {bg}; }}
QMainWindow {{ background: {bg}; }}
QFrame#card {{ background: {card}; border: 1px solid {border}; border-radius: 10px; }}
QLabel {{ color: {text}; }}
QLabel#pageTitle {{ color: {text}; font-size: 22px; font-weight: 800; }}
QLabel#muted {{ color: {muted}; font-size: 12px; font-weight: 700; }}
QLabel#rowTitle {{ color: {text}; font-size: 13px; font-weight: 600; }}
QLabel#rowSub {{ color: {muted}; font-size: 11px; }}
QLineEdit {{
    background: {input}; color: {text}; border: 1px solid {border};
    border-radius: 8px; padding: 0 12px; font-size: 14px;
}}
QLineEdit:focus {{ border-color: #3b82f6; }}
QListWidget {{
    background: {card}; color: {text}; border: 1px solid {border};
    border-radius: 8px;
}}
QListWidget::item {{ border-bottom: 1px solid {border}; padding: 10px; }}
QListWidget::item:selected {{ background: {selection}; color: {text}; }}
QComboBox, QSpinBox {{
    background: {input}; color: {text}; border: 1px solid {border};
    border-radius: 6px; padding: 4px 8px; min-height: 22px;
}}
QComboBox QAbstractItemView {{ background: {card}; color: {text}; }}
QCheckBox {{ color: {text}; }}
QScrollArea {{ border: none; background: transparent; }}
QWidget#page, QWidget#queueContainer {{ background: {bg}; }}
QWidget#metroRow {{ background: transparent; border-bottom: 1px solid {border}; }}
QProgressBar#rowProgress {{
    background: {soft}; border: none; border-radius: 2px; max-height: 4px;
}}
QProgressBar#rowProgress::chunk {{ background: #3b82f6; border-radius: 2px; }}
QMessageBox {{ background: {bg}; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {border}; }}

/* Widgets are styled here instead of with per-widget setStyleSheet calls:
   every inline stylesheet used to add a style engine per widget and made
   building rows, dialogs and repolishing the window much slower. */
QFrame#sidebar {{ background: #0f172a; border: none; }}
QLabel#logo {{ color: white; font-size: 20px; font-weight: 800; }}
QPushButton#navButton {{
    background: transparent; color: #cbd5e1; border: none; border-radius: 8px;
    text-align: left; padding: 0 14px; font-size: 13px; font-weight: 600;
}}
QPushButton#navButton:hover {{ background: #1e293b; color: white; }}
QPushButton#navButton:checked {{ background: #3b82f6; color: white; }}
QPushButton#primary {{
    background: #3b82f6; color: white; border: none; border-radius: 6px;
    padding: 8px 16px; font-weight: 600;
}}
QPushButton#primary:hover {{ background: #2563eb; }}
QPushButton#primary:pressed {{ background: #1d4ed8; }}
QPushButton#primary:disabled {{ background: #cbd5e1; color: #94a3b8; }}
QPushButton#ghost {{
    background: transparent; color: #3b82f6; border: 1px solid #3b82f6;
    border-radius: 6px; padding: 6px 14px; font-weight: 600;
}}
QPushButton#ghost:hover {{ background: {selection}; color: {accent_text}; }}
QPushButton#ghost:pressed {{ background: {chip}; }}
QPushButton#ghost:disabled {{ color: {muted}; border-color: {border}; }}
QPushButton#rowClose {{
    background: transparent; color: #9ca3af; border: none;
    border-radius: 13px; font-size: 16px;
}}
QPushButton#rowClose:hover {{ background: #fee2e2; color: #dc2626; }}
QPushButton#audioToggle {{
    background: {soft}; border: 1px solid {border}; border-radius: 8px;
    color: {text}; font-weight: 600; padding: 0 14px;
}}
QPushButton#audioToggle:checked {{ background: {chip}; color: {accent_text}; border-color: #3b82f6; }}
QLabel#rowStatus {{ font-weight: 700; font-size: 11px; }}
QLabel#thumb {{ background: {thumb}; border-radius: 4px; }}
QLabel#thumbLarge {{ background: {thumb}; border-radius: 6px; }}
"""


def palette_for(theme: str, *, system_is_dark: bool = False) -> dict[str, str]:
    """Return the colour palette for a theme name."""
    if theme == "system":
        theme = "dark" if system_is_dark else "light"
    return PALETTES.get(theme, PALETTES["light"])


def stylesheet_for(theme: str, *, system_is_dark: bool = False) -> str:
    """Return the application stylesheet for a theme name."""
    return _STYLESHEET.format(**palette_for(theme, system_is_dark=system_is_dark))


def atomic_write(path: Path, text: str) -> None:
    """Write text to *path* atomically so a crash never leaves a half file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_settings() -> dict:
    """Load settings from disk, merged over the defaults."""
    settings = dict(DEFAULT_SETTINGS)
    try:
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                settings.update({k: v for k, v in data.items() if v is not None})
    except (OSError, ValueError):
        pass
    if settings.get("theme") not in THEMES:
        settings["theme"] = DEFAULT_THEME
    try:
        settings["max_concurrent_downloads"] = max(1, int(settings.get("max_concurrent_downloads", 3)))
    except (TypeError, ValueError):
        settings["max_concurrent_downloads"] = 3
    try:
        settings["fragment_concurrency"] = max(1, int(settings.get("fragment_concurrency", 4)))
    except (TypeError, ValueError):
        settings["fragment_concurrency"] = 4
    return settings


def save_settings(settings: dict) -> None:
    """Persist settings; failures are non fatal."""
    try:
        atomic_write(CONFIG_FILE, json.dumps(settings, indent=2, ensure_ascii=False))
    except OSError:
        pass


def ensure_dirs(download_path: str | Path | None = None) -> None:
    """Create the config, data and download directories if needed."""
    for directory in (CONFIG_DIR, DATA_DIR, CACHE_DIR):
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    if download_path:
        try:
            Path(download_path).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
