"""Shared GUI widgets."""

from __future__ import annotations

from PyQt6.QtCore import Qt, QSize, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

ACCENT = "#3b82f6"
ACCENT_HOVER = "#2563eb"
CARD_BG = "#ffffff"
CARD_BORDER = "#e5e7eb"
TEXT_MUTED = "#6b7280"


class Card(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet(
            f"Card {{ background: {CARD_BG}; border: 1px solid {CARD_BORDER}; "
            f"border-radius: 10px; }}"
        )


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
            f"QPushButton:hover {{ background: #eff6ff; }}"
            f"QPushButton:pressed {{ background: #dbeafe; }}"
        )


class SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setStyleSheet(f"color: {TEXT_MUTED}; font-size: 12px; font-weight: 700; letter-spacing: 0.5px;")
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)


class MetroRow(QWidget):
    """A single download row in the queue."""

    def __init__(self, item, on_toggle, on_retry, on_remove, parent=None):
        super().__init__(parent)
        self.item = item
        self.setFixedHeight(64)
        self.setStyleSheet(
            "MetroRow { background: transparent; border-bottom: 1px solid #f3f4f6; }"
        )
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 8, 12, 8)
        lay.setSpacing(10)

        self.thumb = QLabel()
        self.thumb.setFixedSize(48, 27)
        self.thumb.setStyleSheet("background: #e5e7eb; border-radius: 4px;")
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.thumb)

        info = QVBoxLayout()
        info.setSpacing(2)
        self.title = QLabel(item.title or item.url)
        self.title.setStyleSheet("font-weight: 600; font-size: 13px; color: #111827;")
        self.title.setWordWrap(True)
        self.sub = QLabel(f"{item.format_id or 'best'}  •  0%")
        self.sub.setStyleSheet("font-size: 11px; color: #6b7280;")
        info.addWidget(self.title)
        info.addWidget(self.sub)
        lay.addLayout(info, stretch=1)

        self.status = QLabel("queued")
        self.status.setStyleSheet(f"color: {ACCENT}; font-weight: 700; font-size: 11px;")
        lay.addWidget(self.status)

        self.btn = GhostButton("⏸" if item.status == "downloading" else "▶")
        self.btn.setFixedSize(32, 32)
        self.btn.clicked.connect(lambda: on_toggle(item.id))
        lay.addWidget(self.btn)

        self.retry_btn = GhostButton("⟳")
        self.retry_btn.setFixedSize(30, 30)
        self.retry_btn.setVisible(item.status == "error")
        self.retry_btn.clicked.connect(lambda: on_retry(item.id))
        lay.addWidget(self.retry_btn)

        self.remove_btn = QPushButton("×")
        self.remove_btn.setFixedSize(26, 26)
        self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.remove_btn.setStyleSheet(
            "QPushButton { background: transparent; color: #9ca3af; border: none; border-radius: 13px; font-size: 16px; }"
            "QPushButton:hover { background: #fee2e2; color: #dc2626; }"
        )
        self.remove_btn.clicked.connect(lambda: on_remove(item.id))
        lay.addWidget(self.remove_btn)

    def update_from_item(self, item) -> None:
        self.item = item
        self.title.setText(item.title or item.url)
        pct = int(item.progress * 100)
        self.sub.setText(f"{item.format_id or 'best'}  •  {pct}%")
        self.status.setText(item.status)
        if item.status == "downloading":
            self.status.setStyleSheet("color: #10b981; font-weight: 700; font-size: 11px;")
            self.btn.setText("⏸")
        elif item.status == "paused":
            self.status.setStyleSheet("color: #f59e0b; font-weight: 700; font-size: 11px;")
            self.btn.setText("▶")
        elif item.status == "completed":
            self.status.setStyleSheet("color: #10b981; font-weight: 700; font-size: 11px;")
            self.btn.setText("✓")
            self.btn.setEnabled(False)
        elif item.status == "error":
            self.status.setStyleSheet("color: #dc2626; font-weight: 700; font-size: 11px;")
            self.btn.setText("⟳")
            self.retry_btn.setVisible(True)
        else:
            self.status.setStyleSheet(f"color: {ACCENT}; font-weight: 700; font-size: 11px;")
            self.btn.setText("▶")
        self.retry_btn.setVisible(item.status == "error")
