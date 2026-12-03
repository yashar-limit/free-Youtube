"""Main application window."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from PyQt6.QtCore import QDateTime, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QScrollArea, QSplitter, QStackedWidget, QVBoxLayout, QWidget,
)
from PyQt6.QtGui import QIcon, QPixmap

from ..config import (
    DEFAULT_AUDIO_FORMAT,
    DEFAULT_FORMAT,
    DEFAULT_SETTINGS,
    DOWNLOADS_DIR,
    THEMES,
    load_settings,
    save_settings,
)
from ..downloader import DownloadEngine
from ..models import DownloadItem, MediaInfo
from .widgets import Card, GhostButton, MetroRow, PrimaryButton, SectionLabel

# Avoid unused import lint
ACCENT = "#3b82f6"


class InfoFetchThread(QThread):
    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, engine, url):
        super().__init__()
        self.engine = engine
        self.url = url

    def run(self):
        try:
            info = self.engine.fetch_info(self.url)
            self.finished.emit(info)
        except Exception as exc:  # noqa: BLE001
            self.error.emit(str(exc))


class DownloadThread(QThread):
    progress = pyqtSignal(object)
    status = pyqtSignal(object)

    def __init__(self, engine, item_id, audio_only):
        super().__init__()
        self.engine = engine
        self.item_id = item_id
        self.audio_only = audio_only

    def run(self):
        self.engine._run_download(self.item_id, self.audio_only)


class MainWindow(QMainWindow):
    def __init__(self, engine: DownloadEngine, settings: dict):
        super().__init__()
        self.engine = engine
        self.settings = settings
        self.setWindowTitle("Red Enhanced")
        self.resize(1100, 700)

        self._build_ui()
        self._apply_theme(settings.get("theme", "system"))
        self._load_queue()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_rows)
        self._refresh_timer.start(1000)
        self._rows: dict = {}

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Sidebar
        sidebar = QFrame()
        sidebar.setFixedWidth(220)
        sidebar.setStyleSheet("background: #0f172a;")
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(16, 24, 16, 16)
        sl.setSpacing(12)

        logo = QLabel("Red<br><span style='color:#94a3b8;font-size:11px'>Enhanced</span>")
        logo.setStyleSheet("color: white; font-size: 20px; font-weight: 800;")
        sl.addWidget(logo)

        self.btn_dashboard = PrimaryButton("📊 ネルボード") if False else QPushButton("📊  Dashboard")
        self.btn_search = QPushButton("🔍  Search")
        self.btn_queue = QPushButton("⬇  Queue")
        self.btn_settings = QPushButton("⚙  Settings")
        for b in (self.btn_dashboard, self.btn_search, self.btn_queue, self.btn_settings):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(40)
            b.setStyleSheet(
                "QPushButton { background: transparent; color: #cbd5e1; border: none; "
                "border-radius: 8px; text-align: left; padding: 0 14px; font-size: 13px; font-weight: 600; }"
                "QPushButton:hover { background: #1e293b; color: white; }"
                "QPushButton:checked { background: #3b82f6; color: white; }"
            )
            b.setCheckable(True)
        self.btn_dashboard.setChecked(True)
        self.btn_dashboard.clicked.connect(lambda: self._set_page("dashboard"))
        self.btn_search.clicked.connect(lambda: self._set_page("search"))
        self.btn_queue.clicked.connect(lambda: self._set_page("queue"))
        self.btn_settings.clicked.connect(lambda: self._set_page("settings"))
        sl.addWidget(self.btn_dashboard)
        sl.addWidget(self.btn_search)
        sl.addWidget(self.btn_queue)
        sl.addWidget(self.btn_settings)
        sl.addStretch()

        self.btn_theme = GhostButton("🌓  Theme")
        self.btn_theme.setFixedHeight(34)
        self.btn_theme.clicked.connect(self._toggle_theme)
        sl.addWidget(self.btn_theme)

        # Pages stack
        self.pages = QStackedWidget()
        root.addWidget(sidebar)
        root.addWidget(self.pages)

        self.pages.addWidget(self._page_dashboard())
        self.pages.addWidget(self._page_search())
        self.pages.addWidget(self._page_queue())
        self.pages.addWidget(self._page_settings())

    def _page_dashboard(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)

        h = QLabel("Quick Download")
        h.setStyleSheet("font-size: 22px; font-weight: 800; color: #111827;")
        lay.addWidget(h)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 20, 20, 20)
        cl.setSpacing(12)

        self.url_input = QLineEdit()
        self.url_input.setPlaceholderText("Paste YouTube or media link…")
        self.url_input.setFixedHeight(44)
        self.url_input.setStyleSheet(
            "QLineEdit { border: 1px solid #e5e7eb; border-radius: 8px; padding: 0 14px; font-size: 14px; }"
            "QLineEdit:focus { border-color: #3b82f6; }"
        )
        cl.addWidget(SectionLabel("Link"))
        cl.addWidget(self.url_input)

        row = QHBoxLayout()
        self.audio_chk = QPushButton("🎵 Audio only")
        self.audio_chk.setCheckable(True)
        self.audio_chk.setFixedHeight(40)
        self.audio_chk.setStyleSheet(
            "QPushButton { background: #f8fafc; border: 1px solid #e5e7eb; border-radius: 8px; "
            "color: #374151; font-weight: 600; padding: 0 14px; }"
            "QPushButton:checked { background: #dbeafe; color: #2563eb; border-color: #3b82f6; }"
        )
        self.btn_fetch = PrimaryButton("🔎 Get Info")
        self.btn_fetch.clicked.connect(self._on_fetch)
        row.addWidget(self.audio_chk)
        row.addWidget(self.btn_fetch)
        cl.addLayout(row)

        self.info_card = Card()
        self.info_card.setVisible(False)
        il = QVBoxLayout(self.info_card)
        il.setContentsMargins(16, 16, 16, 16)
        self.info_title = QLabel("")
        self.info_title.setStyleSheet("font-weight: 700; font-size: 15px; color: #111827;")
        self.info_meta = QLabel("")
        self.info_meta.setStyleSheet("color: #6b7280; font-size: 12px;")
        self.info_thumb = QLabel()
        self.info_thumb.setFixedSize(160, 90)
        self.info_thumb.setStyleSheet("background: #e5e7eb; border-radius: 6px;")
        self.info_thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        info_row = QHBoxLayout()
        info_row.addWidget(self.info_thumb)
        infot = QVBoxLayout()
        infot.addWidget(self.info_title)
        infot.addWidget(self.info_meta)
        info_row.addLayout(infot, stretch=1)
        il.addLayout(info_row)

        dl_row = QHBoxLayout()
        self.btn_dl_video = PrimaryButton("⬇  Download Video")
        self.btn_dl_audio = PrimaryButton("⬇  Download Audio")
        self.btn_dl_video.clicked.connect(lambda: self._on_download(False))
        self.btn_dl_audio.clicked.connect(lambda: self._on_download(True))
        dl_row.addWidget(self.btn_dl_video)
        dl_row.addWidget(self.btn_dl_audio)
        il.addLayout(dl_row)

        cl.addWidget(self.info_card)
        lay.addWidget(card)
        lay.addStretch()
        return w

    def _page_search(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(12)

        h = QLabel("Search & Download")
        h.setStyleSheet("font-size: 22px; font-weight: 800; color: #111827;")
        lay.addWidget(h)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search YouTube…")
        self.search_input.setFixedHeight(44)
        self.search_input.setStyleSheet(
            "QLineEdit { border: 1px solid #e5e7eb; border-radius: 8px; padding: 0 14px; font-size: 14px; }"
        )
        lay.addWidget(self.search_input)

        btn_row = QHBoxLayout()
        self.btn_search_go = PrimaryButton("🔎 Search")
        self.btn_search_go.clicked.connect(self._on_search)
        btn_row.addWidget(self.btn_search_go)
        btn_row.addStretch()
        lay.addLayout(btn_row)

        self.search_results = QListWidget()
        self.search_results.setStyleSheet(
            "QListWidget { border: 1px solid #e5e7eb; border-radius: 8px; background: white; }"
            "QListWidget::item { border-bottom: 1px solid #f3f4f6; padding: 10px; }"
            "QListWidget::item:selected { background: #eff6ff; border: none; }"
        )
        lay.addWidget(self.search_results, stretch=1)

        self.btn_dl_sel = PrimaryButton("⬇  Download Selected")
        self.btn_dl_sel.setEnabled(False)
        self.btn_dl_sel.clicked.connect(self._on_download_selected)
        lay.addWidget(self.btn_dl_sel)
        self.search_results.currentItemChanged.connect(
            lambda *_: self.btn_dl_sel.setEnabled(bool(self.search_results.currentItem()))
        )
        return w

    def _page_queue(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(12)

        h = QLabel("Download Queue")
        h.setStyleSheet("font-size: 22px; font-weight: 800; color: #111827;")
        lay.addWidget(h)

        self.queue_scroll = QScrollArea()
        self.queue_scroll.setWidgetResizable(True)
        self.queue_scroll.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.queue_container = QWidget()
        self.queue_layout = QVBoxLayout(self.queue_container)
        self.queue_layout.setContentsMargins(0, 0, 0, 0)
        self.queue_layout.setSpacing(0)
        self.queue_layout.addStretch()
        self.queue_scroll.setWidget(self.queue_container)
        lay.addWidget(self.queue_scroll, stretch=1)

        ctrl = QHBoxLayout()
        self.btn_clear = GhostButton("🗑  Clear Completed")
        self.btn_clear.clicked.connect(self._clear_completed)
        ctrl.addWidget(self.btn_clear)
        ctrl.addStretch()
        lay.addLayout(ctrl)
        return w

    def _page_settings(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(24, 24, 24, 24)
        lay.setSpacing(16)

        h = QLabel("Settings")
        h.setStyleSheet("font-size: 22px; font-weight: 800; color: #111827;")
        lay.addWidget(h)

        card = Card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 20, 20, 20)
        cl.setSpacing(14)

        # Theme
        th = QHBoxLayout()
        th.addWidget(QLabel("Theme"))
        th.addStretch()
        self.theme_combo = QListWidget() if False else None
        from PyQt6.QtWidgets import QComboBox
        self.theme_cb = QComboBox()
        self.theme_cb.addItems(THEMES)
        self.theme_cb.setCurrentText(self.settings.get("theme", "system"))
        self.theme_cb.currentTextChanged.connect(self._on_theme_change)
        th.addWidget(self.theme_cb)
        cl.addLayout(th)

        # Download path
        dp = QHBoxLayout()
        dp.addWidget(QLabel("Download folder"))
        dp.addStretch()
        self.path_edit = QLineEdit(self.settings.get("download_path", str(DOWNLOADS_DIR)))
        self.path_edit.setFixedWidth(300)
        self.path_edit.setReadOnly(True)
        btn_browse = QPushButton("Browse…")
        btn_browse.clicked.connect(self._browse_path)
        dp.addWidget(self.path_edit)
        dp.addWidget(btn_browse)
        cl.addLayout(dp)

        cl.addWidget(SectionLabel("Engine"))
        self.max_con_spin = None
        from PyQt6.QtWidgets import QSpinBox
        self.max_con_spin = QSpinBox()
        self.max_con_spin.setRange(1, 10)
        self.max_con_spin.setValue(self.settings.get("max_concurrent_downloads", 3))
        mc = QHBoxLayout()
        mc.addWidget(QLabel("Max concurrent downloads"))
        mc.addStretch()
        mc.addWidget(self.max_con_spin)
        cl.addLayout(mc)

        self.chk_notif = None
        from PyQt6.QtWidgets import QCheckBox
        self.chk_notif = QCheckBox("Desktop notifications")
        self.chk_notif.setChecked(self.settings.get("notifications", True))
        cl.addWidget(self.chk_notif)

        self.chk_meta = QCheckBox("Embed metadata & thumbnail")
        self.chk_meta.setChecked(self.settings.get("embed_metadata", True))
        cl.addWidget(self.chk_meta)

        btn_save = PrimaryButton("💾  Save Settings")
        btn_save.clicked.connect(self._save_settings)
        cl.addWidget(btn_save, alignment=Qt.AlignmentFlag.AlignLeft)

        lay.addWidget(card)
        lay.addStretch()
        return w

    # ---- actions ----

    def _set_page(self, name: str):
        idx = {"dashboard": 0, "search": 1, "queue": 2, "settings": 3}[name]
        self.pages.setCurrentIndex(idx)
        for b, n in ((self.btn_dashboard, "dashboard"), (self.btn_search, "search"),
                     (self.btn_queue, "queue"), (self.btn_settings, "settings")):
            b.setChecked(n == name)

    def _toggle_theme(self):
        cur = self.settings.get("theme", "system")
        nxt = THEMES[(THEMES.index(cur) + 1) % len(THEMES)] if cur in THEMES else "light"
        self.settings["theme"] = nxt
        self.theme_cb.setCurrentText(nxt)
        self._apply_theme(nxt)
        save_settings(self.settings)

    def _apply_theme(self, theme: str):
        app = QApplication.instance()
        if theme == "dark":
            app.setStyleSheet("QMainWindow { background: #0f172a; color: #e2e8f0; }")
            self.setStyleSheet("QMainWindow { background: #0f172a; }")
        else:
            app.setStyleSheet("")
            self.setStyleSheet("")

    def _on_theme_change(self, text: str):
        self.settings["theme"] = text
        self._apply_theme(text)
        save_settings(self.settings)

    def _browse_path(self):
        d = QFileDialog.getExistingDirectory(self, "Select download folder", self.path_edit.text())
        if d:
            self.path_edit.setText(d)
            self.settings["download_path"] = d
            self.engine.download_path = d

    def _save_settings(self):
        self.settings["download_path"] = self.path_edit.text()
        self.settings["max_concurrent_downloads"] = self.max_con_spin.value()
        self.settings["notifications"] = self.chk_notif.isChecked()
        self.settings["embed_metadata"] = self.chk_meta.isChecked()
        self.engine.download_path = self.settings["download_path"]
        self.engine.max_concurrent = self.settings["max_concurrent_downloads"]
        save_settings(self.settings)
        QMessageBox.information(self, "Settings", "Settings saved.")

    def _on_fetch(self):
        url = self.url_input.text().strip()
        if not url:
            return
        self.btn_fetch.setEnabled(False)
        self.btn_fetch.setText("Fetching…")
        self._fetch_thread = InfoFetchThread(self.engine, url)
        self._fetch_thread.finished.connect(self._on_fetch_done)
        self._fetch_thread.error.connect(self._on_fetch_error)
        self._fetch_thread.start()

    def _on_fetch_done(self, info: MediaInfo):
        self.btn_fetch.setEnabled(True)
        self.btn_fetch.setText("🔎 Get Info")
        self._current_info = info
        self.info_title.setText(info.title or "Unknown")
        meta = f"{info.uploader or ''}  •  {info.duration_str}  •  {info.ext or 'video'}"
        self.info_meta.setText(meta)
        if info.thumbnail:
            pix = QPixmap()
            import urllib.request
            try:
                data = urllib.request.urlopen(info.thumbnail, timeout=10).read()
                pix.loadFromData(data)
                self.info_thumb.setPixmap(pix.scaled(160, 90, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            except Exception:
                pass
        self.info_card.setVisible(True)

    def _on_fetch_error(self, err: str):
        self.btn_fetch.setEnabled(True)
        self.btn_fetch.setText("🔎 Get Info")
        QMessageBox.warning(self, "Fetch failed", f"Could not fetch info: {err}")

    def _on_download(self, audio_only: bool):
        info = getattr(self, "_current_info", None)
        if not info:
            QMessageBox.information(self, "Red Enhanced", "Fetch info first.")
            return
        items = info.entries if info.is_playlist else [info]
        for m in items:
            item = DownloadItem(
                id=str(uuid.uuid4()),
                url=m.webpage_url or m.url,
                title=m.title,
                format_id=DEFAULT_AUDIO_FORMAT if audio_only else DEFAULT_FORMAT,
                audio_only=audio_only,
            )
            self.engine.add(item, audio_only=audio_only)
        self._set_page("queue")
        QMessageBox.information(self, "Red Enhanced", f"Added {len(items)} item(s) to queue.")

    def _on_search(self):
        q = self.search_input.text().strip()
        if not q:
            return
        self.search_results.clear()
        # Use yt-dlp default search (ytsearch10)
        import yt_dlp
        try:
            with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True}) as ydl:
                info = ydl.extract_info(f"ytsearch10:{q}", download=False)
            entries = info.get("entries", []) if info else []
            for e in entries:
                item = QListWidgetItem(f"{e.get('title','Untitled')}  [{e.get('duration_string') or ''}]")
                item.setData(Qt.ItemDataRole.UserRole, e.get("webpage_url") or e.get("url", ""))
                self.search_results.addItem(item)
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Search failed", str(exc))

    def _on_download_selected(self):
        item = self.search_results.currentItem()
        if not item:
            return
        url = item.data(Qt.ItemDataRole.UserRole)
        it = DownloadItem(id=str(uuid.uuid4()), url=url, title=item.text().split("  [")[0])
        self.engine.add(it, audio_only=self.audio_chk.isChecked())
        self._set_page("queue")

    def _load_queue(self):
        for it in self.engine.load_queue():
            self._add_row(it)

    def _add_row(self, item: DownloadItem):
        row = MetroRow(
            item,
            on_toggle=self._on_toggle,
            on_retry=self._on_retry,
            on_remove=self._on_remove,
        )
        self.queue_layout.insertWidget(self.queue_layout.count() - 1, row)
        self._rows[item.id] = row

    def _refresh_rows(self):
        for item_id, row in list(self._rows.items()):
            it = self.engine.get_item(item_id)
            if it:
                row.update_from_item(it)
        # remove completed/cancelled after a while? keep for now

    def _on_toggle(self, item_id: str):
        it = self.engine.get_item(item_id)
        if not it:
            return
        if it.status == "downloading":
            self.engine.pause(item_id)
        elif it.status == "paused":
            self.engine.resume(item_id)
        elif it.status == "error":
            self.engine.retry(item_id)
        elif it.status == "completed":
            pass
        else:
            self.engine.resume(item_id)

    def _on_retry(self, item_id: str):
        self.engine.retry(item_id)

    def _on_remove(self, item_id: str):
        it = self.engine.get_item(item_id)
        if it:
            it.status = "cancelled"
        row = self._rows.pop(item_id, None)
        if row:
            self.queue_layout.removeWidget(row)
            row.deleteLater()
        self.engine.save_queue()

    def _clear_completed(self):
        to_remove = [iid for iid, it in self.engine._items.items() if it.status in ("completed", "cancelled", "error")]
        for iid in to_remove:
            self._on_remove(iid)
