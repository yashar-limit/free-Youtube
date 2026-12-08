"""Shared GUI widgets."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFontMetrics
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..models import human_size

ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
TEXT_MUTED = "#6b7280"

STATUS_COLORS = {
    "downloading": "#10b981",
    "paused": "#f59e0b",
    "completed": "#10b981",
    "error": "#dc2626",
    "cancelled": "#9ca3af",
    "queued": ACCENT,
}


class Card(QFrame):
    """Rounded surface; colours come from the application stylesheet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setFrameShape(QFrame.Shape.NoFrame)


class PrimaryButton(QPushButton):
    """Accent button; styling lives in the application stylesheet (#primary)."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("primary")
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class GhostButton(QPushButton):
    """Outlined button; styling lives in the application stylesheet (#ghost)."""

    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("ghost")
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("muted")
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class MetroRow(QWidget):
    """A single download row in the queue.

    Updates are diffed so the refresh only touches widgets that changed, and
    colours come from the shared stylesheet so rows stay cheap to build. A row
    can be re-bound to another item, which is what the virtual queue does when
    the user scrolls.
    """

    def __init__(self, item, on_toggle, on_retry, on_remove, parent=None):
        super().__init__(parent)
        self.item = item
        self._on_toggle = on_toggle
        self._on_retry = on_retry
        self._on_remove = on_remove
        self.setObjectName("metroRow")
        self.setFixedHeight(72)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        self.thumb = QLabel()
        self.thumb.setObjectName("thumb")
        self.thumb.setFixedSize(48, 27)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.thumb)

        info = QVBoxLayout()
        info.setSpacing(2)
        self.title = QLabel()
        self.title.setObjectName("rowTitle")
        self.sub = QLabel()
        self.sub.setObjectName("rowSub")
        self.progress = QProgressBar()
        self.progress.setObjectName("rowProgress")
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        self.progress.setRange(0, 100)
        info.addWidget(self.title)
        info.addWidget(self.sub)
        info.addWidget(self.progress)
        lay.addLayout(info, stretch=1)

        self.status = QLabel()
        self.status.setObjectName("rowStatus")
        self.status.setMinimumWidth(84)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.status)

        self.btn = GhostButton("▶")
        self.btn.setFixedSize(32, 32)
        self.btn.clicked.connect(self._click_toggle)
        lay.addWidget(self.btn)

        self.retry_btn = GhostButton("↻")
        self.retry_btn.setFixedSize(30, 30)
        self.retry_btn.setToolTip("Retry download")
        self.retry_btn.hide()
        self.retry_btn.clicked.connect(self._click_retry)
        lay.addWidget(self.retry_btn)

        self.remove_btn = QPushButton("×")
        self.remove_btn.setObjectName("rowClose")
        self.remove_btn.setFixedSize(26, 26)
        self.remove_btn.setToolTip("Remove from queue")
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.clicked.connect(self._click_remove)
        lay.addWidget(self.remove_btn)

        self._state: tuple | None = None
        self._status_shown: str | None = None
        self._metrics: QFontMetrics | None = None
        if item is not None:
            self.update_from_item(item)

    # -- interaction

    def _click_toggle(self) -> None:
        if self.item is not None:
            self._on_toggle(self.item.id)

    def _click_retry(self) -> None:
        if self.item is not None:
            self._on_retry(self.item.id)

    def _click_remove(self) -> None:
        if self.item is not None:
            self._on_remove(self.item.id)

    # -- rendering

    def bind(self, item) -> None:
        """Point this row at *item* (used when a virtual row is recycled)."""
        self.item = item
        self._state = None
        self._status_shown = None
        self.update_from_item(item)

    def _elided(self, text: str, width: int = 380) -> str:
        if self._metrics is None:
            self._metrics = QFontMetrics(self.title.font())
        return self._metrics.elidedText(text, Qt.TextElideMode.ElideRight, width)

    def _subtitle(self) -> str:
        item = self.item
        parts = [item.format_id or ("audio" if item.audio_only else "best")]
        if item.status == "downloading":
            parts.append(f"{int(item.progress * 100)}%")
            if item.speed:
                parts.append(f"{human_size(item.speed)}/s")
            if item.eta:
                parts.append(f"ETA {self._eta()}")
        elif item.total_bytes:
            parts.append(human_size(item.total_bytes))
        if item.status in ("error", "cancelled") and item.error:
            parts.append(item.error.strip().splitlines()[0][:80])
        return "  •  ".join(part for part in parts if part)

    def _eta(self) -> str:
        eta = self.item.eta or 0
        minutes, seconds = divmod(int(eta), 60)
        return f"{minutes}:{seconds:02d}"

    def update_from_item(self, item) -> None:
        self.item = item
        state = (
            item.title,
            item.status,
            int(item.progress * 100),
            int(item.speed or 0),
            item.eta,
            item.error,
            item.total_bytes,
        )
        if state == self._state:
            return
        self._state = state
        title = self._elided(item.title or item.url)
        if self.title.text() != title:
            self.title.setText(title)
            self.title.setToolTip(item.title or item.url)
        self.sub.setText(self._subtitle())
        self.progress.setValue(int(min(item.progress, 1.0) * 100))
        self.progress.setVisible(item.status in ("downloading", "paused", "queued"))

        status = item.status
        self.status.setText(status)
        # Recolouring the label re-polishes it, so only do it when the status
        # actually changes (⏸/⟳ used to pull in the colour-emoji font here).
        if status != self._status_shown:
            self._status_shown = status
            self.status.setStyleSheet(f"color: {STATUS_COLORS.get(status, ACCENT)};")
        if status in ("downloading", "queued"):
            self.btn.setText("Ⅱ")
            self.btn.setEnabled(True)
            self.btn.setToolTip("Pause")
        elif status == "paused":
            self.btn.setText("▶")
            self.btn.setEnabled(True)
            self.btn.setToolTip("Resume")
        elif status == "completed":
            self.btn.setText("✓")
            self.btn.setEnabled(False)
            self.btn.setToolTip(item.filepath or "Saved")
        elif status == "error":
            self.btn.setText("▶")
            self.btn.setEnabled(True)
            self.btn.setToolTip("Retry")
        else:  # cancelled
            self.btn.setText("▶")
            self.btn.setEnabled(True)
            self.btn.setToolTip("Restart")
        self.retry_btn.setVisible(status == "error")
        self.setToolTip(item.error if status == "error" and item.error else "")


