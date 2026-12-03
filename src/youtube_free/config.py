"""Application configuration and paths."""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_NAME = "red-enhanced"
APP_DISPLAY_NAME = "Red Enhanced"

# XDG directories
XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share"))
XDG_CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))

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
DEFAULT_FORMAT = "bestvideo+bestaudio/best"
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
    "embed_subtitles": True,
    "embed_chapters": True,
    "sponsorblock": False,
    "max_concurrent_downloads": 3,
    "notifications": True,
    "system_tray": True,
    "keep_screen_awake": True,
    "auto_update_engine": True,
    "window_geometry": None,
    "window_state": None,
}

DESKTOP_ENTRY = """[Desktop Entry]
Name=Red Enhanced
GenericName=Audio/Video Downloader
Comment=Download audio and video from YouTube and 1500+ websites
Exec=red-enhanced
Icon=red-enhanced
Terminal=false
Type=Application
Categories=AudioVideo;Network;Downloader;
Keywords=youtube;downloader;mp3;mp4;video;audio;
"""


def load_settings() -> dict:
    settings = dict(DEFAULT_SETTINGS)
    try:
        if CONFIG_FILE.exists():
            data = json.loads(CONFIG_FILE.read_text())
            settings.update(data)
    except Exception:  # noqa: BLE001
        pass
    return settings


def save_settings(settings: dict) -> None:
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(json.dumps(settings, indent=2))
    except Exception:  # noqa: BLE001
        pass
