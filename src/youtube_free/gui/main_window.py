"""Main application window."""

from __future__ import annotations

import base64
import shutil
import subprocess
import threading
import urllib.request
import uuid

from PyQt6.QtCore import QByteArray, QObject, QPointF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap, QPolygonF
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from .. import config as cfg
from ..downloader import DownloadEngine
from ..models import DownloadItem, MediaInfo
from .widgets import Card, GhostButton, PrimaryButton, SectionLabel, VirtualQueue

PAGES = {"dashboard": 0, "search": 1, "queue": 2, "settings": 3}
THUMB_CACHE: dict[str, bytes] = {}


def app_icon() -> QIcon:
    """A small drawn icon: no image file to ship, no icon theme to depend on."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#ef4444"))
    painter.drawRoundedRect(2, 2, 60, 60, 14, 14)
    painter.setBrush(QColor("#ffffff"))
    painter.drawPolygon(
        QPolygonF([QPointF(26, 19), QPointF(26, 45), QPointF(47, 32)])
    )
    painter.end()
    return QIcon(pixmap)


class _BackgroundTask(QObject):
    """Runs a blocking call on a daemon thread and reports back by signal.

    A QThread cannot be left running when the window closes: destroying it
    aborts the process ("QThread: Destroyed while thread is still running"),
    which kept a dead window around, and waiting for it froze the close for as
    long as the network call took. A daemon thread has neither problem.
    """

    finished = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(
            target=self._guard, name=f"{type(self).__name__}-{id(self):x}", daemon=True
        )
        self._thread.start()

    def isRunning(self) -> bool:  # noqa: N802 - mirrors the QThread API used here
        return self._thread is not None and self._thread.is_alive()

    def _guard(self) -> None:
        try:
            self.run()
        finally:
            self.finished.emit()

    def run(self) -> None:
        raise NotImplementedError


class InfoFetchTask(_BackgroundTask):
    """Fetches metadata and the thumbnail off the GUI thread."""

    loaded = pyqtSignal(object, object)  # MediaInfo, thumbnail bytes | None
    failed = pyqtSignal(str)

    def __init__(self, engine: DownloadEngine, url: str, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.url = url

    def run(self) -> None:  # noqa: D102
        try:
            info = self.engine.fetch_info(self.url)
        except Exception as exc:  # noqa: BLE001 - surface any yt-dlp error
            self.failed.emit(str(exc) or exc.__class__.__name__)
            return
        data = None
        if info.thumbnail:
            cached = THUMB_CACHE.get(info.thumbnail)
            if cached is not None:
                data = cached
            else:
                try:
                    with urllib.request.urlopen(info.thumbnail, timeout=10) as response:
                        data = response.read(2 * 1024 * 1024)
                    THUMB_CACHE[info.thumbnail] = data
                except Exception:  # noqa: BLE001 - thumbnail is optional
                    data = None
        self.loaded.emit(info, data)


class SearchTask(_BackgroundTask):
    loaded = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, engine: DownloadEngine, query: str, parent=None):
        super().__init__(parent)
        self.engine = engine
        self.query = query

    def run(self) -> None:  # noqa: D102
        try:
            results = self.engine.search(self.query)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc) or exc.__class__.__name__)
            return
        self.loaded.emit(results)


class MainWindow(QMainWindow):
    def __init__(self, engine: DownloadEngine, settings: dict):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self._notified: set[str] = set()
        self._results: list[MediaInfo] = []
        self._current_info: MediaInfo | None = None
        self._fetch_thread: InfoFetchTask | None = None
        self._search_thread: SearchTask | None = None
        self._geometry: str | None = None
        self._force_quit = False
        self._tray: QSystemTrayIcon | None = None
        self._tray_hint_shown = False
        self._window_state = "normal"

        self.setWindowTitle(cfg.APP_DISPLAY_NAME)
        self.setWindowIcon(app_icon())
        self.resize(1100, 720)
        # Apply the stylesheet before building the tree: children then pick it up
        # when they are created instead of forcing a second full re-polish.
        self._apply_theme(self.settings.get("theme", cfg.DEFAULT_THEME))
        self._build_ui()
        self._restore_geometry()
        # Restoring the queue can mean hundreds of rows; do it once the window is
        # on screen so opening the app never waits for it. The timer is a child
        # of the window, so closing early cancels it.
        self._boot_timer = QTimer(self)
        self._boot_timer.setSingleShot(True)
        self._boot_timer.timeout.connect(self._restore_queue)
        self._boot_timer.start(0)
        # Starting the restored downloads imports yt-dlp and opens sockets; keep
        # that off the first frames so the window is interactive immediately.
        self._start_timer = QTimer(self)
        self._start_timer.setSingleShot(True)
        self._start_timer.timeout.connect(self.engine.schedule)
        self._start_timer.start(600)

        self._timer = QTimer(self)
        # 5 Hz keeps progress bars, speeds and ETA moving by eye; a full tick
        # costs ~0.3 ms because the queue view only touches the visible rows.
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._sync_rows)
        self._timer.start()
        self._build_tray()

    # ------------------------------------------------------------------ tray

    def _build_tray(self) -> None:
        """Close-to-tray: the window hides, downloads and the app keep running."""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self._tray = QSystemTrayIcon(app_icon(), self)
        self._tray.setToolTip(cfg.APP_DISPLAY_NAME)
        menu = QMenu()
        menu.addAction("Show window").triggered.connect(self.restore_from_tray)
        menu.addSeparator()
        menu.addAction("Quit").triggered.connect(self.quit_from_tray)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(self._on_tray_activated)
        self._tray.setVisible(bool(self.settings.get("minimize_to_tray", True)))
        # Qt quits when the last window is hidden, which would end the app as
        # soon as the window goes to the tray. Quitting is explicit instead.
        app = QApplication.instance()
        if app is not None:
            app.setQuitOnLastWindowClosed(False)

    def _on_tray_activated(self, reason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            if self.isVisible() and not self.isMinimized():
                self.hide_to_tray()
            else:
                self.restore_from_tray()

    def hide_to_tray(self) -> None:
        """Hide the window but keep the process (and the downloads) alive."""
        if self._tray is not None:
            self._tray.setVisible(True)
        self._window_state = (
            "fullscreen" if self.isFullScreen() else "maximized" if self.isMaximized() else "normal"
        )
        self._remember_geometry()
        self.hide()
        if self._tray is not None and not self._tray_hint_shown:
            self._tray_hint_shown = True
            self._tray.showMessage(
                cfg.APP_DISPLAY_NAME,
                "Still running in the tray. Click the icon to reopen it.",
                QSystemTrayIcon.MessageIcon.Information,
                4000,
            )

    def restore_from_tray(self) -> None:
        if self._window_state == "fullscreen":
            self.showFullScreen()
        elif self._window_state == "maximized":
            self.showMaximized()
        else:
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def quit_from_tray(self) -> None:
        if self._tray is not None:
            self._tray.hide()
        self._force_quit = True
        self.close()

    # ------------------------------------------------------------------ UI setup

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("page")
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        self.pages = QStackedWidget()
        self.pages.addWidget(self._page_dashboard())
        self.pages.addWidget(self._page_search())
        self.pages.addWidget(self._page_queue())
        self.pages.addWidget(self._page_settings())
        root.addWidget(self.pages, stretch=1)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(220)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(16, 24, 16, 16)
        layout.setSpacing(10)

        logo = QLabel("YouTube<br><span style='color:#94a3b8;font-size:11px'>free downloader</span>")
        logo.setObjectName("logo")
        layout.addWidget(logo)
        layout.addSpacing(8)

        self.nav_buttons: dict[str, QPushButton] = {}
        # Text-only labels: colour emoji (📊, ⬇, ⚙, ⏸, ⟳ …) make Qt load the
        # ~10 MB Noto Color Emoji font on the first paint, which delayed showing
        # the window by ~280 ms and slowed every repaint by ~1 ms.
        for name, text in (
            ("dashboard", "Dashboard"),
            ("search", "Search"),
            ("queue", "Queue"),
            ("settings", "Settings"),
        ):
            button = QPushButton(text)
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(40)
            button.clicked.connect(lambda _=False, page=name: self._set_page(page))
            layout.addWidget(button)
            self.nav_buttons[name] = button
        self.nav_buttons["dashboard"].setChecked(True)
        layout.addStretch()

        theme_btn = GhostButton("Theme")
        theme_btn.setFixedHeight(34)
        theme_btn.clicked.connect(self._cycle_theme)
        layout.addWidget(theme_btn)
        return sidebar

    def _page_dashboard(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Quick Download")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 20, 20, 20)
        card_layout.setSpacing(12)

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste a YouTube or media link…")
        self.url_input.setFixedHeight(44)
        self.url_input.returnPressed.connect(self._on_fetch)
        card_layout.addWidget(SectionLabel("LINK"))
        card_layout.addWidget(self.url_input)

        row = QHBoxLayout()
        self.audio_chk = QPushButton("Audio only")
        self.audio_chk.setObjectName("audioToggle")
        self.audio_chk.setCheckable(True)
        self.audio_chk.setCursor(Qt.CursorShape.PointingHandCursor)
        self.audio_chk.setFixedHeight(40)
        self.btn_fetch = PrimaryButton("Get Info")
        self.btn_fetch.clicked.connect(self._on_fetch)
        row.addWidget(self.audio_chk)
        row.addWidget(self.btn_fetch)
        row.addStretch()
        card_layout.addLayout(row)

        self.info_card = Card()
        self.info_card.setVisible(False)
        info_layout = QVBoxLayout(self.info_card)
        info_layout.setContentsMargins(16, 16, 16, 16)
        info_layout.setSpacing(10)

        self.info_thumb = QLabel()
        self.info_thumb.setObjectName("thumbLarge")
        self.info_thumb.setFixedSize(160, 90)
        self.info_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.info_title = QLabel("")
        self.info_title.setStyleSheet("font-weight: 700; font-size: 15px;")
        self.info_title.setWordWrap(True)
        self.info_meta = QLabel("")
        self.info_meta.setObjectName("muted")

        text_col = QVBoxLayout()
        text_col.addWidget(self.info_title)
        text_col.addWidget(self.info_meta)
        text_col.addStretch()
        info_row = QHBoxLayout()
        info_row.addWidget(self.info_thumb)
        info_row.addLayout(text_col, stretch=1)
        info_layout.addLayout(info_row)

        dl_row = QHBoxLayout()
        self.btn_dl_video = PrimaryButton("Download Video")
        self.btn_dl_audio = PrimaryButton("Download Audio")
        self.btn_dl_video.clicked.connect(lambda: self._on_download(False))
        self.btn_dl_audio.clicked.connect(lambda: self._on_download(True))
        dl_row.addWidget(self.btn_dl_video)
        dl_row.addWidget(self.btn_dl_audio)
        dl_row.addStretch()
        info_layout.addLayout(dl_row)

        card_layout.addWidget(self.info_card)
        layout.addWidget(card)
        layout.addStretch()
        return page

    def _page_search(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        title = QLabel("Search & Download")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search YouTube…")
        self.search_input.setFixedHeight(44)
        self.search_input.returnPressed.connect(self._on_search)
        layout.addWidget(self.search_input)

        btn_row = QHBoxLayout()
        self.btn_search_go = PrimaryButton("Search")
        self.btn_search_go.clicked.connect(self._on_search)
        btn_row.addWidget(self.btn_search_go)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        self.search_results = QListWidget()
        layout.addWidget(self.search_results, stretch=1)

        self.btn_dl_sel = PrimaryButton("Download Selected")
        self.btn_dl_sel.setEnabled(False)
        self.btn_dl_sel.clicked.connect(self._on_download_selected)
        layout.addWidget(self.btn_dl_sel)
        self.search_results.currentItemChanged.connect(
            lambda *_: self.btn_dl_sel.setEnabled(self.search_results.currentItem() is not None)
        )
        self.search_results.itemDoubleClicked.connect(lambda *_: self._on_download_selected())
        return page

    def _page_queue(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        header = QHBoxLayout()
        title = QLabel("Download Queue")
        title.setObjectName("pageTitle")
        self.queue_summary = QLabel("")
        self.queue_summary.setObjectName("muted")
        header.addWidget(title)
        header.addSpacing(12)
        header.addWidget(self.queue_summary)
        header.addStretch()
        layout.addLayout(header)

        self.queue_scroll = QScrollArea()
        self.queue_scroll.setWidgetResizable(True)
        self.queue_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.queue_view = VirtualQueue(self._on_toggle, self._on_retry, self._on_remove)
        self.queue_scroll.setWidget(self.queue_view)
        self.queue_view.attach(self.queue_scroll)
        layout.addWidget(self.queue_scroll, stretch=1)

        ctrl = QHBoxLayout()
        self.btn_clear = GhostButton("Clear Finished")
        self.btn_clear.clicked.connect(self._clear_finished)
        ctrl.addWidget(self.btn_clear)
        ctrl.addStretch()
        layout.addLayout(ctrl)
        return page

    def _page_settings(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        title = QLabel("Settings")
        title.setObjectName("pageTitle")
        layout.addWidget(title)

        card = Card()
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 20, 20, 20)
        card_layout.setSpacing(14)

        theme_row = QHBoxLayout()
        theme_row.addWidget(QLabel("Theme"))
        theme_row.addStretch()
        self.theme_cb = QComboBox()
        self.theme_cb.addItems(cfg.THEMES)
        self.theme_cb.setCurrentText(self.settings.get("theme", cfg.DEFAULT_THEME))
        self.theme_cb.currentTextChanged.connect(self._on_theme_change)
        theme_row.addWidget(self.theme_cb)
        card_layout.addLayout(theme_row)

        path_row = QHBoxLayout()
        path_row.addWidget(QLabel("Download folder"))
        path_row.addStretch()
        self.path_edit = QLineEdit(self.settings.get("download_path", str(cfg.DOWNLOADS_DIR)))
        self.path_edit.setFixedWidth(320)
        self.path_edit.setReadOnly(True)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_path)
        path_row.addWidget(self.path_edit)
        path_row.addWidget(browse)
        card_layout.addLayout(path_row)

        card_layout.addWidget(SectionLabel("ENGINE"))
        concurrency_row = QHBoxLayout()
        concurrency_row.addWidget(QLabel("Max concurrent downloads"))
        concurrency_row.addStretch()
        self.max_con_spin = QSpinBox()
        self.max_con_spin.setRange(1, 10)
        self.max_con_spin.setValue(int(self.settings.get("max_concurrent_downloads", 3)))
        concurrency_row.addWidget(self.max_con_spin)
        card_layout.addLayout(concurrency_row)

        self.chk_meta = QCheckBox("Embed metadata")
        self.chk_meta.setChecked(bool(self.settings.get("embed_metadata", True)))
        card_layout.addWidget(self.chk_meta)

        self.chk_thumb = QCheckBox("Embed thumbnail")
        self.chk_thumb.setChecked(bool(self.settings.get("embed_thumbnail", True)))
        card_layout.addWidget(self.chk_thumb)

        self.chk_subs = QCheckBox("Embed subtitles (slower downloads)")
        self.chk_subs.setChecked(bool(self.settings.get("embed_subtitles", False)))
        card_layout.addWidget(self.chk_subs)

        self.chk_notif = QCheckBox("Desktop notifications when a download finishes")
        self.chk_notif.setChecked(bool(self.settings.get("notifications", True)))
        card_layout.addWidget(self.chk_notif)

        self.chk_tray = QCheckBox("Keep running in the tray when the window is closed")
        self.chk_tray.setChecked(bool(self.settings.get("minimize_to_tray", True)))
        self.chk_tray.setEnabled(QSystemTrayIcon.isSystemTrayAvailable())
        card_layout.addWidget(self.chk_tray)

        save_btn = PrimaryButton("Save Settings")
        save_btn.clicked.connect(self._save_settings)
        card_layout.addWidget(save_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(card)
        layout.addStretch()
        return page

    # ------------------------------------------------------------------ theme

    def _system_is_dark(self) -> bool:
        app = QApplication.instance()
        if app is None:
            return False
        return app.palette().color(QPalette.ColorRole.Window).lightness() < 128

    def _apply_theme(self, theme: str) -> None:
        # The window owns the sheet: child dialogs inherit it, and re-polishing one
        # window is about three times cheaper than re-polishing the application.
        self.setStyleSheet(cfg.stylesheet_for(theme, system_is_dark=self._system_is_dark()))

    def _cycle_theme(self) -> None:
        current = self.settings.get("theme", cfg.DEFAULT_THEME)
        index = cfg.THEMES.index(current) if current in cfg.THEMES else 0
        self._on_theme_change(cfg.THEMES[(index + 1) % len(cfg.THEMES)])

    def _on_theme_change(self, theme: str) -> None:
        self.settings["theme"] = theme
        if self.theme_cb.currentText() != theme:
            self.theme_cb.setCurrentText(theme)
        self._apply_theme(theme)
        cfg.save_settings(self.settings)

    # ------------------------------------------------------------------ navigation

    def _set_page(self, name: str) -> None:
        self.pages.setCurrentIndex(PAGES[name])
        for key, button in self.nav_buttons.items():
            button.setChecked(key == name)

    # ------------------------------------------------------------------ queue

    def _restore_queue(self) -> None:
        # The queue is virtualised, so this only materialises the rows that fit
        # on screen; a thousand restored downloads cost the same as five.
        self.queue_view.set_items(self.engine.load_queue())
        self._sync_rows()

    def _drop_row(self, item_id: str) -> None:
        self.queue_view.remove(item_id)
        self._sync_summary()

    def _sync_rows(self) -> None:
        items = self.engine.all_items()
        self.queue_view.set_items(items)
        for item in items:
            if item.status == "completed" and item.id not in self._notified:
                self._notified.add(item.id)
                self._notify(item)
        self._sync_summary()

    def _sync_summary(self) -> None:
        items = self.queue_view.items()
        active = sum(1 for item in items if item.status == "downloading")
        done = sum(1 for item in items if item.status == "completed")
        summary = f"{len(items)} item(s) · {active} downloading · {done} completed" if items else "empty"
        if self.queue_summary.text() != summary:
            self.queue_summary.setText(summary)

    def _notify(self, item: DownloadItem) -> None:
        if not self.settings.get("notifications", True):
            return
        if not shutil.which("notify-send"):
            return
        title = (item.title or "Download finished").replace("\n", " ")[:80]
        try:
            subprocess.Popen(  # noqa: S603 - fixed binary, argument list, no shell
                ["notify-send", "-a", cfg.APP_DISPLAY_NAME, "Download finished", title],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            pass

    def _on_toggle(self, item_id: str) -> None:
        self.engine.toggle(item_id)

    def _on_retry(self, item_id: str) -> None:
        self.engine.retry(item_id)

    def _on_remove(self, item_id: str) -> None:
        self.engine.remove(item_id)
        self._drop_row(item_id)

    def _clear_finished(self) -> None:
        for item_id in self.engine.clear_finished():
            self._drop_row(item_id)

    # ------------------------------------------------------------------ dashboard actions

    def _on_fetch(self) -> None:
        url = self.url_input.text().strip()
        if not url:
            return
        if self._fetch_thread is not None and self._fetch_thread.isRunning():
            return
        self.btn_fetch.setEnabled(False)
        self.btn_fetch.setText("Fetching…")
        self._fetch_thread = InfoFetchTask(self.engine, url, self)
        self._fetch_thread.loaded.connect(self._on_fetch_done)
        self._fetch_thread.failed.connect(self._on_fetch_error)
        self._fetch_thread.finished.connect(self._reset_fetch_button)
        self._fetch_thread.start()

    def _reset_fetch_button(self) -> None:
        self.btn_fetch.setEnabled(True)
        self.btn_fetch.setText("Get Info")

    def _on_fetch_done(self, info: MediaInfo, thumb: object) -> None:
        self._current_info = info
        self.info_title.setText(info.title or "Unknown")
        bits = [info.uploader or "unknown uploader", info.duration_str or "live", info.ext or "video"]
        if info.is_playlist:
            bits.append(f"{len(info.entries)} items")
        self.info_meta.setText("  •  ".join(part for part in bits if part))
        if isinstance(thumb, (bytes, bytearray)):
            pixmap = QPixmap()
            if pixmap.loadFromData(bytes(thumb)):
                self.info_thumb.setPixmap(
                    pixmap.scaled(
                        160,
                        90,
                        Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        self.info_card.setVisible(True)

    def _on_fetch_error(self, message: str) -> None:
        QMessageBox.warning(self, "Fetch failed", f"Could not fetch info:\n{message}")

    def _on_download(self, audio_only: bool) -> None:
        info = self._current_info
        if info is None:
            QMessageBox.information(self, cfg.APP_DISPLAY_NAME, "Fetch info first.")
            return
        entries = info.entries if info.is_playlist else [info]
        added = 0
        for media in entries:
            url = media.webpage_url or media.url
            if not url:
                continue
            item = DownloadItem(
                id=str(uuid.uuid4()),
                url=url,
                title=media.title,
                format_id=(
                    self.settings.get("default_audio_format", cfg.DEFAULT_AUDIO_FORMAT)
                    if audio_only
                    else self.settings.get("default_format", cfg.DEFAULT_FORMAT)
                ),
            )
            self.engine.add(item, audio_only=audio_only)
            added += 1
        if not added:
            QMessageBox.warning(self, cfg.APP_DISPLAY_NAME, "No downloadable item found in this link.")
            return
        self._set_page("queue")
        self._sync_rows()

    # ------------------------------------------------------------------ search actions

    def _on_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            return
        if self._search_thread is not None and self._search_thread.isRunning():
            return
        self.btn_search_go.setEnabled(False)
        self.btn_search_go.setText("Searching…")
        self._search_thread = SearchTask(self.engine, query, self)
        self._search_thread.loaded.connect(self._on_search_done)
        self._search_thread.failed.connect(self._on_search_error)
        self._search_thread.finished.connect(self._reset_search_button)
        self._search_thread.start()

    def _reset_search_button(self) -> None:
        self.btn_search_go.setEnabled(True)
        self.btn_search_go.setText("Search")

    def _on_search_done(self, results: list) -> None:
        self._results = list(results)
        self.search_results.clear()
        if not self._results:
            self.btn_dl_sel.setEnabled(False)
            return
        for media in self._results:
            label = media.title
            if media.duration_str:
                label = f"{label}  [{media.duration_str}]"
            entry = QListWidgetItem(label)
            entry.setData(Qt.ItemDataRole.UserRole, media)
            if media.uploader:
                entry.setToolTip(media.uploader)
            self.search_results.addItem(entry)
        self.search_results.setCurrentRow(0)

    def _on_search_error(self, message: str) -> None:
        QMessageBox.warning(self, "Search failed", message)

    def _on_download_selected(self) -> None:
        entry = self.search_results.currentItem()
        if entry is None:
            return
        media = entry.data(Qt.ItemDataRole.UserRole)
        if not isinstance(media, MediaInfo) or not media.url:
            return
        audio_only = self.audio_chk.isChecked()
        item = DownloadItem(
            id=str(uuid.uuid4()),
            url=media.url,
            title=media.title,
            format_id=(
                self.settings.get("default_audio_format", cfg.DEFAULT_AUDIO_FORMAT)
                if audio_only
                else self.settings.get("default_format", cfg.DEFAULT_FORMAT)
            ),
        )
        self.engine.add(item, audio_only=audio_only)
        self._set_page("queue")
        self._sync_rows()

    # ------------------------------------------------------------------ settings

    def _browse_path(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self, "Select download folder", self.path_edit.text() or str(cfg.DOWNLOADS_DIR)
        )
        if directory:
            self.path_edit.setText(directory)

    def _save_settings(self) -> None:
        self.settings["download_path"] = self.path_edit.text() or str(cfg.DOWNLOADS_DIR)
        self.settings["max_concurrent_downloads"] = self.max_con_spin.value()
        self.settings["embed_metadata"] = self.chk_meta.isChecked()
        self.settings["embed_thumbnail"] = self.chk_thumb.isChecked()
        self.settings["embed_subtitles"] = self.chk_subs.isChecked()
        self.settings["notifications"] = self.chk_notif.isChecked()
        self.settings["minimize_to_tray"] = self.chk_tray.isChecked()
        if self._tray is not None:
            self._tray.setVisible(self.settings["minimize_to_tray"])
        self.engine.apply_settings(self.settings)
        cfg.save_settings(self.settings)
        QMessageBox.information(self, "Settings", "Settings saved.")

    # ------------------------------------------------------------------ lifecycle

    def _restore_geometry(self) -> None:
        raw = self.settings.get("window_geometry")
        if not raw:
            return
        try:
            self.restoreGeometry(QByteArray(base64.b64decode(raw)))
        except (ValueError, TypeError):
            pass

    def _remember_geometry(self) -> None:
        try:
            self._geometry = base64.b64encode(bytes(self.saveGeometry())).decode("ascii")
        except (ValueError, TypeError):
            self._geometry = None

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt API
        # The close button hides the window into the tray, so downloads keep
        # going and the app can be reopened from the tray icon.
        if (
            self._tray is not None
            and not self._force_quit
            and bool(self.settings.get("minimize_to_tray", True))
        ):
            event.ignore()
            self.hide_to_tray()
            return
        # Snapshot the geometry while the window still has its real state
        # (maximised vs normal), then close right away. Persisting does an atomic
        # write plus fsync (~20 ms for a large queue) and must not leave a frozen
        # window behind, so it runs from persist() after the event loop returns.
        if self.isVisible():
            self._remember_geometry()
        self._timer.stop()
        self._boot_timer.stop()
        self._start_timer.stop()
        super().closeEvent(event)
        app = QApplication.instance()
        if app is not None:
            app.quit()

    def persist(self) -> None:
        """Save the geometry, the queue and the settings once the window is gone."""
        if self._geometry:
            self.settings["window_geometry"] = self._geometry
        self.engine.save_queue()
        cfg.save_settings(self.settings)


def prefill_urls(window: MainWindow, urls: list[str]) -> None:
    """Queue URLs passed on the command line and jump to the queue page."""
    if not urls:
        return
    for url in urls:
        item = DownloadItem(id=str(uuid.uuid4()), url=url, title=url)
        window.engine.add(item)
    window._set_page("queue")
    window._sync_rows()