class VirtualQueue(QWidget):
    """A queue view that only creates the rows currently on screen.

    Every row has the same height, so the visible window can be computed from
    the scroll offset. A handful of rows are recycled instead of building one
    widget per item: restoring 600 downloads and switching themes then cost the
    same as restoring 15.
    """

    ROW_HEIGHT = 72

    def __init__(self, on_toggle, on_retry, on_remove, parent=None):
        super().__init__(parent)
        self.setObjectName("queueContainer")
        self._on_toggle = on_toggle
        self._on_retry = on_retry
        self._on_remove = on_remove
        self._items: list = []
        self._ids: list[str] = []
        self._rows: list[MetroRow] = []
        self._bound: dict[str, MetroRow] = {}
        self._free: list[MetroRow] = []
        self._first = -1
        self._last = -1
        self._scroll = None

    def attach(self, scroll_area) -> None:
        self._scroll = scroll_area
        scroll_area.verticalScrollBar().valueChanged.connect(self._update_visible)

    def items(self) -> list:
        return list(self._items)

    def set_items(self, items) -> None:
        items = list(items)
        ids = [item.id for item in items]
        if ids == self._ids:
            self._items = items
            self._refresh_rows()
            return
        self._items = items
        self._ids = ids
        for row in self._bound.values():
            self._free.append(row)
        self._bound.clear()
        height = len(items) * self.ROW_HEIGHT
        if self.height() != height:
            self.setFixedHeight(height)
        self._update_visible(force=True)

    def remove(self, item_id: str) -> None:
        if item_id in self._ids:
            self.set_items([item for item in self._items if item.id != item_id])

    def _viewport_size(self) -> tuple[int, int]:
        if self._scroll is None:
            return self.width(), self.height()
        viewport = self._scroll.viewport()
        return viewport.width(), viewport.height()

    def _update_visible(self, *_args, force: bool = False) -> None:
        top = self._scroll.verticalScrollBar().value() if self._scroll is not None else 0
        width, height = self._viewport_size()
        first = max(0, top // self.ROW_HEIGHT)
        last = min(len(self._items), first + max(1, height // self.ROW_HEIGHT) + 2)
        if not force and (first, last) == (self._first, self._last):
            self._refresh_rows()
            return
        self._first, self._last = first, last
        needed = self._items[first:last]
        needed_ids = {item.id for item in needed}
        # Only rows whose item scrolled out are recycled; the rest just move.
        for item_id in list(self._bound):
            if item_id not in needed_ids:
                self._free.append(self._bound.pop(item_id))
        for index, item in enumerate(needed):
            row = self._bound.get(item.id)
            if row is None:
                if self._free:
                    row = self._free.pop()
                else:
                    row = MetroRow(None, self._on_toggle, self._on_retry, self._on_remove, self)
                    self._rows.append(row)
                row.bind(item)
                self._bound[item.id] = row
            else:
                row.update_from_item(item)
            top = (first + index) * self.ROW_HEIGHT
            if row.y() != top or row.width() != width:
                row.setGeometry(0, top, width, self.ROW_HEIGHT)
            row.show()
        for row in self._free:
            row.hide()

    def _refresh_rows(self) -> None:
        for item in self._items[self._first : self._last]:
            row = self._bound.get(item.id)
            if row is not None:
                row.update_from_item(item)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._update_visible(force=True)
