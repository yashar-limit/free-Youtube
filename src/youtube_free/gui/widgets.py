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
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background: {ACCENT}; color: white; border: none; "
            f"border-radius: 6px; padding: 8px 16px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: {ACCENT_HOVER}; }}"
            f"QPushButton:pressed {{ background: #1d4ed8; }}"
            f"QPushButton:disabled {{ background: #cbd5e1; color: #94a3b8; }}"
        )


class GhostButton(QPushButton):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            f"QPushButton {{ background: transparent; color: {ACCENT}; border: 1px solid {ACCENT}; "
            f"border-radius: 6px; padding: 6px 14px; font-weight: 600; }}"
            f"QPushButton:hover {{ background: #eff6ff; color: {ACCENT_HOVER}; }}"
            f"QPushButton:pressed {{ background: #dbeafe; }}"
        )


class SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setObjectName("muted")
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class MetroRow(QWidget):
    """A single download row in the queue.

    Updates are diffed so the 1 s refresh only touches widgets that changed.
    """

    def __init__(self, item, on_toggle, on_retry, on_remove, parent=None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("metroRow")
        self.setFixedHeight(72)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        self.thumb = QLabel()
        self.thumb.setFixedSize(48, 27)
        self.thumb.setStyleSheet("background: #cbd5e1; border-radius: 4px;")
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
        self.status.setMinimumWidth(84)
        self.status.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        lay.addWidget(self.status)

        self.btn = GhostButton("⏸")
        self.btn.setFixedSize(32, 32)
        self.btn.clicked.connect(lambda: on_toggle(item.id))
        lay.addWidget(self.btn)

        self.retry_btn = GhostButton("⟳")
        self.retry_btn.setFixedSize(30, 30)
        self.retry_btn.setToolTip("Retry download")
        self.retry_btn.hide()
        self.retry_btn.clicked.connect(lambda: on_retry(item.id))
        lay.addWidget(self.retry_btn)

        self.remove_btn = QPushButton("×")
        self.remove_btn.setFixedSize(26, 26)
        self.remove_btn.setToolTip("Remove from queue")
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #9ca3af; border: none; "
            "border-radius: 13px; font-size: 16px; }"
            "QPushButton:hover { background: #fee2e2; color: #dc2626; }"
        )
        self.remove_btn.clicked.connect(lambda: on_remove(item.id))
        lay.addWidget(self.remove_btn)

        self._state: tuple | None = None
        self.update_from_item(item)

    # -- rendering

    def _elided(self, text: str, width: int = 380) -> str:
        metrics = QFontMetrics(self.title.font())
        return metrics.elidedText(text, Qt.TextElideMode.ElideRight, width)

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
        if self.title.text() != self._elided(item.title or item.url):
            self.title.setText(self._elided(item.title or item.url))
            self.title.setToolTip(item.title or item.url)
        self.sub.setText(self._subtitle())
        self.progress.setValue(int(min(item.progress, 1.0) * 100))
        self.progress.setVisible(item.status in ("downloading", "paused", "queued"))

        status = item.status
        self.status.setText(status)
        self.status.setStyleSheet(
            f"color: {STATUS_COLORS.get(status, ACCENT)}; font-weight: 700; font-size: 11px;"
        )
        if status in ("downloading", "queued"):
            self.btn.setText("⏸")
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
