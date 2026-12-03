"""Allow `python -m youtube_free`."""

from .config import DOWNLOADS_DIR, load_settings, save_settings
from .downloader import DownloadEngine
from .gui.main_window import MainWindow
from PyQt6.QtWidgets import QApplication
import sys


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("youtube-free")
    settings = load_settings()
    engine = DownloadEngine()
    engine.download_path = settings.get("download_path", str(DOWNLOADS_DIR))
    engine.max_concurrent = settings.get("max_concurrent_downloads", 3)
    win = MainWindow(engine, settings)
    win.show()
    try:
        return app.exec()
    finally:
        save_settings(settings)


if __name__ == "__main__":
    sys.exit(main())
