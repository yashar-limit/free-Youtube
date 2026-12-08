"""Command line entry point for YouTube-free."""

from __future__ import annotations

import argparse
import sys
import time
import uuid

from . import config as cfg
from .downloader import DownloadEngine
from .models import COMPLETED, DownloadItem


def _download_cli(urls: list[str], audio_only: bool, settings: dict) -> int:
    """Download without opening the GUI and report the outcome."""
    engine = DownloadEngine(settings, on_log=lambda message: print(message, file=sys.stderr))
    for url in urls:
        item = DownloadItem(
            id=str(uuid.uuid4()),
            url=url,
            title=url,
            format_id=(
                settings.get("default_audio_format", cfg.DEFAULT_AUDIO_FORMAT)
                if audio_only
                else settings.get("default_format", cfg.DEFAULT_FORMAT)
            ),
        )
        engine.add(item, audio_only=audio_only)

    try:
        while engine.has_active() or not all(item.is_finished for item in engine.all_items()):
            time.sleep(0.3)
    except KeyboardInterrupt:
        for item in engine.all_items():
            engine.cancel(item.id)
        print("interrupted", file=sys.stderr)
        return 130

    items = engine.all_items()
    for item in items:
        print(f"{item.status:>10}  {item.title or item.url}")
    return 0 if items and all(item.status == COMPLETED for item in items) else 1


def _run_gui(urls: list[str], settings: dict) -> int:
    from PyQt6.QtWidgets import QApplication

    from .gui.main_window import MainWindow, prefill_urls

    app = QApplication.instance() or QApplication(sys.argv[:1])
    app.setApplicationName(cfg.APP_NAME)
    app.setApplicationDisplayName(cfg.APP_DISPLAY_NAME)
    engine = DownloadEngine(settings)
    window = MainWindow(engine, settings)
    prefill_urls(window, urls)
    window.show()
    try:
        return app.exec()
    finally:
        # The window is already gone at this point, so the queue write (which
        # does an fsync) can no longer be seen as a frozen window or keep a
        # closed app alive in the taskbar.
        window.persist()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="youtube-free",
        description="Download video and audio from YouTube and 1500+ other sites.",
    )
    parser.add_argument("urls", nargs="*", help="media URLs to download")
    parser.add_argument(
        "--download",
        action="store_true",
        help="download in the terminal instead of opening the window",
    )
    parser.add_argument("--audio", action="store_true", help="extract audio only")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__import__('youtube_free').__version__}")
    args = parser.parse_args(argv)

    settings = cfg.load_settings()
    cfg.ensure_dirs(settings.get("download_path"))

    if args.download:
        if not args.urls:
            parser.error("--download needs at least one URL")
        return _download_cli(args.urls, args.audio, settings)
    return _run_gui(args.urls, settings)
